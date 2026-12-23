"""오류가 없는 기본 세트(CLEAN)를 만든다. 값은 원천에 저장된 모양 그대로다(대학별 코드, 여러 가지 시·도 표기)."""
import random
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta

from .reference import (AS_OF, FIRST_ACTIVITY_YEAR, GRADUATION_YEARS, INTERN_STATES, LAST_UPDATE, LMS_STATES, OUTCOMES, SEED, SIDO,
                        STATUSES, THIS_YEAR, academic_year)

SURNAMES = "김이박최정강조윤장임한오서신권황안송류홍"
SYLLABLES = "가나다라마바사아자차카타파하누리온별솔빛"
LETTERS = ((95, "A+"), (90, "A0"), (85, "B+"), (80, "B0"), (75, "C+"), (70, "C0"), (65, "D+"), (60, "D0"), (0, "F"))
KPI_METRICS = ("COMPANY_COUNT", "INTERN_STUDENTS", "INTERN_COMPLETION_RATE", "INTERN_STUDENT_RATE", "PROGRAM_COMPLETION_RATE",
               "LOCAL_EMP_COUNT", "LOCAL_SETTLE_RATE", "WEIGHTED_EMP_RATE")


def letter(score):
    return next(name for limit, name in LETTERS if score >= limit)


def kst(moment):
    return moment.isoformat(timespec="seconds") + "+09:00"


