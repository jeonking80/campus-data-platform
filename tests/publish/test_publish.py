"""게시의 흐름, 대조, 실패 처리 (PUB-02~08, 32, VAL-33, SUP-06의 서비스 DB 부분)"""
import json
import logging
import threading
import time
from datetime import date, timedelta

import duckdb
import psycopg
import pytest

from pipeline import metrics, service_db
from pipeline.publish import DETAIL, PublishFailed, PublishRefused, choose
from pipeline.runner import DEPENDS
from school import DAYS, UNIVS

ONE, TWO, THREE = DAYS[:3]
BOTH = {"GAON": [], "NURI": []}
HISTORY = ("pipeline_run", "pipeline_year_count")       # 실패한 날에도 남는 실행 이력
REQUIRED = [s for s in DEPENDS if s != "INDUSTRY"]


@pytest.fixture
def published(world):
    """첫째 날을 게시하고 둘째 날의 데이터가 바뀐 상태"""
    world.save(ONE)
    assert world.publish(ONE) == BOTH
    world.grow()
    return world


# ── 정상 흐름 ──────────────────────────────────────────
def test_every_table_is_the_refined_data(world):
    """PUB-01, 02의 CI 부분: 행 수만이 아니라 모든 값이 정제한 데이터와 같다"""
    world.save(ONE)
    assert world.publish(ONE) == BOTH and world.active == "b"
    for code, s in world.schools.items():
        assert world.screen(code) == (ONE, "SUCCEEDED", [])
        rows = {t: [{k: v for k, v in r.items() if k not in ("slot", "university_id")} for r in world.sql(f"select * from svc.{t} where slot = 'b' and university_id = %s", (s.id,))] for t in DETAIL}
        students = {r["student_key"]: r for r in s.rows["student"]}
        graduates = [k for k, r in students.items() if r["status_code"] == "GRADUATED"]
        outcomes = {r["student_key"]: r for r in s.outcomes(ONE)}
        assert len(rows["employment"]) == len(graduates) == len(outcomes) == 30         # PUB-02. 등록이 없는 졸업자도 1행이 있다
        assert {str(r["student_key"]): r["outcome_code"] for r in rows["employment"]} == {k: r["outcome_code"] for k, r in outcomes.items()}
        assert {"UNKNOWN_UNREGISTERED", "UNKNOWN_QUARANTINED", "EMP_HEALTH_INS"} == {r["outcome_code"] for r in rows["employment"]}

        def same(table, source, *columns):
            key = lambda row: sorted((k, str(v)) for k, v in row.items() if k in columns)  # noqa: E731
            assert sorted(map(key, rows[table])) == sorted(key({**dict.fromkeys(columns), **r}) for r in source), table
        same("department", s.rows["department"], "department_key", "name", "college")
        same("student", s.rows["student"], "student_key", "department_key", "status_code", "grade_level", "admission_year", "graduated_on")
        same("student_pii", s.pii, "student_key", "student_no", "full_name", "phone", "email")
        same("professor", s.rows["professor"], "professor_key", "department_key")
        same("advisor_assignment", s.rows["advisor_assignment"], "student_key", "professor_key", "started_on", "ended_on")
        same("grade_record", [{**r, "course_name": "자료구조", "credits": "3.0"} for r in s.rows["grade"]], "grade_id", "student_key", "course_name", "year", "term", "credits", "is_passed")
        same("grade_score", [{**r, "raw_score": f"{r['raw_score']}.00"} for r in s.rows["grade"]], "grade_id", "student_key", "raw_score", "letter_grade")
        same("lms_enrollment", [{**r, "course_name": "연구윤리"} for r in s.rows["lms_enrollment"]], "enrollment_id", "student_key", "course_name", "status_code", "completed_at")
        same("program_participation", [{**r, "program_name": "2026 특강", "year": 2026} for r in s.rows["program_participation"]], "participation_id", "student_key", "program_name", "year", "status_code")
        same("company", s.rows["company"], "company_key", "name", "sido_code", "agreement_from", "agreement_to")
        same("internship", s.rows["internship"], "internship_id", "student_key", "company_key", "year", "started_on", "ended_on", "status_code")


def test_scope_of_staff(world):
    """취업지원: 졸업자, 수료자, 4학년 재학생. 사업단: 실습에 참여한 학생"""
    s = world.schools["GAON"]
    people = {"senior": s.student(grade=4), "junior": s.student(grade=3), "none": s.student(grade=None), "done": s.student(status="COMPLETED"),
              "resting": s.student(status="ON_LEAVE", grade=4), "left": s.student(status="WITHDRAWN", grade=4), "graduate": s.graduate()}
    s.intern(people["junior"], status="DROPPED")
    world.save(ONE)
    world.publish(ONE)
    found = {str(r["student_key"]): r for r in world.sql("select * from svc.student_scope where university_id = 1")}
    assert {n for n, k in people.items() if found[k]["career_scope"]} == {"senior", "done", "graduate"}
    assert {n for n, k in people.items() if found[k]["project_scope"]} == {"junior"}


