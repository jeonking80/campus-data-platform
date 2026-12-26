"""원천을 순서대로 수집하고 실행 기록을 남긴다. 검증과 정제는 process로 받아 실행한다(process.py)."""
import json
import logging
import time
import traceback
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from .career import parse_pages
from .gate import Mismatch, RefineFailed
from .ops import AlreadyFinished, LockLost
from .raw import BUCKET, ROW_NO, RawRun, prefix
from .sources import (INCREMENTAL, KST, SOURCES, SourceRejected, SourceUnavailable, Window, error_number, industry_path, midnight_after, parse_employment, parse_industry,
                      read_database, receive)

log = logging.getLogger(__name__)
RETRY_WAITS = (60, 300, 900)        # 접속 오류는 1분, 5분, 15분 뒤에 다시 시도한다
DEPENDS = {"HAKSA": (), "HAKSA_GRADE": ("HAKSA",), "LMS": ("HAKSA",), "LMS_ENROLL": ("HAKSA", "LMS"), "EMPLOYMENT": ("HAKSA",), "INDUSTRY": ("HAKSA",)}
# 실행하지 않은 이유. 실행했다면 실행 기록의 상태(ACCEPTED, BLOCKED, FAILED)를 쓴다
LOCKED, NOT_STARTED, NO_NEW_FILE, NOT_COLLECTED = "LOCKED", "NOT_STARTED", "NO_NEW_FILE", "NOT_COLLECTED"


@dataclass
class Clock:
    """시험에서는 기다리지 않는 시계로 바꾼다"""
    now: callable = lambda: datetime.now(KST)
    sleep: callable = time.sleep


@dataclass
class Collected:
    """검증 단계에 넘기는 값"""
    run_id: str
    raw: dict           # 원본을 저장한 실행 {as_of, run_id}. 재처리이면 run_id와 다르다
    prefix: str
    files: dict
    key_check: bool     # 참이면 files에 {표}_KEYS.parquet이 있다


