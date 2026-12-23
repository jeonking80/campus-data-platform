"""수집한 원본을 정제 작업에 넘기고, 돌려받은 건수로 승인할지 정한다. Runner의 process와 known으로 쓴다."""
import json
import os
import subprocess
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

    def request(self, source, run, previous, key_check):
        parents = {p: self.ops.last(self.univ.id, p, run["as_of"]) for p in DEPENDS[source]}
        if missing := [p for p, r in parents.items() if not r or r["status"] != "ACCEPTED"]:
            raise RefineFailed(f"앞 원천이 승인되지 않음: {', '.join(missing)}")
        return {"univ": self.univ.code, "source": source, **_ref(run), "key_check": key_check,
                "previous": previous and _ref(previous), "parents": {p: _ref(r) for p, r in parents.items()}}

    def __call__(self, source, collected):
        run = self.ops.get(collected.run_id)
        previous = self.ops.accepted(self.univ.id, source, before=run["as_of"])
        (result,) = self.engine([self.request(source, run, previous, collected.key_check)])
        before, reasons = self.ops.counts(previous["run_id"]) if previous else {}, []
        for table, c in result["tables"].items():
            gate.reconcile(table, c, collected.files[f"{table}.parquet"]["rows"], before.get(table))
            reasons += gate.blocked(table, c, first=previous is None)
        self.ops.save_counts(run["run_id"], result["tables"])
        self.ops.update(run["run_id"], previous_run_id=previous and previous["run_id"], blocked_reason="; ".join(reasons) or None,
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


def results(output, count):
    found = [json.loads(line.removeprefix("RESULT ")) for line in output.splitlines() if line.startswith("RESULT ")]
    if len(found) != count:
        raise RefineFailed("정제 작업의 결과 수가 요청과 다름")
    return found


class GlueEngine:
    """로컬 Docker의 Glue 이미지에서 실행한다"""
    def __init__(self, lake_prefix=""):
        self.lake_prefix = lake_prefix

    def __call__(self, requests):
        run = subprocess.run(["docker", "compose", "run", "--rm", "-T", "--pull", "never", "-e", f"LAKE_PREFIX={self.lake_prefix}", "glue",
                              "pipeline/refine_job.py", json.dumps(requests)], cwd=settings.ROOT, capture_output=True, text=True, timeout=1800, env={**os.environ})
        if run.returncode:
            # Spark의 오류에는 원래 값이 들어 있을 수 있어 실행 기록이 아니라 이 PC의 파일에만 남긴다
            log = settings.ROOT / ".local" / "refine-error.log"
            log.unlink(missing_ok=True)     # 새로 만들어야 처음부터 본인만 읽을 수 있다
            with open(os.open(log, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
                f.write(run.stdout + run.stderr)
            raise RefineFailed("정제 작업이 실패함. 자세한 내용은 .local/refine-error.log")
        return results(run.stdout, len(requests))
