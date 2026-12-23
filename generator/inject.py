"""기본 세트에 오류를 넣는다. 기대 사유와 인원 변화는 시험 목록 4장의 표를 옮긴 것이며, 파이프라인을 돌려 얻은 값이 아니다."""
from collections import Counter
from datetime import date, datetime, timedelta

from .reference import INTERN_STATES, KEYS, OUTCOMES, SIDO, STATUSES, STUDENT_COLUMN

YEAR = 2026
TO_QUARANTINED = {"employed": -1, "local": -1, "unknown_quarantined": 1}
TO_UNREGISTERED = {"employed": -1, "local": -1, "unknown_unregistered": 1}
NO_STUDENT = {"GAON": "2026990001", "NURI": "N26-99999"}
FILE_TABLES = ("EMPLOYMENT", "COMPANY", "COMPANY_ACTIVITY", "INTERNSHIP", "KPI_TARGET")


class Injector:
    def __init__(self, builder, tables):
        self.b, self.u, self.t = builder, builder.u, {name: list(rows) for name, rows in tables.items()}
        self.rng, self.log, self.used = builder.rng("INJECT"), [], set()
        self.students = {s["STDNT_NO"]: s for s in self.t["STUDENT"]}
        local = set(SIDO[self.u.sido])
        self.jobs = [r for r in self.t["EMPLOYMENT"] if r["survey_year"] == YEAR and r["outcome_code"] == self.code("EMP_HEALTH_INS")
                     and r["work_sido"] in local and r["employed_on"] and r["employed_on"] <= date(2026, 12, 1) and self.students[r["student_no"]]["FRGN_YN"] == "N"]
        self.rng.shuffle(self.jobs)

    def code(self, outcome):
        return OUTCOMES[outcome][self.u.index]

    def job(self, condition=lambda r: True):
        """대학 소재지에 취업한 내국인 졸업자의 등록 1건. 오류마다 다른 학생을 쓴다"""
        row = next(r for r in self.jobs if r["student_no"] not in self.used and condition(r))
        self.used.add(row["student_no"])
        return row

    def change(self, table, row, **values):
        new, rows = {**row, **values}, self.t[table]
        rows[next(i for i, r in enumerate(rows) if r is row)] = new
        return new

    def insert(self, table, row, **values):
        new = {**row, **values}
        self.t[table].insert(self.rng.randrange(len(self.t[table]) + 1), new)
        return new

    def new_id(self):
        return max(r["record_id"] for r in self.t["EMPLOYMENT"]) + 1

    def later(self, row):
        return (datetime.fromisoformat(row["updated_at"]) + timedelta(seconds=2)).isoformat()

    def record(self, test_id, student, description, *quarantine, delta=None, warnings=(), graduate_quarantined=0):
        """quarantine: (표, [행], 사유, 격리할 행 수, 파생 여부)"""
        self.log.append({"id": test_id, "univ": self.u.code, "student": student, "description": description, "year": YEAR,
                         "dept": self.students[student]["DEPT_CD"] if student in self.students else None,
                         "delta": dict(delta or {}), "graduate_quarantined": graduate_quarantined, "quarantine": list(quarantine), "warnings": list(warnings)})

    def finish(self):
        """행 번호는 모든 행을 넣은 뒤에 정해진다. 파일의 머리글을 뺀 순서로 1부터 센다"""
        number = {table: {id(r): i for i, r in enumerate(self.t[table], 1)} for table in FILE_TABLES}

        def place(table, row):
            return {"key": {k: row[k] for k in KEYS[table]}, **({"row_no": number[table][id(row)]} if table in number else {})}

        for item in self.log:
            item["quarantine"] = [{"table": t, "reason": reason, "derived": derived, "count": count, "candidates": [place(t, r) for r in rows]}
                                  for t, rows, reason, count, derived in item["quarantine"]]
            item["warnings"] = [{"table": t, "warning": w, "candidates": [place(t, r) for r in rows]} for t, rows, w in item["warnings"]]
        return self.t, self.log


def one(table, row, reason):
    return table, [row], reason, 1, False