def test_sup06_hidden_people_are_not_in_the_database(world, caplog):
    """숨긴 지표는 상태만 저장된다. 기록에도 인원이 없다. 숨기지 않은 지표는 값이 있다"""
    caplog.set_level(logging.DEBUG)
    world.save(ONE)
    publisher = world.publisher(ONE)
    publisher.publish(ONE)
    for code in UNIVS:
        rows = world.metrics(code)
        hidden = [r for r in rows if r["status"] == "SUPPRESSED"]
        assert any(r["department_key"] == "050" and r["metric_code"] == "EMP_RATE" for r in hidden)
        assert all(r["numerator"] is r["denominator"] is r["value"] is None for r in hidden) and any(r["status"] == "OK" for r in rows)
        runs, _ = choose(world.ops, UNIVS[code].id, ONE)
        metrics.load(publisher.aggregate, f"{world.root}/lake-refined/", code, runs)
        want = metrics.public(publisher.aggregate, code, ONE, 0)
        assert sorted(json.dumps([str(r[k]) if r[k] is None or isinstance(r[k], str) else float(r[k]) for k in want[0]]) for r in rows) == sorted(
            json.dumps([str(v) if v is None or isinstance(v, str) else float(v) for v in r.values()]) for r in want)
    assert caplog.text == ""


def test_val33_quarantine_has_no_raw_values(world):
    """격리 목록에 학번, 이름, 원래 값이 없다. 어제부터 격리 중인 행은 행을 읽은 실행도 남긴다"""
    s, raw = world.schools["GAON"], '{"학번": "2022010001", "이름": "김가온"}'
    row = {"origin": "INPUT", "row_key": "abc", "reason_code": "CODE_UNMAPPED", "is_derived": False, "other_reasons": [], "raw": raw}
    s.bad = {"STUDENT": [{**row, "row_no": 7, "column_name": "STATUS_CD"}],
             "GRADE": [{**row, "row_no": 3, "source_record_id": "55"}, {**row, "row_no": 3, "run_id": "어제의 실행", "origin": "CARRIED", "source_record_id": "56"}],
             "INTERNSHIP": [{**row, "row_no": 9, "reason_code": "PARENT_QUARANTINED", "is_derived": True}]}
    runs = s.save(ONE)
    world.schools["NURI"].save(ONE)
    assert world.publish(ONE) == BOTH
    found = world.sql("select * from svc.quarantine_item order by source_table, raw_run_id desc")
    assert {(r["run_id"], r["source_table"], r["raw_run_id"], r["row_no"], r["source_record_id"], r["is_derived"]) for r in found} == {
        (runs["HAKSA"], "STUDENT", runs["HAKSA"], 7, None, False), (runs["HAKSA_GRADE"], "GRADE", runs["HAKSA_GRADE"], 3, "55", False),
        (runs["HAKSA_GRADE"], "GRADE", "어제의 실행", 3, "56", False), (runs["INDUSTRY"], "INTERNSHIP", runs["INDUSTRY"], 9, None, True)}
    everything = json.dumps(world.sql("select * from svc.quarantine_item, svc.pipeline_run"), default=str, ensure_ascii=False)
    assert "2022010001" not in everything and "김가온" not in everything
    counts = {r["source_code"]: (r["read_count"], r["valid_count"], r["quarantined_count"]) for r in world.sql("select * from svc.pipeline_run where university_id = 1")}
    assert counts["HAKSA_GRADE"] == (62, 60, 2) and counts["LMS"] == (2, 2, 0)


RANGE = {"row_no": 3, "column_name": "SCORE", "reason_code": "RANGE_INVALID", "is_derived": False}


def listed(world):
    """{실행: (목록을 올렸는지, 목록의 행 수)}. 가온대"""
    return {r["run_id"]: (r["quarantine_listed"], r["n"]) for r in world.sql("""select run_id, quarantine_listed, (select count(*) from svc.quarantine_item q where q.run_id = r.run_id) n
                                                                               from svc.pipeline_run r where university_id = 1""")}


def test_pub36_quarantine_of_days_not_published(world):
    """게시하지 않고 지나간 날과 게시한 뒤 다시 처리한 날도 마지막으로 검증한 실행의 격리 목록이 있다. 올린 것은 다시 읽지 않는다"""
    s = world.schools["GAON"]
    s.bad = {"GRADE": [RANGE, {**RANGE, "row_no": 4}]}
    first = s.save(ONE)
    world.schools["NURI"].save(ONE)
    again = s.save(ONE, "HAKSA_GRADE")
    s.save(ONE, "HAKSA_GRADE", status="FAILED")
    world.save(TWO)
    assert world.publish(TWO) == BOTH
    found = listed(world)
    assert found[first["HAKSA_GRADE"]] == (False, 0) and found[again["HAKSA_GRADE"]] == (True, 2) and found[first["LMS"]] == (True, 0)
    assert sum(on for on, _ in found.values()) == 12                    # 이틀, 원천 6개

    third = s.save(TWO, "HAKSA_GRADE")                                  # 게시한 날을 다시 처리하고 다음 날만 게시한다
    world.save(THREE)
    publisher, read = world.publisher(THREE), []
    keep = publisher.quarantined
    publisher.quarantined = lambda plan, run: read.append(run["run_id"]) or keep(plan, run)
    assert publisher.publish(THREE) == BOTH
    assert listed(world)[third["HAKSA_GRADE"]] == (True, 2)
    assert len(read) == 13 and not set(read) & set(found)               # 새 날의 두 대학 12개와 다시 처리한 1개
    done = listed(world)
    assert world.publish(THREE) == BOTH and listed(world) == done       # 다시 게시해도 올렸다는 표시가 남는다


