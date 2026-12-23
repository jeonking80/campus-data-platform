"""7일치 변경 이력(DAYS). 마지막 날의 상태가 기본 세트와 같아지도록 과거로 되돌린 시작 상태와 변경 목록을 만든다.

수집은 기준일 다음 날 05시에 한다고 본다. 변경마다 두 시각을 구분한다.
- 수정 시각: 행에 적힌 시각. 증분 수집이 보는 값
- 보이는 시각: 원천에서 실제로 조회되기 시작한 시각. 늦게 반영된 행은 수정 시각보다 늦다
"""
from datetime import date, datetime, timedelta

from .clean import kst, letter
from .reference import KEYS, LMS_STATES, OUTCOMES, STATUSES

DAYS = [date(2026, 12, 17) + timedelta(days=i) for i in range(7)]      # 20일이 일요일
COLLECT_HOUR = 5
A, V, Q = "없음", "유효", "격리"
UPDATED = {"GRADE": "UPD_DT", "STUDENT": "UPD_DT", "LMS_ENROLLMENT": "updated_at", "PROGRAM_PARTICIPATION": "updated_at", "EMPLOYMENT": "updated_at"}


def at(day, hour):
    return datetime(2026, 12, day, hour)


class Timeline:
    def __init__(self, builder, tables):
        self.b, self.u, self.final, self.rng = builder, builder.u, tables, builder.rng("DAYS")
        self.initial = {name: list(rows) for name, rows in tables.items()}
        self.events, self.cases = [], []
        status = {s["STDNT_NO"]: s["STATUS_CD"] for s in tables["STUDENT"]}
        self.enrolled = STATUSES["ENROLLED"][self.u.index]
        newcomer = builder.newcomer["no"]
        self.pool = {t: self.rng.sample([r for r in tables[t] if status[r[col]] == self.enrolled and r[col] != newcomer], 400)
                     for t, col in (("GRADE", "STDNT_NO"), ("LMS_ENROLLMENT", "student_no"), ("PROGRAM_PARTICIPATION", "student_no"))}
        self.used = set()

    def pick(self, table, condition=lambda r: True):
        """사례마다 다른 학생의 행을 쓴다"""
        column = "STDNT_NO" if table == "GRADE" else "student_no"
        row = next(r for r in self.pool[table] if r[column] not in self.used and condition(r))
        self.used.add(row[column])
        return row

    def same(self, table, a, b):
        # 취업 등록은 업무 키가 같은 중복이 있을 수 있어 행 번호로 구분한다
        keys = ("record_id",) if table == "EMPLOYMENT" else KEYS[table]
        return all(a[k] == b[k] for k in keys)

    def start(self, table, row, values):
        """시작 상태에서 row를 values로 바꾼다. None이면 없앤다"""
        rows = self.initial[table]
        i = next((i for i, r in enumerate(rows) if self.same(table, r, row)), None)
        if values is None:
            del rows[i]
        elif i is None:
            rows.append({**row, **values})
        else:
            rows[i] = {**row, **values}

    def put(self, table, row, visible, updated=None, **values):
        stamp = updated or visible
        if table in UPDATED:
            values[UPDATED[table]] = kst(stamp) if table == "EMPLOYMENT" else stamp
        self.events.append({"visible_at": visible, "op": "upsert", "table": table, "row": {**row, **values}})

    def delete(self, table, row, visible):
        keys = ("record_id",) if table == "EMPLOYMENT" else KEYS[table]
        self.events.append({"visible_at": visible, "op": "delete", "table": table, "key": {k: row[k] for k in keys}})

    def case(self, tests, table, row, description, states, **extra):
        self.cases.append({"tests": tests, "univ": self.u.code, "table": table, "key": {k: row[k] for k in KEYS[table]}, "description": description,
                           "days": {d.isoformat(): s for d, s in zip(DAYS, states)}, **extra})

    def new_row(self, table, column, start=900001):
        """기본 세트에 없는 행. 이력 도중에 삭제된다"""
        used = sum(r[column] >= start for r in self.initial[table])
        return {**self.pick(table), column: start + used}

    def build(self):
        self.grades()
        self.lms()
        self.students()
        self.employment()
        self.events.sort(key=lambda e: e["visible_at"])
        return self.initial, self.events, self.cases

    def grades(self):
        G = "GRADE"
        for tests, text, visible, updated, states in (
                (["STA-03"], "신규 입력", at(18, 10), None, [A, V, V, V, V, V, V]),
                (["STA-07"], "2일 늦게 반영", at(19, 9), at(17, 9), [A, A, V, V, V, V, V]),
                (["STA-08"], "5일 늦게 반영. 일요일 전체 키 대조에서 찾음", at(19, 12), at(14, 12), [A, A, A, V, V, V, V]),
                (["STA-13"], "일요일 기준일의 증분 범위 안에서 신규 입력", at(20, 10), None, [A, A, A, V, V, V, V]),
                (["STA-10"], "일요일 기준일이 지난 뒤, 수집하기 전에 신규 입력", at(21, 1), None, [A, A, A, A, V, V, V])):
            r = self.pick(G)
            self.start(G, r, None)
            self.put(G, r, visible, updated)
            self.case(tests, G, r, text, states)
        for tests, text, visible, updated, changed in ((["STA-02"], "점수 정정", at(21, 14), None, 4),
                                              (["STA-10"], "일요일 기준일이 지난 뒤, 수집하기 전에 점수 정정", at(21, 1), None, 4),
                                              (["STA-13"], "일요일 기준일의 증분 범위 안에서 점수 정정", at(20, 11), None, 3),
              (["STA-08"], "5일 늦게 반영된 점수 정정. 일요일 전체 키 대조에서 찾음", at(19, 13), at(14, 13), 3)):
            r = self.pick(G, lambda r: r["SCORE"] >= 20)
            old = round(r["SCORE"] - 10, 1)
            self.start(G, r, {"SCORE": old, "GRD": letter(old)})
            self.put(G, r, visible, updated)
            self.case(tests, G, r, text, [V] * 7, column="SCORE", values={d.isoformat(): r["SCORE"] if i >= changed else old for i, d in enumerate(DAYS)})
        r = self.new_row(G, "GRADE_ID")
        self.start(G, r, {})
        self.delete(G, r, at(18, 11))
        self.case(["STA-09"], G, r, "삭제. 일요일 전체 키 대조에서 찾음", [V, V, V, A, A, A, A])
        r = self.pick(G)
        # 첫날의 시각이어야 다음 3일의 증분 범위에 들어가 매일 다시 읽힌다
        self.start(G, r, {"SCORE": 120.0, "UPD_DT": at(17, 10)})
        self.put(G, r, at(21, 15))
        self.case(["STA-04"], G, r, "처음부터 격리, 나중에 정정", [Q, Q, Q, Q, V, V, V], reason="RANGE_INVALID")
        r = self.pick(G)
        self.put(G, r, at(18, 13), SCORE=120.0)
        self.put(G, r, at(22, 10))
        self.case(["STA-05"], G, r, "정상이던 행이 오류로 바뀌었다가 정정됨", [V, Q, Q, Q, Q, V, V], reason="RANGE_INVALID")
        r = self.new_row(G, "GRADE_ID")
        self.start(G, r, {"SCORE": 120.0})
        self.delete(G, r, at(18, 12))
        self.case(["STA-14"], G, r, "격리 중에 삭제", [Q, Q, Q, A, A, A, A], reason="RANGE_INVALID")

    def lms(self):
        L, P = "LMS_ENROLLMENT", "PROGRAM_PARTICIPATION"
        r = self.pick(L, lambda r: r["enrolled_on"] >= date(2026, 9, 1) and r["completed_at"])
        done = at(21, 16)
        self.start(L, r, {"status": LMS_STATES["IN_PROGRESS"][self.u.index], "progress_pct": 80, "completed_at": None})
        self.put(L, r, done)
        self.case(["STA-02"], L, r, "진행 중에서 이수 완료로 바뀜", [V] * 7, column="progress_pct",
                  values={d.isoformat(): 100 if i >= 4 else 80 for i, d in enumerate(DAYS)})
        r = self.pick(L)
        self.start(L, r, None)
        self.put(L, r, at(19, 20))
        self.case(["STA-03"], L, r, "신규 수강", [A, A, V, V, V, V, V])
        r = self.new_row(L, "enrollment_id")
        self.start(L, r, {})
        self.delete(L, r, at(18, 11))
        self.case(["STA-09"], L, r, "삭제. 일요일 전체 키 대조에서 찾음", [V, V, V, A, A, A, A])
        r = self.pick(P)
        self.start(P, r, None)
        self.put(P, r, at(22, 11))
        self.case(["STA-03"], P, r, "신규 비교과 참여", [A, A, A, A, A, V, V])

    def students(self):
        S, no = "STUDENT", self.b.newcomer["no"]
        rows = {s["STDNT_NO"]: s for s in self.final[S]}
        grade = next(g for g in self.final["GRADE"] if g["STDNT_NO"] == no)
        advisor = next(a for a in self.final["ADVISOR"] if a["STDNT_NO"] == no)
        for table, row in ((S, rows[no]), ("GRADE", grade), ("ADVISOR", advisor)):
            self.start(table, row, None)
        self.put("GRADE", grade, at(18, 15))
        self.put(S, rows[no], at(19, 10))
        self.put("ADVISOR", advisor, at(19, 10))
        self.case(["STA-06"], "GRADE", grade, "성적이 학생보다 하루 먼저 들어옴", [A, Q, V, V, V, V, V], reason="STUDENT_NOT_FOUND")
        for table, row in ((S, rows[no]), ("ADVISOR", advisor)):
            self.case(["STA-06"], table, row, "학생 등록", [A, A, V, V, V, V, V])

        def candidates(status):
            return [s for s in self.final[S] if s["STATUS_CD"] == STATUSES[status][self.u.index] and s["STDNT_NO"] not in self.used and s["STDNT_NO"] != no]

        depts = [d.code for d in self.u.depts if d.quota >= 50]
        for label, status, column, old, visible, changed in (
                ("휴학", "ON_LEAVE", "STATUS_CD", lambda s: self.enrolled, at(19, 14), 2),
                ("복학", "ENROLLED", "STATUS_CD", lambda s: STATUSES["ON_LEAVE"][self.u.index], at(21, 11), 4),
                ("전과", "ENROLLED", "DEPT_CD", lambda s: next(d for d in depts if d != s["DEPT_CD"]), at(18, 11), 1)):
            s = self.rng.choice([s for s in candidates(status) if s["DEPT_CD"] in depts])
            self.used.add(s["STDNT_NO"])
            before = old(s)
            self.start(S, s, {column: before})
            self.put(S, s, visible)
            self.case(["GEN-03"], S, s, label, [V] * 7, column=column, values={d.isoformat(): s[column] if i >= changed else before for i, d in enumerate(DAYS)})

    def employment(self):
        E = "EMPLOYMENT"
        code = {name: codes[self.u.index] for name, codes in OUTCOMES.items()}
        jobs = self.rng.sample([r for r in self.final[E] if r["survey_year"] == 2026 and r["outcome_code"] == code["EMP_HEALTH_INS"]
                                and r["employed_on"] and r["employed_on"] <= date(2026, 12, 1)], 3)
        self.start(E, jobs[0], None)
        self.put(E, jobs[0], at(19, 11))
        self.case(["RUN-01"], E, jobs[0], "신규 취업 등록", [A, A, V, V, V, V, V])
        before = {"outcome_code": code["NOT_EMPLOYED"], "company_name": None, "work_sido": None, "employed_on": None}
        self.start(E, jobs[1], before)
        self.put(E, jobs[1], at(21, 10))
        self.case(["RUN-01"], E, jobs[1], "미취업에서 취업으로 바뀜", [V] * 7, column="outcome_code",
                  values={d.isoformat(): jobs[1]["outcome_code"] if i >= 4 else before["outcome_code"] for i, d in enumerate(DAYS)})
        double = {**jobs[2], "record_id": 900001}
        self.put(E, double, at(19, 15))
        self.delete(E, double, at(21, 15))
        self.case(["RUN-01"], E, jobs[2], "19일에 두 번 저장된 등록을 21일에 정리", [V] * 7, reason="DUPLICATE_EXACT",
                  extra_quarantined_rows={d.isoformat(): 1 if d.day in (19, 20) else 0 for d in DAYS})