class Builder:
    def __init__(self, univ, seed=SEED):
        self.u, self.seed, self.t, self.cases = univ, seed, {}, defaultdict(list)

    def rng(self, topic):
        """표마다 난수를 따로 쓴다. 한 표를 고쳐도 다른 표의 값이 바뀌지 않는다"""
        return random.Random(f"{self.seed}|{self.u.code}|{topic}")

    def code(self, table, standard):
        return table[standard][self.u.index]

    def moment(self, rng, day):
        """그날의 업무 시간 중 한 시각. 변경 이력이 시작되기 전으로 제한한다"""
        return min(datetime.combine(day, time(9)) + timedelta(seconds=rng.randrange(9 * 3600)), LAST_UPDATE)

    def build(self):
        for step in (self.departments, self.students, self.professors, self.grades, self.lms, self.programs, self.companies,
                     self.internships, self.employment, self.targets):
            step()
        return self.t, dict(self.cases)

    # ── 학사 ──────────────────────────────────────────────
    def departments(self):
        self.t["DEPT"] = [{"DEPT_CD": d.code, "DEPT_NM": d.name, "COLLEGE_NM": d.college, "ENTR_QUOTA": d.quota} for d in self.u.depts]

    def students(self):
        rng, people = self.rng("STUDENT"), []

        def add(dept, status, admitted, last_year, grade_year, graduated=None):
            people.append({"dept": dept, "status": status, "admitted": admitted, "last": last_year, "grade": grade_year, "graduated": graduated})

        for d in self.u.depts:
            for i in range(d.enrolled):
                g = i % 4 + 1
                add(d, "ENROLLED", THIS_YEAR - g + 1 - (g > 1 and rng.random() < 0.15), THIS_YEAR, g)
            for year in GRADUATION_YEARS:
                for i in range(d.graduates):
                    day = date(year - 1, 8, 22) if i % 4 == 3 else date(year, 2, 20)
                    last = academic_year(day)
                    add(d, "GRADUATED", last - 3 - rng.choice((0, 0, 0, 1, 1, 2)), last, 4, day)
        large = [d for d in self.u.depts if d.quota >= 50]
        for i in range(self.u.summer_graduates):
            add(large[i % len(large)], "GRADUATED", THIS_YEAR - 4, THIS_YEAR, 4, date(THIS_YEAR, 8, 21))
        for status, n in self.u.others.items():
            for i in range(n):
                g = 4 if status == "COMPLETED" else i % 3 + 2
                add(large[i % len(large)], status, THIS_YEAR - g - rng.choice((0, 1)), THIS_YEAR - 1, g)

        rng.shuffle(people)
        sequence, dept_no = Counter(), {d.code: i for i, d in enumerate(self.u.depts, 1)}
        self.people, rows = people, []
        for i, p in enumerate(people):
            origin = p["dept"]
            if p["admitted"] < THIS_YEAR and rng.random() < 0.01:      # 전과: 학번에는 입학한 학과가 남는다
                origin = rng.choice([d for d in large if d != p["dept"]])
            if self.u.code == "GAON":
                sequence[p["admitted"], origin.code] += 1
                p["no"] = f"{p['admitted']}{dept_no[origin.code]:02d}{sequence[p['admitted'], origin.code]:04d}"
            else:
                sequence[p["admitted"]] += 1
                p["no"] = f"N{p['admitted'] % 100:02d}-{sequence[p['admitted']]:05d}"
            if origin != p["dept"]:
                self.cases["전과"].append(p["no"])
            p["foreign"] = p["dept"].quota >= 50 and rng.random() < 0.02
            # 이름 뒤의 숫자로 가상 인물임을 드러낸다
            name = f"Student{i:04d}" if p["foreign"] else rng.choice(SURNAMES) + "".join(rng.choices(SYLLABLES, k=2)) + f"{i:04d}"
            changed = p["graduated"] or date(p["last"], rng.randint(3, 11), rng.randint(1, 28))
            rows.append({
                "STDNT_NO": p["no"], "STDNT_NM": name, "DEPT_CD": p["dept"].code, "STATUS_CD": self.code(STATUSES, p["status"]),
                "GRADE_YR": p["grade"], "ENTR_YR": p["admitted"], "GRAD_DT": p["graduated"], "FRGN_YN": "Y" if p["foreign"] else "N",
                "TEL_NO": f"000-{rng.randrange(10000):04d}-{rng.randrange(10000):04d}",
                "EMAIL": f"{p['no'].lower()}@example.invalid", "UPD_DT": self.moment(rng, changed)})
            for status, label in (("ON_LEAVE", "휴학"), ("COMPLETED", "수료")):
                if p["status"] == status:
                    self.cases[label].append(p["no"])
        self.t["STUDENT"] = sorted(rows, key=lambda r: r["STDNT_NO"])
        # 하루 늦게 등록되는 학생(변경 이력 세트)으로 쓴다. 성적 1건과 지도교수 배정 1건만 갖는다
        self.newcomer = next(p for p in people if p["status"] == "ENROLLED" and p["admitted"] == THIS_YEAR and not p["foreign"])
        self.cases["나중에 등록되는 학생"].append(self.newcomer["no"])

    def professors(self):
        rng, professors, advisors, by_dept = self.rng("PROFESSOR"), [], [], {}
        for d in self.u.depts:
            by_dept[d.code] = []
            for i in range(max(3, d.enrolled // 25)):
                no = f"P{self.u.index + 1}{len(professors) + 1:04d}"
                active = i > 0                                      # 학과마다 1명은 퇴직
                professors.append({"PROF_NO": no, "DEPT_CD": d.code, "EMP_YN": "Y" if active else "N"})
                by_dept[d.code].append((no, active))
        for p in self.people:
            staff = by_dept[p["dept"].code]
            current = rng.choice([no for no, active in staff if active])
            start = date(p["admitted"], 3, 2)
            if p is not self.newcomer and p["admitted"] < THIS_YEAR and rng.random() < 0.06:
                before, changed = rng.choice([no for no, _ in staff if no != current]), date(p["admitted"] + 1, 3, 2)
                advisors.append({"STDNT_NO": p["no"], "PROF_NO": before, "START_DT": start, "END_DT": changed - timedelta(days=1)})
                start = changed
                self.cases["지도교수 변경"].append(p["no"])
            # 졸업한 뒤에도 배정을 유지한다. 교수가 담당 학생의 취업 결과를 볼 수 있어야 한다
            advisors.append({"STDNT_NO": p["no"], "PROF_NO": current, "START_DT": start, "END_DT": None})
        self.t["PROFESSOR"] = professors
        self.t["ADVISOR"] = sorted(advisors, key=lambda r: (r["STDNT_NO"], r["START_DT"]))

    def grades(self):
        rng, courses, rows = self.rng("GRADE"), [], []
        common = [f"G{i:03d}" for i in range(1, 21)]
        courses += [{"COURSE_CD": c, "COURSE_NM": f"교양 {c[1:]}", "CREDIT": rng.choice((2, 3))} for c in common]
        major = {}
        for d in self.u.depts:
            major[d.code] = [f"M{d.code}{i:02d}" for i in range(1, 16)]
            courses += [{"COURSE_CD": c, "COURSE_NM": f"{d.name} 전공 {c[-2:]}", "CREDIT": 3} for c in major[d.code]]
        for p in self.people:
            # 2026년 2학기 성적은 아직 입력 전이다
            terms = [(y, t) for y in range(p["admitted"], p["last"] + 1) for t in (1, 2)
                     if (y, t) < (THIS_YEAR, 2) and not (p["graduated"] and p["graduated"].month == 8 and (y, t) == (p["last"], 2))]
            n = 1 if p is self.newcomer else min(6 * len(terms), rng.randint(11, 13))
            for course in rng.sample(common + major[p["dept"].code], n):
                year, term = rng.choice(terms)
                score = round(min(100.0, max(0.0, rng.gauss(82, 10))), 1)
                day = date(year, 7, 1) + timedelta(days=rng.randrange(14)) if term == 1 else date(year, 12, 21) + timedelta(days=rng.randrange(20))
                rows.append({"STDNT_NO": p["no"], "COURSE_CD": course, "YR": year, "TERM": str(term), "SCORE": score, "GRD": letter(score),
                             "UPD_DT": self.moment(rng, day)})
        rows.sort(key=lambda r: (r["UPD_DT"], r["STDNT_NO"], r["COURSE_CD"]))
        self.t["COURSE"] = courses
        self.t["GRADE"] = [{"GRADE_ID": i, **r} for i, r in enumerate(rows, 1)]

    # ── LMS ──────────────────────────────────────────────
    def study_years(self, p):
        return [y for y in range(max(p["admitted"], FIRST_ACTIVITY_YEAR), p["last"] + 1)]

    def left_in_summer(self, p, year):
        return p["graduated"] and p["graduated"].month == 8 and year == p["last"]

    def lms(self):
        rng, rows = self.rng("LMS"), []
        self.t["LMS_COURSE"] = [{"course_id": i, "course_name": f"온라인 과정 {i:02d}"} for i in range(1, 31)]
        for p in self.people:
            if p is self.newcomer:
                continue
            for course in rng.sample(range(1, 31), rng.choice((3, 5, 6, 7, 7))):
                year = rng.choice(self.study_years(p))
                autumn = not self.left_in_summer(p, year) and rng.random() < 0.5
                day = date(year, 9 if autumn else 3, 2) + timedelta(days=rng.randrange(75))
                running = year == THIS_YEAR and rng.random() < (0.55 if autumn else 0.05)
                state = "IN_PROGRESS" if running else "DROPPED" if rng.random() < 0.17 else "COMPLETED"
                done = self.moment(rng, day + timedelta(days=rng.randint(14, 90))) if state == "COMPLETED" else None
                progress = 100 if done else rng.choice((100, *range(5, 100, 5))) if running else rng.randrange(0, 81, 5)
                rows.append({"student_no": p["no"], "course_id": course, "enrolled_on": day, "status": self.code(LMS_STATES, state),
                             "progress_pct": progress, "completed_at": done, "updated_at": done or self.moment(rng, day + timedelta(days=rng.randint(1, 30)))})
        # 진도율은 100%지만 아직 이수가 아닌 수강과, 기준일 뒤에 시작하는 사전 신청
        enrolled = {p["no"] for p in self.people if p["status"] == "ENROLLED"}
        early = rng.choice([r for r in rows if r["student_no"] in enrolled])
        early.update(enrolled_on=date(2026, 12, 28), status=self.code(LMS_STATES, "IN_PROGRESS"), progress_pct=0, completed_at=None,
                     updated_at=datetime(2026, 12, 15, 10, 0))
        rows.sort(key=lambda r: (r["enrolled_on"], r["student_no"], r["course_id"]))
        self.t["LMS_ENROLLMENT"] = [{"enrollment_id": i, **r} for i, r in enumerate(rows, 1)]
        for r in self.t["LMS_ENROLLMENT"]:
            if r["enrolled_on"] > AS_OF:
                self.cases["기준일 뒤에 시작하는 수강"].append(r["enrollment_id"])
            elif r["progress_pct"] == 100 and r["completed_at"] is None:
                self.cases["진도율 100%인 미이수"].append(r["enrollment_id"])

    def programs(self):
        rng, rows = self.rng("PROGRAM"), []
        kinds = ("진로 캠프", "독서 토론", "창업 동아리", "외국어 튜터링", "봉사 활동", "자격증 특강", "취업 특강", "학습 멘토링", "공모전 준비", "인성 프로그램")
        self.t["PROGRAM"] = [{"program_id": i * 10 + j + 1, "program_name": f"{year} {kind}", "year": year}
                             for i, year in enumerate(range(FIRST_ACTIVITY_YEAR, THIS_YEAR + 1)) for j, kind in enumerate(kinds)]
        for p in self.people:
            if p is self.newcomer:
                continue
            august = p["graduated"] and p["graduated"].year == THIS_YEAR and p["graduated"].month == 8
            years = self.study_years(p)
            choices = [g for g in self.t["PROGRAM"] if g["year"] in years]
            picked = rng.sample(choices, min(len(choices), max(int(bool(august)), rng.choice((0, 0, 0, 1, 1, 2, 2, 3)))))
            if august and not any(g["year"] == THIS_YEAR for g in picked):
                picked[0] = next(g for g in choices if g["year"] == THIS_YEAR)
            for g in picked:
                running = g["year"] == THIS_YEAR and not august and rng.random() < 0.3
                state = "IN_PROGRESS" if running else "DROPPED" if not august and rng.random() < 0.15 else "COMPLETED"
                month = rng.randint(4, 7) if self.left_in_summer(p, g["year"]) else rng.randint(4, 11)
                rows.append({"student_no": p["no"], "program_id": g["program_id"], "status": self.code(LMS_STATES, state),
                             "updated_at": self.moment(rng, date(g["year"], month, rng.randint(1, 28)))})
                if august and g["year"] == THIS_YEAR:
                    self.cases["1학기에 이수하고 8월에 졸업"].append(p["no"])
        rows.sort(key=lambda r: (r["updated_at"], r["student_no"], r["program_id"]))
        self.t["PROGRAM_PARTICIPATION"] = [{"participation_id": i, **r} for i, r in enumerate(rows, 1)]

    # ── 산학협력 ──────────────────────────────────────────
    def sido_text(self, rng, code):
        names = SIDO[code]
        return rng.choice((names[0], *names))

    def random_sido(self, rng, local=0.55):
        others = [c for c in SIDO if c != self.u.sido]
        return self.u.sido if rng.random() < local else rng.choices(others, [8 if c in ("KR-11", "KR-41") else 1 for c in others])[0]

    def companies(self):
        rng, companies, activities = self.rng("COMPANY"), [], []
        for i in range(1, self.u.companies + 1):
            start = date(rng.choice((2021, 2022, 2022, 2023, 2023, 2024, 2025)), rng.randint(1, 12), 1)
            end = None if rng.random() < 0.3 else date(start.year + 3, start.month, 1) - timedelta(days=1)
            companies.append({"기업번호": f"C-{i:04d}", "기업명": f"가상산업{i:04d}", "시도": self.sido_text(rng, self.random_sido(rng, 0.7)),
                              "협약시작일": start, "협약종료일": end})
            for year in range(FIRST_ACTIVITY_YEAR, THIS_YEAR + 1):
                for kind in rng.sample(("공동연구", "기술자문", "채용연계", "교육과정자문"), rng.choice((0, 1, 1, 2))):
                    day = date(year, 3, 2) + timedelta(days=rng.randrange(285))
                    if day >= start:
                        activities.append({"기업번호": f"C-{i:04d}", "활동일": day, "활동유형": kind, "내용": f"{year}년 {kind}"})
        activities[-1] = {**activities[-1], "활동일": date(2026, 12, 29), "내용": "예정된 활동"}
        self.cases["기준일 뒤의 활동"].append(activities[-1]["기업번호"])
        self.t["COMPANY"] = companies
        self.t["COMPANY_ACTIVITY"] = sorted(activities, key=lambda r: (r["활동일"], r["기업번호"], r["활동유형"]))

    def internships(self):
        rng, rows = self.rng("INTERNSHIP"), []
        agreements = {c["기업번호"]: (c["협약시작일"], c["협약종료일"] or date.max) for c in self.t["COMPANY"]}
        for year in range(FIRST_ACTIVITY_YEAR, THIS_YEAR + 1):
            pool = [p for p in self.people if p["admitted"] + 2 <= year <= p["last"]]
            chosen = rng.sample(pool, round(self.u.interns * 0.92))
            for p in chosen + chosen[:self.u.interns - len(chosen)]:       # 일부는 한 해에 두 번
                limit = p["graduated"] or date(year + 1, 2, 28)
                while True:
                    start = rng.choice((date(year, 3, 2), date(year, 6, 22), date(year, 9, 1), date(year + 1, 1, 4)))
                    end = start + timedelta(days=rng.choice((21, 28, 35, 56, 56, 60, 84, 105)) - 1)
                    if end <= limit and start <= AS_OF:
                        break
                valid = [c for c, (a, b) in agreements.items() if a <= start <= b]
                state = "DROPPED" if rng.random() < 0.09 else "IN_PROGRESS" if end > LAST_UPDATE.date() else "COMPLETED"
                rows.append({"학번": p["no"], "기업번호": rng.choice(valid if rng.random() < 0.97 else sorted(agreements)), "연도": year,
                             "시작일": start, "종료일": end, "상태": self.code(INTERN_STATES, state), "표준현장실습": "N" if rng.random() < 0.15 else "Y"})
        for r in [r for r in rows if r["연도"] == THIS_YEAR and r["시작일"] == date(THIS_YEAR, 9, 1)][:2]:
            r.update(시작일=date(2026, 12, 28), 종료일=date(2027, 1, 31), 상태=self.code(INTERN_STATES, "IN_PROGRESS"))
        rows.sort(key=lambda r: (r["시작일"], r["학번"], r["종료일"], r["기업번호"]))
        self.t["INTERNSHIP"] = [{"실습번호": f"I-{i:05d}", **r} for i, r in enumerate(rows, 1)]
        self.cases["기준일 뒤에 시작하는 실습"] = [r["실습번호"] for r in self.t["INTERNSHIP"] if r["시작일"] > AS_OF]

    def targets(self):
        """수치는 시연용이며 4단계에서 실적에 맞춰 조정한다"""
        rng, rows = self.rng("KPI_TARGET"), []
        for metric in KPI_METRICS:
            rate = metric.endswith("RATE")
            base = rng.randint(40, 60) if rate else rng.randint(20, 60) if metric == "COMPANY_COUNT" else rng.randint(150, 260)
            for i, year in enumerate(GRADUATION_YEARS):
                rows.append({"연도": year, "지표코드": metric, "산식버전": 1, "목표값": base + (i + 1) * (3 if rate else 8), "기준연도": 2023, "기준값": base})
        rows[0]["기준값"], rows[-1]["산식버전"] = 0, 2             # 기준값이 0인 지표, 산식 버전이 다른 목표
        self.cases["기준값이 0인 목표"].append(rows[0]["지표코드"])
        self.cases["산식 버전이 다른 목표"].append(rows[-1]["지표코드"])
        self.t["KPI_TARGET"] = rows

    # ── 취업 등록 ─────────────────────────────────────────
    def employment(self):
        rng, rows = self.rng("EMPLOYMENT"), []
        started = {r["학번"] for r in self.t["INTERNSHIP"]}
        year_effect = {2024: 0.62, 2025: 0.65, 2026: 0.60}
        for year in GRADUATION_YEARS:
            people = [p for p in self.people if p["graduated"] and p["graduated"].year + (p["graduated"].month >= 3) == year]
            foreign = [p for p in people if p["foreign"]]
            local = [p for p in people if not p["foreign"]]
            missing = foreign[:1] + rng.sample(local, len(people) - self.u.registered - len(foreign[:1]))
            absent = {p["no"] for p in missing}
            if foreign:
                self.cases["취업 등록이 없는 외국인 졸업자"].append(foreign[0]["no"])
            for p in people:
                if p["no"] in absent:
                    continue
                job = year_effect[year] + p["dept"].job_bonus + 0.06 * (p["no"] in started)
                if p["foreign"]:
                    outcome = rng.choice(("EXC_FOREIGN", "EXC_FOREIGN", "NOT_EMPLOYED", "EMP_HEALTH_INS"))
                elif rng.random() < job:
                    outcome = rng.choices([c for c in OUTCOMES if c.startswith("EMP_")], (80, 3, 2, 3, 5, 7))[0]
                else:
                    outcome = rng.choices(("EXC_FURTHER_STUDY", "EXC_MILITARY", "EXC_UNABLE", "EXC_APPROVED", "NOT_EMPLOYED", "UNKNOWN"),
                                          (22, 8, 2, 1, 57, 10))[0]
                company = sido = employed_on = None
                if outcome.startswith("EMP_"):
                    last = min(date(year, 12, 31), LAST_UPDATE.date())
                    employed_on = p["graduated"] + timedelta(days=rng.randrange((last - p["graduated"]).days + 1))
                    if outcome in ("EMP_HEALTH_INS", "EMP_OVERSEAS"):
                        partner = rng.random() < 0.12
                        company = rng.choice(self.t["COMPANY"])["기업명"] if partner else f"가상기업{rng.randrange(1, 900):04d}"
                    if outcome != "EMP_OVERSEAS" and rng.random() > (0.5 if outcome == "EMP_FREELANCER" else 0.03):
                        sido = self.sido_text(rng, self.random_sido(rng))
                day = min(date(year, 6, 1) + timedelta(days=rng.randrange(200)), LAST_UPDATE.date())
                updated = max(self.moment(rng, day), self.moment(rng, employed_on or day))
                rows.append({"student_no": p["no"], "survey_year": year, "outcome_code": outcome, "company_name": company, "work_sido": sido,
                             "employed_on": employed_on, "updated_at": updated})
        self.special_employment(rng, rows)
        rows.sort(key=lambda r: (r["updated_at"], r["student_no"]))
        self.t["EMPLOYMENT"] = [{"record_id": i, **r, "outcome_code": self.code(OUTCOMES, r["outcome_code"]), "updated_at": kst(r["updated_at"])}
                                for i, r in enumerate(rows, 1)]

    def special_employment(self, rng, rows):
        """판정 규칙의 경계에 있는 등록을 반드시 넣는다"""
        foreign = {p["no"] for p in self.people if p["foreign"]}
        jobs = [r for r in rows if r["outcome_code"] == "EMP_HEALTH_INS" and r["student_no"] not in foreign]
        last_year = [r for r in jobs if r["survey_year"] == 2025]
        this_year = [r for r in jobs if r["survey_year"] == 2026]
        for label, r, values in (
                ("취업일이 조사기준일 다음 날", last_year[0], {"employed_on": date(2026, 1, 1)}),
                ("취업일이 조사기준일과 같음", last_year[1], {"employed_on": date(2025, 12, 31)}),
                ("취업일이 데이터 기준일 뒤", this_year[0], {"employed_on": date(2026, 12, 28)}),
                ("근무지가 대학 소재지로 적힌 해외취업", this_year[1], {"outcome_code": "EMP_OVERSEAS", "work_sido": SIDO[self.u.sido][0]}),
                ("근무지가 없는 취업", this_year[2], {"work_sido": None}),
                ("취업일이 없는 취업", this_year[3], {"employed_on": None})):
            r.update(values)
            if r["employed_on"]:
                r["updated_at"] = max(r["updated_at"], self.moment(rng, r["employed_on"]))
            self.cases[label].append(r["student_no"])
