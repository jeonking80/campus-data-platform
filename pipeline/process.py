"""수집한 원본을 정제 작업에 넘기고, 돌려받은 건수로 승인할지 정한다. Runner의 process와 known으로 쓴다."""
import json
import os
import secrets
import subprocess
import threading
from contextlib import suppress
from datetime import timedelta

import pyarrow.dataset as ds

from . import gate, settings
from .gate import RefineFailed
from .rules import folder
from .runner import DEPENDS
from .sources import SOURCES


class Processor:
    def __init__(self, univ, ops, engine, filesystem, prefix=""):
        """engine(요청 목록): 정제를 실행하고 결과 목록을 돌려준다. filesystem: lake-pii의 상태를 읽을 수 있는 pyarrow 파일 시스템.
        prefix: 버킷 아래의 경로. 시험이 자기 경로만 쓰게 할 때 준다"""
        self.univ, self.ops, self.engine, self.fs, self.prefix = univ, ops, engine, filesystem, prefix

    def request(self, source, run, previous, collected):
        parents = {p: self.ops.last(self.univ.id, p, run["as_of"]) for p in DEPENDS[source]}
        if missing := [p for p, r in parents.items() if not r or r["status"] != "ACCEPTED"]:
            raise RefineFailed(f"앞 원천이 승인되지 않음: {', '.join(missing)}")
        return {"univ": self.univ.code, "source": source, **_ref(run), "raw": collected.raw, "full": run["range_from"] is None, "key_check": collected.key_check,
                "previous": previous and _ref(previous), "parents": {p: _ref(r) for p, r in parents.items()}}

    def __call__(self, source, collected):
        run = self.ops.get(collected.run_id)
        previous = run["previous_run_id"] and self.ops.get(run["previous_run_id"])
        (result,) = self.engine([self.request(source, run, previous, collected)])
        before, reasons = self.ops.counts(previous["run_id"]) if previous else {}, []
        for table, c in result["tables"].items():
            gate.reconcile(table, c, collected.files[f"{table}.parquet"]["rows"], before.get(table))
            reasons += gate.blocked(table, c, first=previous is None)
        self.ops.save_result(run["run_id"], result["tables"], blocked_reason="; ".join(reasons) or None,
                             graduate_quarantined=result["graduate_quarantined"] if source == "HAKSA" else None)
        return "BLOCKED" if reasons else "ACCEPTED"

    def known(self, source, as_of):
        """그 기준일의 상태에 있는 {표: {키: 수정 시각}}"""
        run, found = self.ops.accepted(self.univ.id, source, before=as_of + timedelta(days=1)), {}
        for t in SOURCES[source]:
            path = f"lake-pii/{self.prefix}{folder(f'state/{t.name}', self.univ.code, _ref(run))}"
            rows = ds.dataset(path, filesystem=self.fs, format="parquet").to_table(columns=[t.keys[0], t.modified])
            found[t.name] = dict(zip(*(c.to_pylist() for c in rows.columns)))
        return found


def _ref(run):
    return {"as_of": run["as_of"].isoformat(), "run_id": run["run_id"]}


class GlueEngine:
    """로컬 Docker의 Glue 이미지에서 실행한다. Spark를 띄우는 데 정제보다 오래 걸리므로 한 번 띄워 계속 쓰고, 끝나면 close로 닫는다"""
    def __init__(self, lake_prefix="", limit=1800):
        self.lake_prefix, self.limit, self.job, self.name = lake_prefix, limit, None, None

    def __enter__(self):
        return self

    def __exit__(self, error, *_):
        if error and self.job is not None:
            self.kill()             # 하던 정제가 끝나기를 기다리지 않는다
        self.close()

    def __call__(self, requests):
        """요청을 한 줄씩 보내고 답을 기다린다. 작업이 죽으면 실패로 끝내고 다음에 새로 띄운다"""
        if not requests:
            return []
        if self.job is None:
            self._start()
        timer, found = threading.Timer(self.limit, self.kill), []
        timer.start()
        try:
            for request in requests:
                self.job.stdin.write(json.dumps(request) + "\n")
            self.job.stdin.flush()
            for line in self.job.stdout:
                if line.startswith("RESULT "):
                    found.append(json.loads(line.removeprefix("RESULT ")))
                    if len(found) == len(requests):
                        return found
                else:
                    self.log.write(line)
        except BrokenPipeError:
            pass
        finally:
            timer.cancel()
        self.kill()
        self._finish("refine-error.log")
        raise RefineFailed("정제 작업이 실패함. 자세한 내용은 .local/refine-error.log")

    def _start(self):
        # Spark의 기록에는 원래 값이 들어 있을 수 있어 실행 기록이 아니라 이 PC의 파일에만, 본인만 읽을 수 있게 남긴다
        self.name = f"campus-refine-{secrets.token_hex(4)}"
        self.path = settings.ROOT / ".local" / f"{self.name}.log"
        self.log = open(os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8")
        self.job = subprocess.Popen(["docker", "compose", "run", "--rm", "-T", "--pull", "never", "--name", self.name, "-e", f"LAKE_PREFIX={self.lake_prefix}", "glue",
                                     "pipeline/refine_job.py"], cwd=settings.ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, text=True, encoding="utf-8")

    def kill(self):
        """컨테이너를 강제로 끝낸다. docker compose만 끝내면 컨테이너가 남는다"""
        subprocess.run(["docker", "rm", "-f", self.name], capture_output=True)

    def close(self):
        """남은 일이 없음을 알리고 끝나기를 기다린다. 기록은 실패했을 때만 남긴다"""
        if self.job is not None:
            with suppress(BrokenPipeError):
                self.job.stdin.close()
            self.job.stdout.read()
            self._finish(None)

    def _finish(self, keep):
        with suppress(BrokenPipeError):
            self.job.stdin.close()
        self.job.stdout.close()
        self.job.wait()
        self.log.close()
        self.path.replace(self.path.with_name(keep)) if keep else self.path.unlink()
        self.job = None