def replay(initial, events, until):
    """원천이 until 시각에 갖는 상태"""
    state = {}
    for table, rows in initial.items():
        keys = ("record_id",) if table == "EMPLOYMENT" else KEYS[table]
        state[table] = {tuple(r[k] for k in keys): r for r in rows}
    for e in events:
        if e["visible_at"] > until:
            break
        keys = ("record_id",) if e["table"] == "EMPLOYMENT" else KEYS[e["table"]]
        source = e["row"] if e["op"] == "upsert" else e["key"]
        key = tuple(source[k] for k in keys)
        if e["op"] == "upsert":
            state[e["table"]][key] = e["row"]
        else:
            del state[e["table"]][key]
    return {table: list(rows.values()) for table, rows in state.items()}


def daily_counts(final, cases):
    """기준일마다 표별 유효·격리 키의 수. 사례에 없는 행은 모두 매일 유효하다"""
    result = {}
    for d in DAYS:
        day = d.isoformat()
        result[day] = {}
        for table, rows in final.items():
            mine = [c for c in cases if c["table"] == table]
            in_final = sum(c["days"][DAYS[-1].isoformat()] != A for c in mine)
            result[day][table] = {"valid": len(rows) - in_final + sum(c["days"][day] == V for c in mine),
                                  "quarantined": sum(c["days"][day] == Q for c in mine)}
    return result


def collected_at(day):
    return datetime.combine(day + timedelta(days=1), datetime.min.time()) + timedelta(hours=COLLECT_HOUR)