class Runner:
    def __init__(self, univ, ops, raw_client, haksa, lms, inbox, process, known=None, clock=None, career=None):
        """haksa, lms: 읽기 전용 DB 연결 정보. inbox: 취업 파일과 엑셀이 들어오는 폴더.
        process(원천, Collected): 'ACCEPTED'나 'BLOCKED'를 돌려준다. 예외가 나면 실패로 기록한다.
        known(원천, 기준일): 그 기준일의 상태에 있는 {표: {키: 수정 시각}}. 전체 키 대조에서만 부른다.
        career: 취업관리 시스템의 API. 없으면 inbox의 CSV를 읽는다"""
        self.univ, self.ops, self.raw, self.haksa, self.lms, self.inbox = univ, ops, raw_client, haksa, lms, inbox
        self.process, self.known, self.clock, self.career = process, known, clock or Clock(), career

    # ── 대학 하나의 하루 ───────────────────────────────────
    def run_day(self, as_of, recollect=(), key_check=False):
        """{원천: 결과}. 이미 승인된 원천은 건너뛰므로, 실패를 고친 뒤 다시 부르면 남은 원천만 실행한다.
        recollect에 적은 원천은 승인됐어도 다시 수집한다. 앞 원천이 새로 실행됐으면 뒤 원천도 다시 실행한다.
        key_check이면 요일과 관계없이 전체 키 대조를 한다"""
        if isinstance(recollect, str) or not set(recollect) <= set(DEPENDS):
            raise ValueError(f"recollect에는 원천 이름의 목록을 넣어야 합니다: {', '.join(DEPENDS)}")
        self._check_date(as_of)
        with self.ops.university(self.univ.id) as lock:
            if not lock:
                raise ValueError("이 대학을 재처리하고 있습니다. 끝난 뒤 다시 실행하세요")
            self._check_finished(as_of)
            return self._run_day(as_of, recollect, key_check)

    def _run_day(self, as_of, recollect, key_check):
        results = {}
        for source, parents in DEPENDS.items():
            if any(results[p] != "ACCEPTED" for p in parents):
                results[source] = NOT_STARTED
                continue
            last = self.ops.last(self.univ.id, source, as_of)
            # 앞 원천보다 먼저 실행된 결과는 옛 학생 명단으로 검사한 것이다. 앞 원천이 실패했다가 나중에 복구돼도 여기서 찾는다
            stale = last and any(self.ops.last(self.univ.id, p, as_of)["seq"] > last["seq"] for p in parents)
            if last and last["status"] in ("ACCEPTED", "BLOCKED") and not stale and source not in recollect and not self._late_file(source, last):
                results[source] = last["status"]        # 중단된 실행은 운영자가 승인하거나 다시 수집하라고 해야 한다
            else:
                results[source] = self.run_source(source, as_of, key_check)
        return results

    def _check_date(self, as_of):
        if self.clock.now() < midnight_after(as_of):
            raise ValueError("기준일이 아직 끝나지 않아 수집할 수 없습니다")

    def _check_finished(self, as_of):
        if broken := self.unfinished(collecting=as_of):
            raise ValueError(f"재처리가 끝나지 않아 {broken}부터 옛 상태로 남아 있습니다. 먼저 {broken}부터 재처리하세요")

    # ── 원천 하나 ─────────────────────────────────────────
    def run_source(self, source, as_of, key_check=False):
        self._check_date(as_of)
        with self.ops.lock(self.univ.id, source, collecting=True) as lock:
            if not lock:
                return LOCKED
            self._check_finished(as_of)         # 하루치를 실행하는 도중에 잠금을 잃은 사이 재처리가 지나갔을 수 있다
            latest = self.ops.accepted(self.univ.id, source)
            if latest and latest["as_of"] > as_of:
                raise ValueError("과거 기준일은 다시 수집할 수 없습니다. 저장된 원본으로 재처리하세요")
            previous = self.ops.accepted(self.univ.id, source, before=as_of)
            if source == "INDUSTRY":
                today = self.ops.accepted_on(self.univ.id, source, as_of)
                last = today or previous
                changed = self._new_industry_file(last)
                # 오늘 받아 승인한 파일이 그대로 있으면 아래에서 다시 읽기만 하면 된다
                if changed or not (today and self._industry_path().exists() and self.ops.get(_raw_id(today))["as_of"] == as_of):
                    # 마지막 엑셀을 오늘의 학생 명단으로 다시 검사한다. 새 엑셀이 거부돼도 이 결과를 쓸 수 있게 먼저 한다
                    again = self._refine_again(lock, source, as_of, previous, last) if last else NO_NEW_FILE
                    if again == LOCKED or not changed:
                        return again
            window = Window.of(as_of, previous and previous["as_of"]) if source in INCREMENTAL else None
            key_check = bool(previous) and source in INCREMENTAL and (key_check or self._key_check_due(source, as_of))

            def collect(run_id):
                known = self.known(source, previous["as_of"]) if key_check else None
                return self._collect(source, as_of, run_id, window, known, key_check)

            return self._execute(lock, source, as_of, previous, collect, range_from=window and window.start, key_check=key_check)

    def _execute(self, lock, source, as_of, previous, obtain, approved=None, **values):
        """실행 1회. obtain(실행 번호)은 정제할 원본을 돌려준다. approved: 같은 원본의 결과를 운영자가 승인한 실행"""
        try:
            run_id = self.ops.start(lock, self.univ.id, source, as_of, self.clock.now(), previous, **values)
        except LockLost:
            return LOCKED           # 그사이 다른 실행이 시작됐을 수 있다
        try:
            collected = obtain(run_id)
            if "collected_at" not in values:
                self.ops.update(run_id, collected_at=self.clock.now())
            status, decision = self.process(source, collected), {}
            if status not in ("ACCEPTED", "BLOCKED"):
                raise RuntimeError("검증 결과가 올바르지 않습니다")
            if status == "BLOCKED" and approved and approved["approved_by"] and self._findings(run_id) == self._findings(approved["run_id"]):
                # 이미 확인하고 승인한 내용과 똑같으면 다시 묻지 않는다
                status, decision = "ACCEPTED", {k: approved[k] for k in ("approved_by", "approved_reason", "approved_at")}
            self.ops.update(run_id, status=status, finished_at=self.clock.now(), **decision)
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
            return self._fail(run_id, "ERROR", describe(e))

    def _findings(self, run_id):
        """운영자가 보고 판단한 내용: 중단 사유, 격리된 졸업자 수, 표마다 격리된 행과 사유"""
        run, counts = self.ops.get(run_id), self.ops.counts(run_id)
        # 요약이 없는 예전 기록은 같은지 알 수 없으므로 실행 번호를 넣어 다르다고 본다
        return run["blocked_reason"], run["graduate_quarantined"], {t: c["quarantine_digest"] or run_id for t, c in counts.items()}

    def _fail(self, run_id, failure, detail):
        log.error("수집 실패 %s %s: %s", run_id, failure, detail)
        try:
            self.ops.update(run_id, status="FAILED", failure=failure, failure_detail=detail, finished_at=self.clock.now())
        except AlreadyFinished:
            # 잠금 접속이 끊긴 사이에 다른 실행이 시작되면 이 실행은 이미 INTERRUPTED로 끝나 있다. 그 밖의 경우는 코드의 오류다
            if self.ops.get(run_id)["failure"] != "INTERRUPTED":
                raise
        return "FAILED"

    # ── 저장된 원본으로 다시 정제 ────────────────────────────
    def reprocess(self, start):
        """{기준일: {원천: 결과}}. 원천을 다시 읽지 않는다. 뒤의 날짜가 앞의 상태를 이어받으므로 마지막 기준일까지 차례대로 한다.
        이어받을 상태를 만들지 못한 날에서 멈춘다. 고치거나 승인한 뒤 다시 부르면 된다"""
        with self.ops.university(self.univ.id, alone=True) as lock:
            if not lock:
                raise ValueError("이 대학의 수집이나 다른 재처리가 실행 중입니다. 끝난 뒤 다시 실행하세요")
            return self._reprocess(start)

    def _reprocess(self, start):
        results, day = {}, self.ops.day_after(self.univ.id, start - timedelta(days=1))
        if day != start:
            raise ValueError(f"{start}에 저장된 원본이 없습니다")
        while day:
            done, stopped = results.setdefault(day, {}), False
            for source, parents in DEPENDS.items():
                before = self.ops.accepted_on(self.univ.id, source, day)
                bases = self._bases(source, day, before)
                if not bases:
                    done[source] = NOT_COLLECTED
                    continue
                if any(done[p] != "ACCEPTED" for p in parents):
                    done[source] = NOT_STARTED
                else:
                    for base in bases:
                        done[source] = self._again(source, day, base)
                after = self.ops.accepted_on(self.univ.id, source, day)
                stopped |= bool(before) and after["seq"] == before["seq"]
            day = None if stopped else self.ops.day_after(self.univ.id, day)
        return results

    def unfinished(self, collecting=None):
        """재처리가 도중에 멈춰 옛 결과가 남은 첫 기준일. 없으면 None.
        collecting: 지금 수집하려는 기준일. 그날의 뒤 원천만 옛 결과이면 다시 수집해서 끝낼 수 있으므로 빼고 찾는다"""
        return min((day for day, _ in stale(self.ops, self.univ.id, collecting)), default=None)

    def _bases(self, source, day, accepted):
        """그날 다시 정제할 실행. 승인된 결과가 있으면 뒤의 날짜가 그것을 이어받았다.
        마지막 기준일이면 승인된 뒤에 다시 수집했다가 중단된 원본도 이어서 한다. 빼면 중단된 사실이 가려진다"""
        last = self.ops.collected(self.univ.id, source, day)
        if not accepted or last["seq"] == accepted["seq"] or _raw_id(last) == _raw_id(accepted):
            return [r for r in (accepted or last,) if r]
        later = self.ops.accepted(self.univ.id, source)
        return [accepted, last] if later["as_of"] == day else [accepted]

    def _again(self, source, as_of, base):
        with self.ops.lock(self.univ.id, source) as lock:
            if not lock:
                return LOCKED
            return self._refine_again(lock, source, as_of, self.ops.accepted(self.univ.id, source, before=as_of), base)

    def _refine_again(self, lock, source, as_of, previous, base):
        """base가 쓴 원본을 새 실행으로 정제한다. 원본의 수집 정보는 그대로 옮긴다"""
        raw = self.ops.get(_raw_id(base))

        def reuse(run_id):
            folder = prefix(source, self.univ.code, raw["as_of"], raw["run_id"])
            manifest = json.loads(self.raw.get_object(Bucket=BUCKET, Key=folder + "manifest.json")["Body"].read())
            return Collected(run_id, {"as_of": raw["as_of"].isoformat(), "run_id": raw["run_id"]}, folder, manifest["files"], raw["key_check"])
        copied = {k: raw[k] for k in ("range_from", "key_check", "file_sha256", "file_received_at", "collected_at")}
        return self._execute(lock, source, as_of, previous, reuse, approved=base, raw_run_id=raw["run_id"], **copied)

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
        if source == "EMPLOYMENT" and self.career:
            file = self._retry(run_id, self.career.receive)
            self._keep_original(run_id, run, file)
            extract = parse_pages(file.body, self.univ.code)
        elif source == "EMPLOYMENT":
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
        return Collected(run_id, {"as_of": as_of.isoformat(), "run_id": run_id}, run.prefix, files, key_check)

    def _keep_original(self, run_id, run, file, manifest=None):
        """받은 파일을 검사하기 전에 그대로 남긴다. 거부한 파일도 원인을 찾을 수 있어야 한다"""
        run.put(f"original/{file.name}", file.body)
        if manifest:
            run.put(f"original/{manifest.name}", manifest.body)
        self.ops.update(run_id, file_sha256=file.sha256, file_received_at=file.received_at)

    def _industry_path(self):
        return industry_path(self.inbox, self.univ.code)

    def _late_file(self, source, last):
        """마지막 엑셀을 다시 쓴 날에 뒤늦게 새 엑셀이 올라왔는지"""
        reused = source == "INDUSTRY" and last["raw_run_id"] and self.ops.get(last["raw_run_id"])["as_of"] < last["as_of"]
        return bool(reused) and self._new_industry_file(last)

    def _new_industry_file(self, previous):
        """마지막으로 승인한 파일과 다른 파일이 와 있는지"""
        path = self._industry_path()
        return path.exists() and not (previous and previous["file_sha256"] == receive(path).sha256)


