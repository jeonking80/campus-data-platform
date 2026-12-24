"""게시 도중 강제로 끝나거나 접속이 끊겼을 때 (PUB-20~26). 게시하던 대학은 가온, 직전 데이터를 옮기던 대학은 누리이다"""
import multiprocessing
import signal

import pytest

from pipeline.publish import PublishFailed
from school import DAYS, Crashing, crash

ONE, TWO = DAYS[:2]
STAGES = {"locked": "PUB-20", "reset": "PUB-21", "insert": "PUB-22", "carry": "PUB-23", "analyzed": "PUB-24", "uncommitted": "PUB-25", "committed": "PUB-26"}


@pytest.mark.parametrize("how", ("kill", "cut"))
@pytest.mark.parametrize("stage", STAGES)
def test_stopped_in_the_middle(world, databases, stage, how):
    world.save(ONE)
    world.publish(ONE)
    world.grow()
    world.save(TWO, NURI="LMS")
    before = world.snapshot()
    if how == "kill":
        p = multiprocessing.get_context("spawn").Process(target=crash, args=(*databases, world.root, TWO, stage))
        p.start()
        p.join(60)
        assert p.exitcode == -signal.SIGKILL, stage
    else:
        with pytest.raises(PublishFailed):
            world.publish(TWO, kind=Crashing, stage=stage, how="cut", admin=world.admin)
    after = world.snapshot()
    if stage == "committed":
        assert world.screen("GAON") == (TWO, "SUCCEEDED", []) and world.screen("NURI") == (ONE, "FAILED", ["LMS"]) and after["active"] != before["active"]
    else:
        assert after == before                      # 슬롯, 지표, 상태, 이력이 모두 이전 값이다
        inactive = "a" if before["active"] == "b" else "b"
        rows = {code: set(world.counts(code, inactive).values()) for code in world.schools}
        if stage in ("reset", "insert"):
            assert rows == {"GAON": {0}, "NURI": {0}}           # PUB-22: 넣던 대학의 행도 남지 않는다
        if stage == "carry":
            assert rows["NURI"] == {0} and 0 not in rows["GAON"]
    # 그대로 다시 실행하면 성공한다
    assert world.publish(TWO) == {"GAON": [], "NURI": ["LMS"]}
    assert world.screen("GAON") == (TWO, "SUCCEEDED", []) and world.screen("NURI") == (ONE, "FAILED", ["LMS"])
    assert [r["n"] for r in world.sql("select count(*) n from svc.release group by university_id order by university_id")] == [2, 1]
    assert world.counts("GAON")["student"] == 61 and world.counts("NURI")["student"] == 60
    if stage == "committed":
        # 다시 게시해도 내용은 같고 게시 번호와 시각만 다르다
        assert {k for k, v in world.snapshot().items() if v != after[k]} == {"active", "release", "metric_value", "published_university"}
