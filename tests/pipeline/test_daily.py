"""daily: 모든 대학을 차례로 처리하고 게시한다. 클라우드와 로컬의 예약 실행이 부르는 명령이다"""
from datetime import date

import pytest

from pipeline import __main__ as cli
from pipeline import settings

DAY = date(2026, 12, 23)


@pytest.mark.parametrize("results, published, code", [
    ({"GAON": "ACCEPTED", "NURI": "ACCEPTED"}, 0, 0),
    ({"GAON": "FAILED", "NURI": "ACCEPTED"}, 1, 1),
    ({"GAON": None, "NURI": "ACCEPTED"}, 1, 2),             # 재처리하고 있어 시작하지 못함
    ({"GAON": "ACCEPTED", "NURI": "ACCEPTED"}, 2, 2),       # 게시를 시작하지 못함
])
def test_one_university_does_not_stop_the_others(monkeypatch, results, published, code):
    done = []

    class Runner:
        def __init__(self, univ):
            self.univ = univ

        def run_day(self, day):
            done.append((self.univ.code, day))
            if results[self.univ.code] is None:
                raise ValueError("이 대학을 재처리하고 있습니다")
            return {"HAKSA": results[self.univ.code]}

    class Records:
        def last(self, *_):
            return None

    monkeypatch.setattr(cli, "build", lambda env, univ, engine: Runner(univ))
    monkeypatch.setattr(cli, "publish", lambda env, univs, records, day: done.append(("게시", day)) or published)
    assert cli.daily({}, settings.universities(), Records(), DAY) == code
    assert done == [("GAON", DAY), ("NURI", DAY), ("게시", DAY)]