def test_pub36_old_quarantine_does_not_stop_publishing(world, caplog):
    """지난 기준일의 격리 목록을 읽지 못해도 게시하고, 올리지 못했다고 남긴다. 다음 게시에서 다시 올린다. 게시할 실행의 것이면 게시하지 않는다"""
    s = world.schools["GAON"]
    s.bad = {"GRADE": [RANGE]}
    old = s.save(ONE)
    world.schools["NURI"].save(ONE)
    file, = (world.root / "lake-quarantine").glob(f"HAKSA_GRADE/GRADE/univ=GAON/*/run={old['HAKSA_GRADE']}/*.parquet")
    hidden = file.rename(file.with_suffix(".hidden"))
    world.save(TWO)
    assert world.publish(TWO) == BOTH and listed(world)[old["HAKSA_GRADE"]] == (False, 0)
    assert f"GAON {ONE} HAKSA_GRADE의 격리 목록을 읽지 못했습니다" in caplog.text
    hidden.rename(file)
    world.save(THREE)
    assert world.publish(THREE) == BOTH and listed(world)[old["HAKSA_GRADE"]] == (True, 1)

    new = s.save(DAYS[3])
    world.schools["NURI"].save(DAYS[3])
    file, = (world.root / "lake-quarantine").glob(f"HAKSA_GRADE/GRADE/univ=GAON/*/run={new['HAKSA_GRADE']}/*.parquet")
    file.rename(file.with_suffix(".hidden"))
    assert world.publish(DAYS[3]) == {"GAON": ["PUBLISH"], "NURI": []}


def test_pub35_counts_by_survey_year(world):
    """취업 등록의 조사연도별 건수가 서비스 DB까지 온다. 합하면 실행 이력의 건수와 같다"""
    gaon, nuri = world.schools.values()
    gaon.bad = {"EMPLOYMENT": [{"origin": "INPUT", "row_key": None, "row_no": n, "reason_code": "REQUIRED_MISSING", "column_name": "survey_year", "is_derived": False, "other_reasons": [], "raw": "{}"} for n in (901, 902)]}
    run, other = gaon.save(ONE)["EMPLOYMENT"], nuri.save(ONE)["EMPLOYMENT"]
    good = len(gaon.rows["employment"])
    query = "select university_id u, run_id, survey_year y, read_count r, valid_count v, quarantined_count q, reread_count d from svc.pipeline_year_count order by 1, 3 nulls last"
    want = [(1, run, 2026, good, good, 0, 0), (1, run, None, 2, 0, 2, 0), (2, other, 2026, good, good, 0, 0)]
    for _ in range(2):                          # 다시 게시해도 늘지 않는다
        assert world.publish(ONE) == BOTH and [tuple(r.values()) for r in world.sql(query)] == want
    differ = """select r.run_id from svc.pipeline_run r left join svc.pipeline_year_count y using (run_id) where source_code = 'EMPLOYMENT'
                group by r.run_id having (sum(y.read_count), sum(y.valid_count), sum(y.quarantined_count)) is distinct from (r.read_count, r.valid_count, r.quarantined_count)"""
    assert world.sql(differ) == []
    # 90일이 지난 실행의 건수는 이력과 함께 지워지고, 그 전에 만든 실행처럼 연도별 기록이 없어도 게시된다
    with psycopg.connect(**world.ops.login, autocommit=True) as con:
        con.execute("delete from pipeline_year_count")
    later = ONE + timedelta(days=90)
    world.save(later)
    with psycopg.connect(**world.ops.login, autocommit=True) as con:
        con.execute("delete from pipeline_year_count")
    assert world.publish(later) == BOTH and world.sql(query) == []


# ── 실패한 대학 ─────────────────────────────────────────
@pytest.mark.parametrize("source", ("HAKSA", "LMS", "EMPLOYMENT"))
def test_pub03_failed_university_keeps_yesterday(published, source):
    before, counts = published.metrics("NURI"), published.counts("NURI")
    published.save(TWO, NURI=source)
    assert published.publish(TWO) == {"GAON": [], "NURI": [source]}
    assert published.screen("GAON") == (TWO, "SUCCEEDED", []) and published.screen("NURI") == (ONE, "FAILED", [source])
    assert published.active == "a" and published.counts("NURI") == counts and published.metrics("NURI") == before
    assert all(n == counts[t] + (t not in ("professor", "advisor_assignment")) for t, n in published.counts("GAON").items())
    # 고친 뒤 같은 기준일을 다시 게시한다
    published.schools["NURI"].save(TWO)
    assert published.publish(TWO) == BOTH and published.screen("NURI") == (TWO, "SUCCEEDED", [])
    assert published.counts("NURI") == published.counts("GAON") and published.sql("select count(*) n from svc.release")[0]["n"] == 4


