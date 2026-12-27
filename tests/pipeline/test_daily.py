"""daily: 모든 대학을 차례로 처리하고 게시한다. schedule: 매일 정해진 시각에 daily를 한 번 시작한다 (TF-05)"""
import logging
from contextlib import nullcontext
from datetime import date, time, timedelta

import pytest
from harness import kst

from pipeline import __main__ as cli
from pipeline import ops, settings
from pipeline.runner import Clock
from pipeline.schedule import every_day, next_start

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

        def daily(self):
            return nullcontext(True)

    monkeypatch.setattr(cli, "build", lambda env, univ, engine: Runner(univ))
    monkeypatch.setattr(cli, "publish", lambda env, univs, records, day: done.append(("게시", day)) or published)
    assert cli.daily({}, settings.universities(), Records(), DAY) == code
    assert done == [("GAON", DAY), ("NURI", DAY), ("게시", DAY)]


def test_tf05_does_not_start_while_another_is_running(monkeypatch, pg, capsys):
    """손으로 실행한 것이 돌고 있어도, 죽지 않고 이번만 건너뛴다. 끝나면 다시 시작할 수 있다"""
    done = []
    monkeypatch.setattr(cli, "build", lambda env, univ, engine: pytest.fail("수집을 시작함"))
    monkeypatch.setattr(cli, "publish", lambda *_: done.append("게시") or 0)
    with ops.Ops(pg["ops"]).daily() as lock:
        assert lock and cli.daily({}, settings.universities(), ops.Ops(pg["ops"]), DAY) == 2
    assert "끝나지 않아" in capsys.readouterr().out and done == []
    with ops.Ops(pg["ops"]).daily() as lock:
        assert lock


def run_until(now, end, job, at=time(2)):
    """가짜 시계로 end까지 돌린다. 시작한 시각의 목록을 준다"""
    started, clock = [], Clock()

    def sleep(seconds):
        assert 0 < seconds <= 60
        clock.time += timedelta(seconds=seconds)
        if clock.time > end:
            raise KeyboardInterrupt

    clock.time, clock.now, clock.sleep = now, lambda: clock.time, sleep
    with pytest.raises(KeyboardInterrupt):
        every_day(at, lambda: started.append(clock.time) or job(clock, len(started)), clock)
    return started


@pytest.mark.parametrize("now, first", [
    (kst(2026, 12, 23, 1, 59, 30), 23),
    (kst(2026, 12, 23, 2), 24),             # 켠 때가 바로 그 시각이면 다음 날부터
    (kst(2026, 12, 23, 14), 24),
])
def test_tf05_starts_once_a_day(now, first):
    assert run_until(now, kst(2026, 12, 25, 12), lambda *_: 0) == [kst(2026, 12, d, 2) for d in range(first, 26)]


def test_tf05_skips_the_day_when_the_last_run_is_not_finished():
    def job(clock, count):
        clock.time += timedelta(hours=30 if count == 1 else 1)      # 첫 실행이 다음 날 02:00을 넘긴다
    assert run_until(kst(2026, 12, 23, 1), kst(2026, 12, 25, 12), job) == [kst(2026, 12, 23, 2), kst(2026, 12, 25, 2)]


def test_tf05_failure_does_not_stop_the_next_day(caplog):
    def job(*_):
        raise RuntimeError("학번 2023100001")
    with caplog.at_level(logging.INFO):
        assert len(run_until(kst(2026, 12, 23, 1), kst(2026, 12, 24, 12), job)) == 2
    assert "RuntimeError (test_daily.py:" in caplog.text and "2023100001" not in caplog.text


def test_tf05_does_not_start_twice_on_the_same_day():
    def back(clock, count):
        clock.time -= timedelta(seconds=10)     # 시작하자마자 시계가 02:00 앞으로 맞춰진다
    assert run_until(kst(2026, 12, 23, 1), kst(2026, 12, 24, 12), back) == [kst(2026, 12, 23, 2), kst(2026, 12, 24, 2)]
    assert next_start(kst(2026, 12, 25, 1, 5), time(2), date(2026, 12, 25)) == kst(2026, 12, 26, 2)      # 잠들었다가 01:00에 깨어나 늦게 시작한 날
