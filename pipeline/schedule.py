"""매일 정해진 시각(한국 시간)에 작업을 한 번 시작한다"""
import logging
from datetime import datetime, timedelta

from .runner import Clock, describe
from .sources import KST

log = logging.getLogger(__name__)
CHECK = 60      # PC가 잠들면 sleep도 함께 멈춘다. 깨어난 뒤 바로 알 수 있게 1분마다 시계를 본다


def next_start(now, at, last=None):
    """last: 마지막으로 시작한 날. 늦게 깨어나 이미 시작했거나 시계가 뒤로 맞춰져도 같은 날 두 번 시작하지 않는다"""
    today = datetime.combine(now.date(), at, KST)
    return today if now < today and now.date() != last else today + timedelta(days=1)


def every_day(at, job, clock=Clock()):
    """작업이 끝난 다음에 다음 시각을 정한다. 작업이 다음 시각을 넘기면 그날은 시작하지 않는다. 작업이 실패해도 다음 날 다시 시작한다"""
    last = None
    while True:
        start = next_start(clock.now(), at, last)
        log.info("다음 실행: %s", f"{start:%Y-%m-%d %H:%M}")
        while (left := (start - clock.now()).total_seconds()) > 0:
            clock.sleep(min(left, CHECK))
        last = clock.now().date()
        log.info("예약 실행을 시작합니다")
        try:
            log.info("예약 실행이 끝났습니다. 종료 코드 %s", job())
        except Exception as e:
            log.error("예약 실행이 도중에 멈췄습니다: %s", describe(e))
