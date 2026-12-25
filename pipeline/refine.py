"""원천 하나의 하루치를 검사해 유효한 행과 격리할 행으로 나눈다 (데이터 설계서 7·8장). Glue 5.0의 PySpark에서 실행한다.
원본 값은 구조체 r에, 형을 바꾼 값은 구조체 v에 둔다. 두 이름이 겹치는 열이 있기 때문이다."""
import hashlib
import hmac
import json
from functools import reduce

from pyspark.sql import Window
from pyspark.sql import functions as F
from pyspark.sql import types as T

from .rules import OPEN_KEYS, ORDER, RULES, SOURCE_OF, folder, load

INPUT, REREAD, CARRIED = "INPUT", "REREAD", "CARRIED"       # 오늘 새로 읽음, 다시 읽은 중복, 어제 상태에서 이어받음
VALID, QUARANTINED = "VALID", "QUARANTINED"
ALL = object()              # 오늘 읽은 행이 원천의 전부임
EXCEL_ERRORS = ("#REF!", "#N/A", "#VALUE!", "#DIV/0!", "#NAME?", "#NULL!", "#NUM!")
# 앞뒤에서 지울 문자: 탭과 줄바꿈, 전각 공백을 포함한 유니코드 공백, 복사해 붙일 때 섞이는 폭 없는 문자
BLANK = r"[\s\p{Z}\x{200B}\x{FEFF}]+"
ERROR = "struct<reason:string,column:string>"


def refine(spark, lake, secret, request):
    """request: {univ, source, as_of, run_id, raw, key_check, previous, parents}. raw는 원본을 저장한 실행이고 재처리이면 run_id와 다르다. full이면 그 원본이 원천의 전부이다. lake(버킷, 경로)는 주소를 돌려준다.
    previous는 직전 승인 실행, parents는 {원천: 같은 기준일의 승인된 실행}. 돌려주는 값은 건수뿐이다"""
    return Refinery(spark, lake, secret, request).run()