def test_pub04_both_fail(published):
    before = published.snapshot()
    published.save(TWO, GAON="HAKSA", NURI="LMS")
    assert published.publish(TWO) == {"GAON": ["HAKSA"], "NURI": ["LMS"]}
    after = published.snapshot()
    assert {k for k in before if before[k] != after[k]} == {"published_university", *HISTORY}         # 상태와 실행 이력만 바뀐다
    assert published.screen("GAON") == (ONE, "FAILED", ["HAKSA"]) and published.screen("NURI") == (ONE, "FAILED", ["LMS"])
    assert {(r["source_code"], r["error_code"]) for r in published.sql("select * from svc.pipeline_run where status = 'FAILED'")} == {("HAKSA", "SOURCE_UNAVAILABLE"), ("LMS", "SOURCE_UNAVAILABLE")}


def test_pub05_never_published(world):
    assert world.screen("NURI") is None
    world.save(ONE, NURI="HAKSA")
    assert world.publish(ONE) == {"GAON": [], "NURI": ["HAKSA"]}
    assert world.screen("NURI") == (None, "FAILED", ["HAKSA"]) and world.metrics("NURI") == [] and set(world.counts("NURI").values()) == {0}
    world.save(TWO)
    assert world.publish(TWO) == BOTH and world.screen("NURI") == (TWO, "SUCCEEDED", [])


def test_pub06_publishing_the_same_day_again(published):
    old = published.metrics("GAON")
    published.save(ONE)
    assert published.publish(ONE) == BOTH
    releases = published.sql("select * from svc.release where university_id = 1")
    assert [r["as_of_date"] for r in releases] == [ONE] and releases[0]["release_id"] != old[0]["release_id"]
    assert published.sql("select count(distinct release_id) n from svc.metric_value where university_id = 1")[0]["n"] == 1
    rate = [next(r["denominator"] for r in rows if r["metric_code"] == "EMP_RATE" and r["ref_year"] == 2026 and r["department_key"] == r["segment"] == "*") for rows in (old, published.metrics("GAON"))]
    assert rate == [30, 31]


def test_pub07_rejected_excel_does_not_stop(published):
    """오늘의 재검사는 승인되고 새 엑셀만 거부됐다. 마지막 승인 파일과 받은 날짜가 남는다"""
    for code, school in published.schools.items():
        runs = school.save(TWO)
        if code == "GAON":
            rejected = school.save(TWO, "INDUSTRY", status="BLOCKED")["INDUSTRY"]
            used = runs["INDUSTRY"]
    assert published.publish(TWO) == BOTH
    release = published.sql("select * from svc.release where university_id = 1 and as_of_date = %s", (TWO,))[0]
    assert used in release["run_ids"] and rejected not in release["run_ids"] and release["industry_received_at"] == published.ops.get(used)["file_received_at"]
    assert published.sql("select status from svc.pipeline_run where run_id = %s", (rejected,))[0]["status"] == "BLOCKED"


def test_yesterdays_industry_without_todays_student(world):
    """오늘의 재검사까지 중단돼 어제 결과를 쓰는데, 실습한 학생 한 명이 오늘 명단에서 빠졌다"""
    s = world.schools["GAON"]
    gone = s.student()
    s.intern(gone)
    world.save(ONE)
    world.publish(ONE)
    assert world.counts("GAON")["internship"] == 13
    s.rows["student"], s.pii = ([r for r in rows if r["student_key"] != gone] for rows in (s.rows["student"], s.pii))
    s.save(TWO, *REQUIRED)
    s.save(TWO, "INDUSTRY", status="BLOCKED")
    world.schools["NURI"].save(TWO)
    assert world.publish(TWO) == BOTH and world.counts("GAON")["internship"] == 12 and world.screen("GAON")[0] == TWO
    release = world.sql("select * from svc.release where university_id = 1 and as_of_date = %s", (TWO,))[0]
    assert world.ops.accepted_on(1, "INDUSTRY", ONE)["run_id"] in release["run_ids"]


def test_university_without_any_industry_file(world):
    for code, s in world.schools.items():
        s.save(ONE, *([] if code == "NURI" else REQUIRED))
    assert world.publish(ONE) == BOTH
    assert world.counts("GAON")["internship"] == world.counts("GAON")["company"] == 0 < world.counts("NURI")["company"]
    assert "COMPANY_COUNT" not in {r["metric_code"] for r in world.metrics("GAON")}
    assert world.sql("select industry_received_at from svc.release where university_id = 1")[0]["industry_received_at"] is None


# ── 대조 ───────────────────────────────────────────────
def drop_one(world, table, condition="true"):
    """비활성 슬롯에 넣는 행 하나를 조용히 빠뜨린다"""
    slot = "b" if world.active == "a" else "a"
    world.sql(f"""create sequence svc.dropped; grant usage on sequence svc.dropped to publisher;
                  create function svc.lose() returns trigger language plpgsql as $$ begin if {condition} and nextval('svc.dropped') = 1 then return null; end if; return new; end $$;
                  grant execute on function svc.lose() to publisher;
                  create trigger lose before insert on svc.{table}_{slot} for each row execute function svc.lose()""")


