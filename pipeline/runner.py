"""원천을 순서대로 수집하고 실행 기록을 남긴다. 검증과 정제는 process로 받아 실행한다(process.py)."""
import logging
import time
import traceback
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from .gate import Mismatch, RefineFailed
from .raw import ROW_NO, RawRun
from .sources import (INCREMENTAL, KST, SOURCES, SourceRejected, SourceUnavailable, Window, error_number, midnight_after, parse_employment, parse_industry,
                      read_database, receive)

log = logging.getLogger(__name__)
RETRY_WAITS = (60, 300, 900)        # 접속 오류는 1분, 5분, 15분 뒤에 다시 시도한다
DEPENDS = {"HAKSA": (), "HAKSA_GRADE": ("HAKSA",), "LMS": ("HAKSA",), "LMS_ENROLL": ("HAKSA", "LMS"), "EMPLOYMENT": ("HAKSA",), "INDUSTRY": ("HAKSA",)}
# 실행하지 않은 이유. 실행했다면 실행 기록의 상태(ACCEPTED, BLOCKED, FAILED)를 쓴다
LOCKED, NOT_STARTED, NO_NEW_FILE = "LOCKED", "NOT_STARTED", "NO_NEW_FILE"


@dataclass
class Clock:
    """시험에서는 기다리지 않는 시계로 바꾼다"""
    now: callable = lambda: datetime.now(KST)
    sleep: callable = time.sleep


@dataclass
class Collected:
    """검증 단계에 넘기는 값"""
    run_id: str
    prefix: str
    files: dict
    window: Window
    key_check: bool     # 참이면 files에 {표}_KEYS.parquet이 있다