class Refinery:
    def __init__(self, spark, lake, secret, request):
        self.spark, self.lake, self.q = spark, lake, request
        self.univ, self.config = request["univ"], load(request["univ"])
        self.states = {}
        key = secret.encode()
        # 비밀키가 실행 계획이나 로그에 남지 않도록 SQL의 상수가 아니라 파이썬 함수 안에 둔다
        self.mac = F.udf(lambda text: None if text is None else hmac.new(key, text.encode(), hashlib.sha256).hexdigest(), T.StringType())

    # ── 읽기와 쓰기 ───────────────────────────────────────
    def read(self, bucket, name, run):
        return self.spark.read.parquet(self.lake(bucket, folder(name, self.univ, run)))

    def write(self, df, bucket, name):
        # 실행마다 폴더가 다르므로 이미 있으면 잘못된 것이다
        df.coalesce(1).write.mode("errorifexists").parquet(self.lake(bucket, folder(name, self.univ, self.q)))

    def raw(self, name):
        df = self.spark.read.parquet(self.lake("lake-raw", f"{folder(self.q['source'], self.univ, self.q['raw'])}/{name}.parquet"))
        # CHAR 열은 오른쪽이 공백으로 채워져 있고 엑셀과 CSV에는 줄바꿈이나 탭이 섞인다. 공백뿐인 값은 빈 값이다. F.trim은 빈칸만 지운다
        return df.select(*[F.col(c) if c == "_row_no" else F.nullif(F.regexp_replace(F.col(f"`{c}`"), rf"\A{BLANK}|{BLANK}\z", ""), F.lit("")).alias(c) for c in df.columns])

    # ── 실행 ───────────────────────────────────────────────
    def run(self):
        tables = {t: self.table(t, RULES[t]) for t in ORDER[self.q["source"]]}
        return {"run_id": self.q["run_id"], "tables": tables, "graduate_quarantined": sum(c.pop("graduate_quarantined", 0) for c in tables.values())}

    def table(self, name, rule):
        rows, keys, read = self.gather(name, rule)
        # 여러 번 쓰는 중간 결과는 계산식을 끊어 둔다. 캐시만 하면 쓸 때마다 앞의 계산식 전체를 다시 분석해 느리다
        rows = self.judge(name, rule, rows).localCheckpoint()
        valid, bad = rows.where("reason is null"), rows.where("reason is not null")
        state = valid.select("row_key", F.lit(VALID).alias("state")).unionByName(
            bad.where("row_key is not null and reason <> 'DUPLICATE_EXACT'").select("row_key", F.lit(QUARANTINED).alias("state")).distinct()).localCheckpoint()
        self.states[name] = state
        private = [c.name for c in rule.columns if c.pii]
        self.write(valid.select("v.*").drop(*private, "number"), "lake-refined", rule.table)
        self.write(state, "lake-refined", f"row_state/{name}")
        self.write(bad.select("run_id", "row_no", "origin", "row_key", self.open_key(name, rule).alias("source_record_id"), F.col("column").alias("column_name"),
                              F.col("reason").alias("reason_code"), (F.col("reason") == "PARENT_QUARANTINED").alias("is_derived"),
                              F.expr("slice(errors, 2, size(errors))").alias("other_reasons"), F.to_json("r").alias("raw")), "lake-quarantine", f"{self.q['source']}/{name}")
        if private:
            self.write(valid.select("v.student_key", F.col("v.number").alias("student_no"), *[f"v.{c}" for c in private]), "lake-pii", rule.table)
        if rule.modified:
            self.write(rows.where("row_key is not null").select("r.*", F.col("run_id").alias("_run_id"), F.col("row_no").alias("_row_no")), "lake-pii", f"state/{name}")
        if name == "EMPLOYMENT":
            self.write(valid.where("warning is not null").select("run_id", "row_no", "row_key", "warning"), "lake-quarantine", f"{self.q['source']}/warnings")
            self.write(self.graduate_outcome(valid, bad), "lake-refined", "graduate_outcome")
        before = self.q["previous"] and self.read("lake-refined", f"row_state/{name}", self.q["previous"])
        return self.count(name, rows, state, keys, read, before)

    def gather(self, name, rule):
        """검사할 행을 모은다. 증분 원천은 어제 상태에 오늘 읽은 행을 덮어쓴다. (행, 원천에 남아 있는 키, 읽은 행 수).
        키가 None이면 그날은 삭제를 확인하지 않는다"""
        columns = [c.source for c in rule.columns]
        raw = self.raw(name)
        today = raw.select(F.struct(*[F.col(f"`{c}`") for c in columns]).alias("r"), F.lit(self.q["raw"]["run_id"]).alias("run_id"), F.col("_row_no").alias("row_no")).localCheckpoint()
        read = today.count()
        if self.q["full"]:
            # 증분 원천도 첫 실행은 전부 읽는다. 나중에 앞날의 상태가 생겨도, 여기에 없는 행은 그날 이미 지워진 것이다
            return today.withColumn("origin", F.lit(INPUT)), ALL, read
        key = f"r.{rule.keys[0]}"
        before = self.read("lake-pii", f"state/{name}", self.q["previous"]).select(
            F.struct(*[F.col(f"`{c}`") for c in columns]).alias("r"), F.col("_run_id").alias("run_id"), F.col("_row_no").alias("row_no"))
        # 키, 수정 시각, 값이 어제 상태와 모두 같으면 다시 읽은 중복이다. 격리 중인 행도 상태에 있어 함께 비교된다
        same = before.select(F.to_json("r").alias("same")).distinct()
        today = today.join(F.broadcast(same), F.to_json("r") == F.col("same"), "left").withColumn("origin", F.when(F.col("same").isNull(), INPUT).otherwise(REREAD)).drop("same")
        carried = before.join(today.select(F.col(key).alias("key")).distinct(), F.col(key) == F.col("key"), "left_anti")
        keys = None
        if self.q["key_check"]:
            keys = self.raw(f"{name}_KEYS").select(F.col(f"`{rule.keys[0]}`").alias("key")).distinct()
            carried = carried.join(keys, F.col(key) == F.col("key"), "left_semi")
            keys = keys.select(self.row_key(name, [self.canonical(self.kind(rule, rule.keys[0]), F.col("key"))]).alias("row_key")).distinct()
        return today.unionByName(carried.withColumn("origin", F.lit(CARRIED))), keys, read

    # ── 검사 ───────────────────────────────────────────────
    def judge(self, name, rule, rows):
        rows = self.fields(name, rule, rows)
        rows = self.duplicates(rule, rows)
        rows = self.relations(rule, rows)
        rows = self.business(name, rule, rows)
        return rows.withColumn("reason", F.expr("errors[0].reason")).withColumn("column", F.expr("errors[0].column"))

    def add(self, rows, *errors):
        """errors: (조건, 사유, 열). 먼저 걸린 것이 앞에 온다"""
        found = [F.when(condition, F.struct(F.lit(reason).alias("reason"), F.lit(column).alias("column"))) for condition, reason, column in errors]
        new = F.array(*found).cast(f"array<{ERROR}>")
        return rows.withColumn("errors", F.filter(F.concat("errors", new) if "errors" in rows.columns else new, lambda e: e.isNotNull()))

    def kind(self, rule, source):
        return next(c for c in rule.columns if c.source == source).kind

    def canonical(self, kind, raw):
        """비교와 키 계산에 쓰는 문자열. 형식에 맞지 않으면 NULL. Java의 $는 끝의 줄바꿈 앞에서도 맞으므로 \\z를 쓴다"""
        if kind in self.config["formats"]:
            text = F.upper(raw)
            return F.when(text.rlike(rf"\A(?:{self.config['formats'][kind]})\z"), text)
        if kind == "text":
            return raw
        if kind.startswith("code:"):
            return self.lookup(kind, raw)
        return self.convert(kind, raw).cast("string")

    def lookup(self, kind, raw):
        codes = self.config["codes"][kind.removeprefix("code:")]
        return F.create_map(*[F.lit(x) for pair in codes.items() for x in pair])[raw]

    def convert(self, kind, raw):
        """형을 바꾼 값. 바꿀 수 없으면 NULL. Spark의 변환은 '2026'도 날짜로 받아들이므로 모양을 먼저 확인한다"""
        if kind in ("student", "professor"):
            digest = self.mac(F.concat_ws("|", F.lit(self.univ), self.canonical(kind, raw)))
            return F.when(self.canonical(kind, raw).isNotNull(), F.regexp_replace(digest, r"^(.{8})(.{4})(.{4})(.{4})(.{12}).*$", "$1-$2-$3-$4-$5"))
        if kind in ("text", "company", "internship", "code:letter"):
            return raw if kind == "code:letter" else self.canonical(kind, raw)
        if kind == "code:yn":
            return self.lookup(kind, raw) == "Y"
        if kind.startswith("code:"):
            return self.lookup(kind, raw)
        if kind == "int":
            return F.when(raw.rlike(r"\A-?\d{1,18}(\.0+)?\z"), F.regexp_replace(raw, r"\.0+$", "").cast("bigint"))
        if kind == "date":
            return F.when(raw.rlike(r"\A\d{4}-\d{2}-\d{2}([ T]00:00:00)?\z"), F.substring(raw, 1, 10).cast("date"))
        if kind == "timestamp":
            return F.when(raw.rlike(r"\A\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|[+-]\d{2}:\d{2})?\z"), raw.cast("timestamp"))
        exact = F.when(raw.rlike(r"\A-?\d{1,15}(\.\d+)?\z"), raw.cast("decimal(38,12)"))
        # 엑셀의 계산값에는 62.300000000000004 같은 오차가 있다. 그보다 큰 차이는 자릿수가 틀린 값이다
        return F.when(F.abs(exact - exact.cast(kind)) < F.lit("0.000001").cast("decimal(38,12)"), exact.cast(kind))

    def row_key(self, name, parts):
        """대학, 표, 업무 키의 HMAC. 학번이 들어 있는 키도 그대로 남지 않는다"""
        known = reduce(lambda a, b: a & b, [p.isNotNull() for p in parts])
        return F.when(known, self.mac(F.concat_ws("|", F.lit(self.univ), F.lit(name), *parts)))

    def fields(self, name, rule, rows):
        """1번과 2번 검사: 필수값, 자료형, 범위, 코드"""
        raw = {c.source: F.col(f"r.`{c.source}`") for c in rule.columns}
        values = [self.convert(c.kind, raw[c.source]).alias(c.name) for c in rule.columns]
        if name == "GRADE":
            values.append((self.lookup("code:letter", raw["GRD"]) == "Y").alias("is_passed"))
        if name == "STUDENT":
            values.append(self.canonical("student", raw["STDNT_NO"]).alias("number"))
        rows = rows.withColumn("v", F.struct(*values))
        value = {c.source: F.col(f"v.{c.name}") for c in rule.columns}
        required = [(raw[c.source].isNull(), "REQUIRED_MISSING", c.source) for c in rule.columns if c.required]
        if name == "STUDENT":       # 졸업일이 없으면 졸업연도를 정할 수 없다
            required.append(((F.col("v.status_code") == "GRADUATED") & raw["GRAD_DT"].isNull(), "REQUIRED_MISSING", "GRAD_DT"))
        broken = {c.source: raw[c.source].isin(*EXCEL_ERRORS) if self.q["source"] == "INDUSTRY" else F.lit(False) for c in rule.columns}
        typed = [(raw[c.source].isNotNull() & (broken[c.source] | (F.lit(False) if c.kind.startswith("code:") else value[c.source].isNull())), "TYPE_INVALID", c.source)
                 for c in rule.columns]
        ranged = [(~value[c.source].between(c.low, c.high), "RANGE_INVALID", c.source) for c in rule.columns if c.low is not None]
        coded = [(raw[c.source].isNotNull() & self.lookup(c.kind, raw[c.source]).isNull(), "CODE_UNMAPPED", c.source) for c in rule.columns if c.kind.startswith("code:")]
        rows = self.add(rows, *required, *typed, *ranged, *coded)
        return rows.withColumn("row_key", self.row_key(name, [self.canonical(self.kind(rule, k), raw[k]) for k in rule.keys]))

    def duplicates(self, rule, rows):
        """3번 검사: 같은 키의 행이 여럿이면 하나만 남기거나 모두 격리한다"""
        same_key = Window.partitionBy("row_key")
        names = [c.name for c in rule.columns]
        order = [F.col("v.updated_at").desc()] * ("updated_at" in names) + [F.col("v.record_id")] * ("record_id" in names) + [F.col("row_no")]
        rows = rows.withColumn("_value", F.to_json(F.struct(*[F.col(f"r.`{c.source}`") for c in rule.columns if c.source not in rule.ignored])))
        rows = rows.withColumns({"_count": F.count(F.lit(1)).over(same_key), "_kinds": F.size(F.collect_set("_value").over(same_key)),
                                 "_bad": F.max(F.size("errors") > 0).over(same_key), "_rank": F.row_number().over(same_key.orderBy(*order))})
        many = F.col("row_key").isNotNull() & (F.col("_count") > 1)
        conflict = (F.col("_kinds") > 1) | F.col("_bad")
        rows = self.add(rows, (many & conflict, "DUPLICATE_CONFLICT", None), (many & ~conflict & (F.col("_rank") > 1), "DUPLICATE_EXACT", None))
        return rows.drop("_value", "_count", "_kinds", "_bad", "_rank")

    def parent_state(self, name):
        """참조하는 표의 {키: 유효 또는 격리}. 같은 원천이면 방금 검사한 결과, 아니면 같은 기준일의 승인된 결과"""
        return self.states[name] if name in self.states else self.read("lake-refined", f"row_state/{name}", self.q["parents"][SOURCE_OF[name]])

    def relations(self, rule, rows):
        """4번 검사: 참조하는 행이 없거나 격리됨"""
        for column, parent, missing in rule.parents:
            state = self.parent_state(parent).select(F.col("row_key").alias("_parent"), F.col("state").alias("_state"))
            rows = rows.withColumn("_link", self.row_key(parent, [self.canonical(self.kind(rule, column), F.col(f"r.`{column}`"))]))
            rows = rows.join(F.broadcast(state), F.col("_link") == F.col("_parent"), "left")
            rows = self.add(rows, (F.col("_link").isNotNull() & F.col("_state").isNull(), missing, column),
                            (F.col("_state") == QUARANTINED, "PARENT_QUARANTINED", column)).drop("_link", "_parent", "_state")
        return rows

    def business(self, name, rule, rows):
        """5번 검사: 업무 규칙"""
        rows = rows.withColumn("warning", F.lit(None).cast("string"))
        if rule.period:
            start, end = rule.period
            source = next(c.source for c in rule.columns if c.name == end)
            rows = self.add(rows, (F.col(f"v.{end}") < F.col(f"v.{start}"), "PERIOD_INVALID", source))
        if name == "INTERNSHIP":
            day = F.col("v.started_on")
            rows = self.add(rows, (F.col("v.year") != F.year(day) - (F.month(day) <= 2).cast("int"), "YEAR_MISMATCH", "연도"))
        if name == "EMPLOYMENT":
            people = self.students().select(F.col("student_key").alias("_student"), F.col("status_code").alias("_status"), F.col("is_foreign").alias("_foreign"))
            rows = rows.join(F.broadcast(people), F.col("v.student_key") == F.col("_student"), "left")
            graduated = F.col("_status") == "GRADUATED"
            rows = self.add(rows, (graduated & ~F.col("_foreign") & (F.col("v.outcome_code") == "EXC_FOREIGN"), "FOREIGN_CONFLICT", "outcome_code"))
            rows = rows.withColumn("warning", F.when(~graduated & (F.size("errors") == 0), "STUDENT_NOT_GRADUATED")).drop("_student", "_status", "_foreign")
        return rows

    def students(self):
        return self.read("lake-refined", "student", self.q["parents"]["HAKSA"])

    def open_key(self, name, rule):
        """격리 목록에 보여줄 원천의 키. 서비스 DB까지 가므로 학번이 들어가는 키는 남기지 않는다.
        키 열 자체가 틀렸거나, 엑셀의 열이 밀려 학번이나 교번이 들어온 것으로 보이면 비운다. 행 번호가 있어 원본은 찾을 수 있다"""
        if name not in OPEN_KEYS:
            return F.lit(None).cast("string")
        columns = ("record_id",) if name == "EMPLOYMENT" else rule.keys
        parts = [self.canonical(self.kind(rule, c), F.col(f"r.`{c}`")) for c in columns]
        person = rf"(?i)(?<![0-9A-Z])(?:{'|'.join(self.config['people'])})(?![0-9A-Z])"
        wrong = F.exists("errors", lambda e: e["column"].isin(*columns) & e["reason"].isin("TYPE_INVALID", "RANGE_INVALID", "CODE_UNMAPPED"))
        key = F.concat_ws("|", *parts)
        return F.when(reduce(lambda a, b: a & b, [p.isNotNull() for p in parts]) & ~F.coalesce(wrong, F.lit(False)) & ~key.rlike(person), key)

    # ── 졸업자 판정 ─────────────────────────────────────────
    def graduate_outcome(self, valid, bad):
        """유효한 졸업자마다 최종 상태 1행 (지표 정의서 3장)"""
        day = F.col("graduated_on")
        people = self.students().where("status_code = 'GRADUATED'").select("student_key", "department_key", "is_foreign", (F.year(day) + (F.month(day) >= 3).cast("int")).alias("graduation_year"))
        key = ["student_key", "graduation_year"]
        found = valid.select("v.student_key", F.col("v.survey_year").alias("graduation_year"), "v.outcome_code", "v.company_name", "v.work_sido_code", "v.employed_on")
        broken = bad.where("row_key is not null and reason <> 'DUPLICATE_EXACT'").select("v.student_key", F.col("v.survey_year").alias("graduation_year"), F.lit(True).alias("broken")).distinct()
        cutoff = F.least(F.make_date("graduation_year", F.lit(12), F.lit(31)), F.lit(self.q["as_of"]).cast("date"))
        code = F.col("outcome_code")
        outcome = (F.when(F.col("is_foreign"), "EXC_FOREIGN").when(F.col("broken"), "UNKNOWN_QUARANTINED")
                   .when(code.isNull() | (code == "UNKNOWN"), "UNKNOWN_UNREGISTERED")
                   .when(code.startswith("EMP_") & (F.col("employed_on") > cutoff), "NOT_EMPLOYED").otherwise(code))
        rows = people.join(found, key, "left").join(broken, key, "left").withColumn("final", outcome)
        job = [F.when(F.col("final").startswith("EMP_"), F.col(c)).alias(c) for c in ("company_name", "work_sido_code", "employed_on")]
        return rows.select(*key, "department_key", F.col("final").alias("outcome_code"), *job)

    # ── 건수 ───────────────────────────────────────────────
    def count(self, name, rows, state, keys, read, before):
        """수집은 행으로, 상태는 업무 키로 센다. 삭제는 상태의 차이가 아니라 원천의 키 목록에서 센다. 그래야 잃어버린 행을 찾을 수 있다"""
        good, new = F.col("reason").isNull(), F.col("origin") == INPUT
        derived = F.col("reason") == "PARENT_QUARANTINED"

        def rows_where(condition):
            return F.coalesce(F.sum(F.when(condition, 1)), F.lit(0))

        collected = {"loaded": new & good, "cause": new & ~good & ~derived, "derived": new & derived, "reread": F.col("origin") == REREAD}
        sums = {**collected, "warnings": F.col("warning").isNotNull(), "valid_rows": good}
        sums = {n: rows_where(c) for n, c in sums.items()}
        bad = F.xxhash64(F.coalesce("row_key", F.col("row_no").cast("string")), "reason", "column")
        sums["quarantine_digest"] = F.coalesce(F.sum(F.when(~good, bad).cast("decimal(38,0)")), F.lit(0)).cast("string")
        if name == "STUDENT":
            # 똑같은 중복은 1행이 유효로 남으므로 빠진 졸업자가 아니다
            graduated = ~good & (F.col("reason") != "DUPLICATE_EXACT") & (F.col("v.status_code") == "GRADUATED")
            sums["graduate_quarantined"] = F.countDistinct(F.when(graduated, F.coalesce("row_key", F.col("row_no").cast("string"))))
        result = rows.agg(*[c.alias(n) for n, c in sums.items()])
        if before is None:
            before = self.spark.sql("select '' row_key, '' state where false")
        present = rows.select("row_key").where("row_key is not null").distinct() if keys is ALL else keys
        moves = state.select("row_key", F.col("state").alias("now")).join(before.select("row_key", F.col("state").alias("was")), "row_key", "full")
        if present is None:
            moves = moves.withColumn("deleted", F.lit(False))
        else:
            moves = moves.join(present.withColumn("present", F.lit(True)), "row_key", "left").withColumn("deleted", F.col("was").isNotNull() & F.col("present").isNull())
        was, now, gone = F.col("was"), F.col("now"), F.col("deleted")
        cases = {"valid": now == VALID, "quarantined": now == QUARANTINED, "previous_valid": was == VALID, "previous_quarantined": was == QUARANTINED,
                 "new_valid": was.isNull() & (now == VALID), "new_quarantined": was.isNull() & (now == QUARANTINED),
                 "deleted_valid": gone & (was == VALID), "deleted_quarantined": gone & (was == QUARANTINED),
                 "valid_to_quarantined": (was == VALID) & (now == QUARANTINED), "quarantined_to_valid": (was == QUARANTINED) & (now == VALID)}
        moved = moves.agg(*[rows_where(c).alias(n) for n, c in cases.items()])
        found = {"read": read, **result.first().asDict(), **moved.first().asDict()}
        if name == "EMPLOYMENT":
            # 조사연도가 비었거나 잘못된 행은 연도를 비워 한데 모은다. 그래야 합계가 전체 건수와 맞는다
            year = F.when(~F.expr("exists(errors, e -> e.column <=> 'survey_year')"), F.col("v.survey_year"))
            parts = {"read": F.col("origin") != CARRIED, **collected}
            found["years"] = [r.asDict() for r in rows.groupBy(year.alias("survey_year")).agg(*[rows_where(c).alias(n) for n, c in parts.items()]).collect()]
        return found


def main(spark, lake, secret, requests):
    for request in requests:
        print("RESULT " + json.dumps(refine(spark, lake, secret, request)), flush=True)