@pytest.mark.parametrize("table", ("grade_score", "employment", "student_scope", "program_participation"))
def test_pub08_lost_row(published, caplog, table):
    before = published.metrics("NURI")
    drop_one(published, table, "new.university_id = 2")
    published.save(TWO)
    counts = published.counts("NURI")
    assert published.publish(TWO) == {"GAON": [], "NURI": ["PUBLISH"]}
    assert published.screen("GAON") == (TWO, "SUCCEEDED", []) and published.screen("NURI") == (ONE, "FAILED", ["PUBLISH"])
    assert published.counts("NURI") == counts and published.metrics("NURI") == before
    n = counts[table] + 1
    assert f"게시 실패 NURI: {table}: 넣어야 할 {n}행, 비활성 슬롯 {n - 1}행" in caplog.text


def test_lost_row_while_carrying_stops_everything(published):
    """실패한 대학의 직전 데이터를 옮기다 잃어버리면 전환하지 않는다. 갱신에 실패한 것은 두 대학 모두에 표시한다"""
    before = published.snapshot()
    drop_one(published, "lms_enrollment", "new.university_id = 2")
    published.save(TWO, NURI="LMS")
    with pytest.raises(PublishFailed, match="^Mismatch "):
        published.publish(TWO)
    after = published.snapshot()
    assert {k for k in before if before[k] != after[k]} == {"published_university", *HISTORY}
    assert published.screen("GAON") == (ONE, "FAILED", ["PUBLISH"]) and published.screen("NURI") == (ONE, "FAILED", ["LMS"])


@pytest.mark.parametrize("table, bucket, reason", (("student", "lake-pii", "student_pii: 넣어야 할 61행, 비활성 슬롯 60행"), ("lms_enrollment", "lake-refined", "LMS_ENROLLMENT: 승인할 때 61행, 정제 영역 60행"),
                                                   ("internship", "lake-refined", "INTERNSHIP: 승인할 때"), ("course", "lake-refined", "COURSE: 승인할 때"), ("graduate_outcome", "lake-refined", "검산과 다릅니다")))
def test_damaged_file_in_the_lake(published, caplog, table, bucket, reason):
    """정제한 파일의 행 수가 승인할 때와 다르거나 함께 만든 파일끼리 맞지 않으면 그 대학만 실패한다"""
    published.save(TWO)
    (file,) = (published.root / bucket / table / "univ=NURI" / f"as_of={TWO}").glob("run=*/*.parquet")
    con = duckdb.connect()
    con.execute(f"create table t as from read_parquet('{file}', hive_partitioning = false)")
    con.execute(f"copy (from t limit (select count(*) - 1 from t)) to '{file}'")
    assert published.publish(TWO) == {"GAON": [], "NURI": ["PUBLISH"]} and published.screen("NURI") == (ONE, "FAILED", ["PUBLISH"])
    assert reason in caplog.text


def test_failure_does_not_show_raw_values(published, caplog):
    """DB의 오류 문구에는 넣으려던 값이 들어 있다. 기록에는 종류와 오류 번호, 위치만 남긴다"""
    published.schools["NURI"].pii[-1]["student_no"] = None
    published.save(TWO)
    assert published.publish(TWO) == {"GAON": [], "NURI": ["PUBLISH"]}
    assert "게시 실패 NURI: NotNullViolation 23502 (" in caplog.text and "이름NURI" not in caplog.text and "NO-NURI" not in caplog.text


def test_failure_after_loading_keeps_the_old_result(published):
    """마지막 트랜잭션에서 실패해도 되돌아가고, 갱신에 실패했다고 표시한다"""
    published.sql("alter table svc.metric_value add constraint broken check (metric_code <> 'EMP_RATE') not valid")
    before = published.snapshot()
    published.save(TWO)
    with pytest.raises(PublishFailed, match="^CheckViolation 23514") as e:
        published.publish(TWO)
    assert "EMP_RATE" not in str(e.value) and {k for k, v in published.snapshot().items() if before[k] != v} == {"published_university", *HISTORY}
    assert published.screen("GAON") == (ONE, "FAILED", ["PUBLISH"])


@pytest.mark.parametrize("failed", ([], ["HAKSA"]))
@pytest.mark.parametrize("table, column", (("pipeline_run", "source_code"), ("quarantine_item", "reason_code")))
def test_failure_in_the_history_is_still_shown(published, table, column, failed):
    """실행 이력을 저장하다 실패해도 갱신에 실패했다는 표시는 남는다"""
    published.sql(f"alter table svc.{table} add constraint broken check ({column} is null) not valid")
    for s in published.schools.values():
        s.bad["GRADE"] = [{"row_no": 1, "source_record_id": "1", "column_name": "SCORE", "reason_code": "RANGE_INVALID", "is_derived": False}]
    before = published.snapshot()
    published.save(TWO)
    for s in published.schools.values():
        for source in failed:
            s.save(TWO, source, status="FAILED")
    with pytest.raises(PublishFailed, match="^CheckViolation 23514"):
        published.publish(TWO)
    changed = {k for k, v in published.snapshot().items() if before[k] != v}
    assert "published_university" in changed <= {"published_university", "pipeline_run"}
    assert published.screen("GAON") == published.screen("NURI") == (ONE, "FAILED", failed or ["PUBLISH"])


def test_ops_database_is_down(published, monkeypatch):
    monkeypatch.setitem(published.ops.login, "port", 1)
    with pytest.raises(PublishFailed, match="^OperationalError"):
        published.publish(TWO)