def scenario_1(builder, tables):
    """시나리오 1: 올해 조사연도에 중복 3건과 없는 학번 2건. 취업률은 바뀌지 않아야 한다"""
    x = Injector(builder, tables)
    for i in range(2 if x.u.code == "GAON" else 1):
        r = x.job()
        # 같은 행이 그대로 한 번 더 들어온 경우와, 저장 버튼을 두 번 누른 경우
        copy = x.insert("EMPLOYMENT", r) if i else x.insert("EMPLOYMENT", r, record_id=x.new_id(), updated_at=x.later(r))
        x.record("S1", r["student_no"], "똑같은 중복" if i else "저장 버튼을 두 번 누른 중복",
                 ("EMPLOYMENT", [r, copy] if i else [r], "DUPLICATE_EXACT", 1, False))
    ghost = x.insert("EMPLOYMENT", x.job(), record_id=x.new_id(), student_no=NO_STUDENT[x.u.code])
    x.record("S1", ghost["student_no"], "학사에 없는 학번", one("EMPLOYMENT", ghost, "STUDENT_NOT_FOUND"))
    return x.finish()


def all_errors(builder, tables):
    x, E = Injector(builder, tables), "EMPLOYMENT"

    def broken(test_id, description, reason, delta, **values):
        r = x.job()
        x.record(test_id, r["student_no"], description, one(E, x.change(E, r, **values), reason), delta=delta)

    broken("VAL-01", "학번이 빔", "REQUIRED_MISSING", TO_UNREGISTERED, student_no=None)
    broken("VAL-02", "없는 날짜", "TYPE_INVALID", TO_QUARANTINED, employed_on="2026-13-45")
    broken("VAL-04", "매핑에 없는 코드", "CODE_UNMAPPED", TO_QUARANTINED, outcome_code="Z99")
    broken("VAL-05", "매핑에 없는 시·도", "CODE_UNMAPPED", TO_QUARANTINED, work_sido="부산특별자치도")
    broken("VAL-14", "내국인인데 외국인유학생 코드", "FOREIGN_CONFLICT", TO_QUARANTINED, outcome_code=x.code("EXC_FOREIGN"),
           company_name=None, work_sido=None, employed_on=None)
    broken("VAL-21", "학번이 비고 코드도 없음", "REQUIRED_MISSING", TO_UNREGISTERED, student_no=None, outcome_code="Z99")

    r = x.job()
    x.change(E, r, work_sido=None)
    x.record("VAL-06", r["student_no"], "근무지가 빔", delta={"local": -1, "sido_unknown": 1})
    r = x.job()
    x.record("VAL-07", r["student_no"], "모든 값이 같은 행 3개", (E, [r, x.insert(E, r), x.insert(E, r)], "DUPLICATE_EXACT", 2, False))
    r = x.job()
    x.insert(E, r, record_id=x.new_id(), updated_at=x.later(r))
    x.record("VAL-08", r["student_no"], "행 번호와 수정 시각만 다른 행 2개", one(E, r, "DUPLICATE_EXACT"))
    study = {"outcome_code": x.code("EXC_FURTHER_STUDY"), "company_name": None, "work_sido": None, "employed_on": None}
    r = x.job()
    x.record("VAL-09", r["student_no"], "취업과 진학이 함께 등록됨", (E, [r, x.insert(E, r, record_id=x.new_id(), **study)], "DUPLICATE_CONFLICT", 2, False),
             delta=TO_QUARANTINED)
    r = x.job()
    x.record("VAL-10", r["student_no"], "같은 행 2개와 값이 다른 행 1개",
             (E, [r, x.insert(E, r), x.insert(E, r, record_id=x.new_id(), **study)], "DUPLICATE_CONFLICT", 3, False), delta=TO_QUARANTINED)
    r = x.job()
    x.record("VAL-11", r["student_no"], "정상 행과 코드가 틀린 행", one(E, x.insert(E, r, record_id=x.new_id(), outcome_code="Z99"), "CODE_UNMAPPED"),
             one(E, r, "DUPLICATE_CONFLICT"), delta=TO_QUARANTINED)
    ghost = x.insert(E, x.job(), record_id=x.new_id(), student_no=NO_STUDENT[x.u.code])
    x.record("VAL-12", ghost["student_no"], "학사에 없는 학번", one(E, ghost, "STUDENT_NOT_FOUND"))
    enrolled = STATUSES["ENROLLED"][x.u.index]
    seniors = [s["STDNT_NO"] for s in x.t["STUDENT"] if s["STATUS_CD"] == enrolled and s["GRADE_YR"] == 4 and s["FRGN_YN"] == "N"]
    x.rng.shuffle(seniors)
    senior = seniors.pop()
    x.used.add(senior)
    row = x.insert(E, x.job(), record_id=x.new_id(), student_no=senior)
    x.record("VAL-13", senior, "재학생의 취업 등록", warnings=[(E, [row], "STUDENT_NOT_GRADUATED")])
    r = x.job()
    x.t[E] = [row for row in x.t[E] if row is not r]
    x.record("VAL-15", r["student_no"], "등록 행을 삭제", delta=TO_UNREGISTERED)

    grade = next(g for g in x.t["GRADE"] if g["STDNT_NO"] == seniors[-1])
    x.used.add(seniors.pop())
    x.record("VAL-03", grade["STDNT_NO"], "원점수 120", one("GRADE", x.change("GRADE", grade, SCORE=120.0), "RANGE_INVALID"))

    # 학생이 격리되면 그 학생을 가리키는 모든 행이 함께 격리된다. 다섯 원천에 모두 자료가 있는 졸업자를 고른다
    children = [t for t in STUDENT_COLUMN if t != "STUDENT"]
    owned = {t: Counter(r[STUDENT_COLUMN[t]] for r in x.t[t]) for t in children}
    r = x.job(lambda r: all(owned[t][r["student_no"]] for t in children))
    no = r["student_no"]
    student = x.change("STUDENT", x.students[no], GRAD_DT=None)
    x.record("VAL-16", no, "졸업생의 졸업일이 빔", one("STUDENT", student, "REQUIRED_MISSING"),
             *[(t, rows, "PARENT_QUARANTINED", len(rows), True) for t in children if (rows := [c for c in x.t[t] if c[STUDENT_COLUMN[t]] == no])],
             delta={"graduates": -1, "employed": -1, "local": -1}, graduate_quarantined=1)

    # 실습 오류는 재학생에게 넣어 참여 여부별 취업률을 바꾸지 않는다
    active = {s["STDNT_NO"] for s in x.t["STUDENT"] if s["STATUS_CD"] == enrolled}
    done = INTERN_STATES["COMPLETED"][x.u.index]
    # 위에서 격리한 학생의 실습이 있는 기업은 피한다. 한 행이 두 가지 이유로 파생 격리되면 어느 오류 때문인지 나눌 수 없다
    taken = {i["기업번호"] for i in x.t["INTERNSHIP"] if i["학번"] == no}
    active_companies = {a["기업번호"] for a in x.t["COMPANY_ACTIVITY"]}
    dropped = x.rng.choice([c for c in x.t["COMPANY"] if c["기업번호"] in active_companies - taken
                            and 3 <= sum(i["기업번호"] == c["기업번호"] for i in x.t["INTERNSHIP"]) <= 12])

    def intern(condition):
        row = next(i for i in x.t["INTERNSHIP"] if i["학번"] in active and i["학번"] not in x.used and i["상태"] == done
                   and i["기업번호"] != dropped["기업번호"] and condition(i))
        x.used.add(row["학번"])
        return row

    for test_id, description, reason, condition, values in (
            ("VAL-17", "없는 기업번호", "COMPANY_NOT_FOUND", lambda i: i["연도"] == 2025, lambda i: {"기업번호": "C-9999"}),
            ("VAL-18", "종료일이 시작일보다 빠름", "PERIOD_INVALID", lambda i: i["연도"] == 2025, lambda i: {"종료일": i["시작일"] - timedelta(days=1)}),
            ("VAL-19", "2026년 2월에 시작했는데 연도가 2026", "YEAR_MISMATCH", lambda i: i["시작일"] == date(2026, 1, 4),
             lambda i: {"시작일": date(2026, 2, 2), "종료일": i["종료일"] + (date(2026, 2, 2) - i["시작일"]), "연도": 2026})):
        row = intern(condition)
        x.record(test_id, row["학번"], description, one("INTERNSHIP", x.change("INTERNSHIP", row, **values(row)), reason))
    other = x.insert("COMPANY", dropped, 기업명=dropped["기업명"] + " 지사")
    x.record("VAL-20", None, "같은 기업번호에 다른 기업명", ("COMPANY", [dropped, other], "DUPLICATE_CONFLICT", 2, False),
             *[(t, rows, "PARENT_QUARANTINED", len(rows), True) for t in ("COMPANY_ACTIVITY", "INTERNSHIP")
               if (rows := [c for c in x.t[t] if c["기업번호"] == dropped["기업번호"]])])
    return x.finish()