def _raw_id(run):
    return run["raw_run_id"] or run["run_id"]


def stale(ops, university_id, collecting=None):
    """재처리가 끝나지 않아 옛 결과로 남아 있는 {(기준일, 원천)}"""
    found, latest, runs = set(), {}, {(r["as_of"], r["source"]): r for r in ops.current(university_id)}
    for (day, source), r in runs.items():
        # 앞날의 결과가 바뀌었는데 옛 결과를 이어받은 채이다
        if r["previous_run_id"] != latest.get(source):
            found.add((day, source))
        latest[source] = r["run_id"]
        # 앞 원천만 재처리되고 뒤 원천은 옛 학생 명단으로 검사한 결과다. 재수집한 뒤의 실패는 평소의 실패이므로 여기서 막지 않는다
        parents = [runs[day, p] for p in DEPENDS[source] if (day, p) in runs]
        if day != collecting and any(p["raw_run_id"] and p["seq"] > r["seq"] for p in parents):
            found.add((day, source))
    return found


def describe(e):
    """기록에 남길 예외. 예외의 문구에는 학번 같은 원래 값이 들어 있을 수 있어 종류, 오류 번호, 위치만 적는다"""
    where = traceback.extract_tb(e.__traceback__)[-1]
    return f"{' '.join(filter(None, (type(e).__name__, error_number(e))))} ({Path(where.filename).name}:{where.lineno})"