# ── 시작하지 않는 경우 ──────────────────────────────────────
def refused(world, day, message):
    before = world.snapshot()
    with pytest.raises(PublishRefused, match=message):
        world.publish(day)
    assert world.snapshot() == before


def test_refused_days(published):
    published.save(TWO)
    published.publish(TWO)
    refused(published, ONE, "되돌릴 수 없습니다")
    refused(published, THREE, "기록이 없습니다")
    with pytest.raises(PublishRefused, match="끝나지 않아"):
        published.publisher(TWO).publish(THREE)


def test_refused_after_a_failed_later_day(published):
    """둘째 날에 두 대학이 모두 실패했어도 첫째 날로 돌아가지 않는다. 화면의 '갱신 실패'가 사라지면 안 된다"""
    published.save(TWO, GAON="HAKSA", NURI="HAKSA")
    published.publish(TWO)
    refused(published, ONE, "되돌릴 수 없습니다")


@pytest.mark.parametrize("alone", (False, True))
def test_refused_while_collecting_or_reprocessing(published, alone):
    published.save(TWO)
    with published.ops.university(2, alone=alone) as held:
        assert held
        refused(published, TWO, "누리대학교의 수집이나 재처리가 실행 중")
    assert published.publish(TWO) == BOTH


def test_only_one_publish_at_a_time(published, monkeypatch):
    monkeypatch.setattr("pipeline.publish.LOCK_WAIT", "200ms")
    published.save(TWO)
    with psycopg.connect(**published.admin, autocommit=True) as con:
        con.execute("select pg_advisory_lock(20262, 1)")
        refused(published, TWO, "다른 게시가 실행 중")
    assert published.publish(TWO) == BOTH


def test_pub32_too_soon_after_switching(published):
    """전환한 지 60초가 지나지 않으면 옛 슬롯을 읽는 조회가 남아 있을 수 있다"""
    published.sql("update svc.published_state set min_gap = '60 seconds'")
    published.save(TWO)
    refused(published, TWO, "지나지 않아")


def test_pub31_waits_for_a_reader(published):
    """조회가 옛 슬롯을 잡고 있으면 기다렸다가 비운다"""
    published.save(TWO)
    slot, waited = "a" if published.active == "b" else "b", []
    with psycopg.connect(**published.admin) as reader:
        reader.execute(f"select count(*) from svc.student_{slot}")
        publisher = published.publisher(TWO)
        publisher.clock.sleep = lambda s: (waited.append(s), reader.rollback())
        assert publisher.publish(TWO) == BOTH and waited == [3]


def test_reader_that_never_ends(published, monkeypatch):
    monkeypatch.setattr("pipeline.publish.RESET_TRIES", 2)
    published.save(TWO)
    with psycopg.connect(**published.admin) as reader:
        reader.execute(f"select count(*) from svc.student_{'a' if published.active == 'b' else 'b'}")
        refused(published, TWO, "슬롯을 비우지 못했습니다")


# ── 게시할 실행 고르기 ──────────────────────────────────────
def test_choose_takes_only_fresh_accepted_runs(world):
    s = world.schools["GAON"]
    first = s.save(ONE)
    assert {k: r["run_id"] for k, r in choose(world.ops, 1, ONE)[0].items()} == first and choose(world.ops, 1, ONE)[1] == []
    s.save(ONE, "LMS")                          # LMS만 다시 수집하면 LMS_ENROLL은 옛 명단으로 검사한 것이다
    assert choose(world.ops, 1, ONE)[1] == ["LMS_ENROLL"]
    s.save(ONE, "HAKSA")
    assert choose(world.ops, 1, ONE)[1] == ["HAKSA_GRADE", "LMS", "EMPLOYMENT"]
    s.save(ONE)
    s.save(ONE, "HAKSA_GRADE", status="BLOCKED")
    assert choose(world.ops, 1, ONE)[1] == ["HAKSA_GRADE"]
    s.save(ONE, "HAKSA_GRADE")
    assert choose(world.ops, 1, ONE)[1] == [] and choose(world.ops, 1, TWO)[1] == ["HAKSA"]      # 어제 결과를 오늘 것으로 쓰지 않는다


def test_choose_finds_an_unfinished_reprocess(world):
    """앞날만 재처리되면 오늘의 결과는 옛 상태를 이어받은 것이다"""
    s = world.schools["GAON"]
    s.save(ONE)
    s.save(TWO)
    s.save(ONE, "HAKSA_GRADE")
    assert choose(world.ops, 1, TWO)[1] == ["HAKSA_GRADE"] and choose(world.ops, 1, ONE)[1] == []


@pytest.mark.parametrize("status", ("BLOCKED", "FAILED"))
def test_choose_finds_an_unfinished_reprocess_of_industry(published, status):
    """산학협력은 평소의 거부로는 게시를 막지 않지만, 재처리가 끝나지 않았으면 옛 규칙의 결과라 쓰지 않는다"""
    s = published.schools["GAON"]
    published.save(TWO)
    s.save(ONE)                                 # 두 날을 재처리하다가 마지막 날의 산학협력에서 멈춤
    s.save(TWO, *REQUIRED)
    s.save(TWO, "INDUSTRY", status=status)
    assert choose(published.ops, 1, TWO)[1] == ["INDUSTRY"] and choose(published.ops, 1, ONE)[1] == []
    before = published.counts("GAON")
    assert published.publish(TWO) == {"GAON": ["INDUSTRY"], "NURI": []}
    assert published.counts("GAON") == before and published.screen("GAON") == (ONE, "FAILED", ["INDUSTRY"])
    s.save(TWO, "INDUSTRY")
    assert choose(published.ops, 1, TWO)[1] == []