class Runner:
    def __init__(self, univ, ops, raw_client, haksa, lms, inbox, process, known=None, clock=None):
        """haksa, lms: 읽기 전용 DB 연결 정보. inbox: 취업 파일과 엑셀이 들어오는 폴더.
        process(원천, Collected): 'ACCEPTED'나 'BLOCKED'를 돌려준다. 예외가 나면 실패로 기록한다.
        known(원천, 기준일): 그 기준일의 상태에 있는 {표: {키: 수정 시각}}. 전체 키 대조에서만 부른다"""
        self.univ, self.ops, self.raw, self.haksa, self.lms, self.inbox = univ, ops, raw_client, haksa, lms, inbox
        self.process, self.known, self.clock = process, known, clock or Clock()

    # ── 대학 하나의 하루 ───────────────────────────────────
    def run_day(self, as_of, recollect=(), key_check=False):
        """{원천: 결과}. 이미 승인된 원천은 건너뛰므로, 실패를 고친 뒤 다시 부르면 남은 원천만 실행한다.
        recollect에 적은 원천은 승인됐어도 다시 수집한다. 앞 원천이 새로 실행됐으면 뒤 원천도 다시 실행한다.
        key_check이면 요일과 관계없이 전체 키 대조를 한다"""
        if isinstance(recollect, str) or not set(recollect) <= set(DEPENDS):
            raise ValueError(f"recollect에는 원천 이름의 목록을 넣어야 합니다: {', '.join(DEPENDS)}")
        self._check_date(as_of)
        results = {}
        for source, parents in DEPENDS.items():
            if any(results[p] != "ACCEPTED" for p in parents):
                results[source] = NOT_STARTED
                continue
            last = self.ops.last(self.univ.id, source, as_of)
            # 앞 원천보다 먼저 실행된 결과는 옛 학생 명단으로 검사한 것이다. 앞 원천이 실패했다가 나중에 복구돼도 여기서 찾는다
            stale = last and any(self.ops.last(self.univ.id, p, as_of)["seq"] > last["seq"] for p in parents)
            if last and last["status"] in ("ACCEPTED", "BLOCKED") and not stale and source not in recollect:
                results[source] = last["status"]        # 중단된 실행은 운영자가 승인하거나 다시 수집하라고 해야 한다
            else:
                results[source] = self.run_source(source, as_of, key_check)
        return results

    def _check_date(self, as_of):
        if self.clock.now() < midnight_after(as_of):
            raise ValueError("기준일이 아직 끝나지 않아 수집할 수 없습니다")

    # ── 원천 하나 ─────────────────────────────────────────
    def run_source(self, source, as_of, key_check=False):
        self._check_date(as_of)
        with self.ops.lock(self.univ.id, source) as locked:
            if not locked:
                return LOCKED
            latest = self.ops.accepted(self.univ.id, source)
            if latest and latest["as_of"] > as_of:
                raise ValueError("과거 기준일은 다시 수집할 수 없습니다. 저장된 원본으로 재처리하세요")
            previous = self.ops.accepted(self.univ.id, source, before=as_of)
            if source == "INDUSTRY" and not self._new_industry_file(previous):
                return NO_NEW_FILE
            window = Window.of(as_of, previous and previous["as_of"]) if source in INCREMENTAL else None
            key_check = bool(previous) and source in INCREMENTAL and (key_check or self._key_check_due(source, as_of))
            run_id = self.ops.start(self.univ.id, source, as_of, self.clock.now(), window and window.start, key_check)
            try:
                known = self.known(source, previous["as_of"]) if key_check else None
                collected = self._collect(source, as_of, run_id, window, known, key_check)
                self.ops.update(run_id, collected_at=self.clock.now())
                status = self.process(source, collected)
                if status not in ("ACCEPTED", "BLOCKED"):
                    raise RuntimeError("검증 결과가 올바르지 않습니다")
                self.ops.update(run_id, status=status, finished_at=self.clock.now())
                return status
            except SourceUnavailable as e:
                return self._fail(run_id, "SOURCE_UNAVAILABLE", str(e))
            except SourceRejected as e:
                return self._fail(run_id, "FILE_REJECTED", str(e))
            except Mismatch as e:
                return self._fail(run_id, "MISMATCH", str(e))
            except RefineFailed as e:
                return self._fail(run_id, "ERROR", str(e))
            except Exception as e:
                # 예외의 문구에는 학번 같은 원래 값이 들어 있을 수 있어 종류, 오류 번호, 위치만 남긴다
                where = traceback.extract_tb(e.__traceback__)[-1]
                name = " ".join(filter(None, (type(e).__name__, error_number(e))))
                return self._fail(run_id, "ERROR", f"{name} ({Path(where.filename).name}:{where.lineno})")

    def _fail(self, run_id, failure, detail):
        log.error("수집 실패 %s %s: %s", run_id, failure, detail)
        if self.ops.get(run_id)["status"] == "FAILED":
            return "FAILED"         # 잠금 접속이 끊긴 사이에 다른 실행이 시작되어 이미 INTERRUPTED로 끝난 실행이다
        self.ops.update(run_id, status="FAILED", failure=failure, failure_detail=detail, finished_at=self.clock.now())
        return "FAILED"

    def _key_check_due(self, source, as_of):
        """마지막으로 모든 키를 확인한 기준일 뒤로 일요일이 지났는지. 일요일 실행이 실패하면 다음 날에도 참이다"""
        last = self.ops.accepted(self.univ.id, source, before=as_of, all_keys=True)
        sunday = as_of - timedelta(days=(as_of.weekday() + 1) % 7)
        return last is None or last["as_of"] < sunday

    def _retry(self, run_id, read):
        for i, wait in enumerate((*RETRY_WAITS, None)):
            try:
                return read()
            except SourceUnavailable:
                if wait is None:
                    raise
                self.clock.sleep(wait)
                self.ops.update(run_id, retries=i + 1)

    def _collect(self, source, as_of, run_id, window, known, key_check):
        run = RawRun(self.raw, source, self.univ.code, as_of, run_id)
        tables = SOURCES[source]
        if source == "EMPLOYMENT":
            folder = self.inbox / self.univ.code / "employment"
            body, manifest = self._retry(run_id, lambda: (receive(folder / "employment.csv"), receive(folder / "manifest.json")))
            self._keep_original(run_id, run, body, manifest=manifest)
            extract = parse_employment(body.body, manifest.body, self.univ.employment_encoding, as_of)
        elif source == "INDUSTRY":
            file = self._retry(run_id, lambda: receive(self._industry_path()))
            self._keep_original(run_id, run, file)
            extract = parse_industry(file.body)
        else:
            db = self.haksa if source.startswith("HAKSA") else self.lms
            extract = self._retry(run_id, lambda: read_database(db, tables, window, known))
        for t in tables:
            run.put_table(t.name, (ROW_NO, *t.columns), extract.rows[t.name])
            if t.name in extract.keys:
                run.put_table(f"{t.name}_KEYS", (*t.keys, t.modified), extract.keys[t.name])
        files = run.finish(source=source, university=self.univ.code, as_of=as_of, run_id=run_id, collected_at=self.clock.now(),
                           range_from=window and window.start, range_to=window and window.end, key_check=key_check)
        return Collected(run_id, run.prefix, files, window, key_check)

    def _keep_original(self, run_id, run, file, manifest=None):
        """받은 파일을 검사하기 전에 그대로 남긴다. 거부한 파일도 원인을 찾을 수 있어야 한다"""
        run.put(f"original/{file.name}", file.body)
        if manifest:
            run.put(f"original/{manifest.name}", manifest.body)
        self.ops.update(run_id, file_sha256=file.sha256, file_received_at=file.received_at)

    def _industry_path(self):
        return self.inbox / self.univ.code / "industry" / "industry.xlsx"

    def _new_industry_file(self, previous):
        """앞 기준일에 승인한 파일과 다른지. 오늘 승인한 파일은 다시 수집할 수 있어야 하므로 비교하지 않는다"""
        path = self._industry_path()
        return path.exists() and not (previous and previous["file_sha256"] == receive(path).sha256)


def blocking_failures(results):
    """그날의 게시를 막는 원천. 산학협력 파일은 거부돼도 마지막으로 승인된 파일을 쓰므로 막지 않는다"""
    return [s for s, r in results.items() if r in ("FAILED", "BLOCKED", LOCKED) and s != "INDUSTRY"]
