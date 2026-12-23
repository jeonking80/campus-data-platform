"""CLEAN 세트의 졸업자 판정 인원. 산식은 지표 정의서의 참조 계산을 그대로 쓴다."""
import importlib.util
from collections import Counter
from datetime import date
from pathlib import Path

from .reference import AS_OF, OUTCOMES, SIDO, graduation_year

_path = Path(__file__).resolve().parent.parent / "docs" / "design" / "metric_check.py"
_spec = importlib.util.spec_from_file_location("metric_check", _path)
metric_check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(metric_check)

COUNTS = ("graduates", "excluded", "employed", "not_employed", "unknown_unregistered", "unknown_quarantined",
          "local", "outside", "sido_unknown", "graduate_quarantined")


def employment_truth(univ, tables):
    """{졸업연도: {항목: 인원}}. '*'는 대학 전체이고 나머지는 학과 코드다"""
    standard = {codes[univ.index]: name for name, codes in OUTCOMES.items()}
    sido = {text: code for code, names in SIDO.items() for text in names}
    records = {(r["student_no"], r["survey_year"]): r for r in tables["EMPLOYMENT"]}
    result = {}
    for s in tables["STUDENT"]:
        if s["GRAD_DT"] is None:
            continue
        year = graduation_year(s["GRAD_DT"])
        r = records.get((s["STDNT_NO"], year))
        state = metric_check.outcome(s["FRGN_YN"] == "Y", r and standard[r["outcome_code"]], r and r["employed_on"], min(date(year, 12, 31), AS_OF))
        names = ["graduates"]
        if state in metric_check.EXCLUDED:
            names.append("excluded")
        elif state in metric_check.EMPLOYED:
            place = sido.get(r["work_sido"])
            names += ["employed", "outside" if state == "EMP_OVERSEAS" else "sido_unknown" if place is None else "local" if place == univ.sido else "outside"]
        else:
            names.append(state.lower())
        for dept in ("*", s["DEPT_CD"]):
            result.setdefault(str(year), {}).setdefault(dept, Counter({c: 0 for c in COUNTS})).update(names)
    return {y: {d: dict(c) for d, c in sorted(v.items())} for y, v in sorted(result.items())}


def apply_deltas(truth, injections):
    """주입한 오류마다 미리 정한 변화를 더한다"""
    result = {y: {d: dict(c) for d, c in v.items()} for y, v in truth.items()}
    for injection in injections:
        for dept in ("*", injection.get("dept")):
            for name, change in injection["delta"].items():
                result[str(injection["year"])][dept][name] += change
    return result