@pytest.mark.parametrize("status", ("BLOCKED", "FAILED"))
def test_choose_finds_an_unfinished_reprocess_of_industry_in_one_day(world, status):
    s = world.schools["GAON"]
    first = s.save(ONE)
    for source in REQUIRED:
        s.save(ONE, source, raw_run_id=first[source])
    s.save(ONE, "INDUSTRY", status=status)
    assert choose(world.ops, 1, ONE)[1] == ["INDUSTRY"]


def test_industry_is_not_blamed_for_its_parent(world):
    """학사에서 멈춘 재처리는 산학협력을 시작하지 못한 것이므로 학사만 적는다"""
    s = world.schools["GAON"]
    s.save(ONE)
    s.save(TWO)
    s.save(ONE)
    s.save(TWO, "HAKSA", status="BLOCKED")
    assert choose(world.ops, 1, TWO)[1] == ["HAKSA"]


def test_dead_run_is_a_failure(world):
    s = world.schools["GAON"]
    s.save(ONE)
    s.save(ONE, "EMPLOYMENT", status="RUNNING")
    assert choose(world.ops, 1, ONE)[1] == ["EMPLOYMENT"]


# ── 보관 ───────────────────────────────────────────────
def test_old_releases_and_runs_are_removed(published):
    """90일이 지나면 달마다 마지막 게시만 남긴다. 실행 이력은 모두 지운다"""
    old = [TWO - timedelta(days=89), TWO - timedelta(days=90), date(2026, 8, 31), date(2026, 8, 30), date(2026, 7, 30), date(2026, 7, 29)]
    for d in old:
        published.sql("insert into svc.release values (%s, 1, %s)", (f"old-{d}", d))
        published.sql("insert into svc.pipeline_run (run_id, university_id, source_code, as_of_date, status, started_at) values (%s, 1, 'LMS', %s, 'FAILED', now())", (f"old-{d}", d))
    assert old[1] == date(2026, 9, 21)
    published.save(TWO, NURI="LMS")
    published.publish(TWO)
    assert {r["as_of_date"] for r in published.sql("select * from svc.release where university_id = 1")} == {ONE, TWO, old[0], date(2026, 8, 31), date(2026, 7, 30)}
    assert {r["as_of_date"] for r in published.sql("select * from svc.pipeline_run where university_id = 1")} == {ONE, TWO, old[0]}


def test_approval_after_publishing_updates_the_history(published):
    published.schools["GAON"].save(TWO)
    run = published.schools["GAON"].save(TWO, "EMPLOYMENT", status="BLOCKED")["EMPLOYMENT"]
    published.schools["NURI"].save(TWO)
    assert published.publish(TWO) == {"GAON": ["EMPLOYMENT"], "NURI": []}
    status = lambda: published.sql("select status from svc.pipeline_run where run_id = %s", (run,))[0]["status"]  # noqa: E731
    assert status() == "BLOCKED"
    published.ops.approve(run, "운영자", "확인함", published.ops.get(run)["finished_at"])
    assert published.publish(TWO) == BOTH and status() == "ACCEPTED"


# ── 동시 조회 ────────────────────────────────────────────
def test_pub30_readers_never_see_a_mixture(world):
    """조회를 계속하면서 5회 게시한다. 한 트랜잭션에서 읽은 기준일, 행 수, 지표가 언제나 같은 게시의 것이다"""
    world.save(ONE)
    world.publish(ONE)
    seen, stop, errors = [], threading.Event(), []

    def read():
        try:
            with psycopg.connect(**world.admin, options="-c role=app_user") as con:
                con.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
                while not stop.is_set():
                    with con.transaction():
                        con.execute("select set_config('app.university_id', '1', true), set_config('app.role', 'CAREER_STAFF', true)")
                        day, people = con.execute("""select as_of_date, m.denominator from svc.published_university join svc.release using (release_id) join svc.metric_value m using (release_id)
                                                     where metric_code = 'EMP_RATE' and ref_year = 2026 and department_key = '*' and segment = '*'""").fetchone()
                        graduates = con.execute("select count(*) from svc.employment").fetchone()[0]
                        students, jobs = con.execute("select (select count(*) from svc.student), (select count(*) from svc.company)").fetchone()
                    seen.append((day, int(people), graduates, students, jobs))
        except Exception as e:
            errors.append(e)

    readers = [threading.Thread(target=read) for _ in range(3)]
    for r in readers:
        r.start()
    try:
        for day in (*DAYS[1:], DAYS[-1]):
            world.grow()
            world.save(day)
            assert world.publish(day) == BOTH
    finally:
        stop.set()
        for r in readers:
            r.join()
    assert not errors and len(seen) > 100 and {s[0] for s in seen} == set(DAYS)
    # 날마다 졸업자가 1명 는다. 취업지원 담당자는 4학년 7명도 본다. 마지막 날은 두 번 게시했다
    allowed = {(d, 30 + i, 30 + i, 37 + i, 1 + i) for i, d in enumerate(DAYS)} | {(DAYS[-1], 35, 35, 42, 6)}
    assert set(seen) <= allowed


def test_pub33_reader_and_reset_do_not_wait_for_each_other(published):
    """이름 순서로 뒤의 표를 쥔 조회가 앞의 표를 읽으려는 순간에 슬롯을 비운다. 여러 표를 쥐고 기다리면 교착이 되어 둘 중 하나가 오류로 끝난다"""
    published.save(TWO)
    result = []
    publishing = threading.Thread(target=lambda: result.append(published.publish(TWO)))
    with psycopg.connect(**published.admin, options="-c role=app_user") as reader:
        reader.execute("select set_config('app.university_id', '1', true), set_config('app.role', 'CAREER_STAFF', true)")
        reader.execute("select count(*) from svc.department")
        publishing.start()
        with psycopg.connect(**published.admin, autocommit=True) as con:        # 비우기가 시작될 때까지
            while not con.execute("select 1 from pg_stat_activity where datname = current_database() and query like '%%reset_inactive_slot%%' and pid <> pg_backend_pid()").fetchone():
                time.sleep(0.01)
        time.sleep(0.3)
        started = time.monotonic()
        reader.execute("set local lock_timeout = '500ms'")
        assert reader.execute("select (select count(*) from svc.advisor_assignment), (select count(*) from svc.company)").fetchone()[1] == 1
        assert time.monotonic() - started < 0.5
    publishing.join()
    assert result == [BOTH]


def test_publishing_removes_expired_logs(world):
    """ROL-15 게시할 때마다 2년이 지난 열람 기록과 3년이 지난 변경 이력을 지운다. 기간이 남은 것은 그대로 둔다"""
    world.save(ONE)
    world.sql("insert into svc.sso_config (issuer, university_id, client_id) values ('https://idp.example/log', 1, 'web')")
    world.sql("insert into svc.user_account (university_id, issuer, subject, role) values (1, 'https://idp.example/log', 'x', 'CAREER_STAFF')")
    world.sql("""insert into svc.access_log (accessed_at, university_id, user_id, role, student_key, resource)
                 select now() - make_interval(days => d), 1, user_id, role, gen_random_uuid(), d::text from svc.user_account, unnest(array[0, 700, 740]) d""")
    world.sql("insert into svc.change_log (changed_at, for_platform, target, target_key, action) select now() - make_interval(days => d), true, 'university', d::text, 'UPDATE' from unnest(array[740, 1090, 1100]) d")
    assert world.publish(ONE) == {"GAON": [], "NURI": []}
    assert [r["resource"] for r in world.sql("select resource from svc.access_log order by 1")] == ["0", "700"]
    assert [r["target_key"] for r in world.sql("select target_key from svc.change_log where changed_at < now() - interval '1 day' order by changed_at")] == ["1090", "740"]


# ── 준비 명령 ────────────────────────────────────────────
def test_prepare_does_not_touch_a_changed_schema(published, databases, monkeypatch, tmp_path):
    admin, name, _ = databases
    before = published.snapshot()
    service_db.prepare(admin, name, {}, UNIVS.values())
    changed = tmp_path / "changed"
    changed.mkdir()
    for f in ("roles.sql", "schema.sql"):
        (changed / f).write_text((service_db.FOLDER / f).read_text(encoding="utf-8") + "\n", encoding="utf-8")
    monkeypatch.setattr(service_db, "FOLDER", changed)
    with pytest.raises(service_db.SchemaChanged):
        service_db.prepare(admin, name, {}, UNIVS.values())
    assert published.snapshot() == before
    published.sql("update svc.university set name = '화면에서 바꾼 이름' where university_id = 1")
    monkeypatch.undo()
    docs = published.sql("select * from svc.regulation_doc order by university_id, title, location")
    published.sql("update svc.regulation_doc set location = 'X' || location, body = '옛 내용'")
    service_db.prepare(admin, name, {}, UNIVS.values())
    # 규정 문서는 파일이 원본이라 다시 넣고, 화면에서 바꾸는 대학 이름은 그대로 둔다
    assert published.sql("select * from svc.regulation_doc order by university_id, title, location") == docs and {d["university_id"] for d in docs} == {None, 1, 2}
    assert published.sql("select name from svc.university where university_id = 1")[0]["name"] == "화면에서 바꾼 이름"
    service_db.prepare(admin, name, {}, UNIVS.values(), reset=True)
    assert published.screen("GAON") is None and published.sql("select count(*) n from svc.university")[0]["n"] == 2


def test_history_stops_at_the_published_day(world):
    """이미 수집한 다음 날의 실행은 그날을 게시할 때 넣는다"""
    world.save(ONE)
    world.save(TWO)
    assert world.publish(ONE) == BOTH and {r["as_of_date"] for r in world.sql("select * from svc.pipeline_run")} == {ONE}
    assert world.publish(TWO) == BOTH and len(world.sql("select * from svc.pipeline_run")) == 24
