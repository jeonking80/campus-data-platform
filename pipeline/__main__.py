"""수집, 검증, 정제, 게시를 실행한다.
  uv run python -m pipeline run --univ GAON --day 2026-12-23
  uv run python -m pipeline daily
  uv run python -m pipeline schedule --at 02:00
  uv run python -m pipeline reprocess --univ GAON --from 2026-12-20
  uv run python -m pipeline publish --day 2026-12-23
  uv run python -m pipeline upload
  uv run python -m pipeline approve 20261224T050000-1a2b3c4d --by 운영자 --reason "학과 통합으로 줄어든 것을 확인함"
"""
import argparse
import logging
from datetime import date, datetime, time, timedelta

import boto3
import pyarrow.fs
from botocore.config import Config

from . import lake, neon, ops, service_db, settings
from .career import CareerApi
from .process import GlueEngine, Processor
from .publish import Publisher, PublishFailed, PublishRefused
from .runner import DEPENDS, Runner
from .schedule import every_day
from .sources import KST, Oracle, Postgres


def build(env, univ, engine, inbox=settings.ROOT / ".local" / "inbox"):
    endpoint = f"127.0.0.1:{env.get('S3_PORT', '8333')}"
    raw = boto3.client("s3", endpoint_url=f"http://{endpoint}", region_name="us-east-1", aws_access_key_id=env["S3_COLLECTOR_ACCESS_KEY"],
                       aws_secret_access_key=env["S3_COLLECTOR_SECRET_KEY"], config=Config(s3={"addressing_style": "path"}))
    # 수집기의 키로는 정제한 결과를 읽을 수 없어 어제 상태는 정제 작업의 키로 읽는다
    refined = pyarrow.fs.S3FileSystem(access_key=env["S3_REFINER_ACCESS_KEY"], secret_key=env["S3_REFINER_SECRET_KEY"], endpoint_override=endpoint,
                                      scheme="http", region="us-east-1")
    records = ops.Ops(ops.login(env))
    processor = Processor(univ, records, engine, refined)
    haksa = Oracle(user=f"{univ.code}_READER", password=env["ORACLE_READER_PASSWORD"], dsn=settings.oracle_dsn(env), schema=univ.haksa_schema)
    lms = Postgres(settings.postgres(env, "LMS_PORT", 5433, dbname="lms", user=f"{univ.code}_READER".lower(), password=env["LMS_READER_PASSWORD"]), univ.lms_schema)
    career = CareerApi(int(env.get("CAREER_PORT", 8000)), env[f"CAREER_API_{univ.code}_PASSWORD"]) if univ.employment_source == "api" else None
    return Runner(univ, records, raw, haksa, lms, inbox, processor, processor.known, career=career)


def publish(env, univs, records, day):
    endpoint = f"127.0.0.1:{env.get('S3_PORT', '8333')}"
    aggregate, detail = (lake.connect(endpoint, env[f"S3_{name}_ACCESS_KEY"], env[f"S3_{name}_SECRET_KEY"]) for name in ("AGGREGATOR", "PUBLISHER"))
    try:
        results = Publisher(service_db.publisher(env), records, univs.values(), aggregate, detail).publish(day)
    except PublishRefused as e:
        print(e)
        return 2
    except PublishFailed as e:
        print(f"게시가 끝나지 않았습니다: {e}. 같은 명령을 다시 실행하세요. 이미 전환됐다면 60초 뒤에 실행됩니다")
        return 1
    for code, failed in results.items():
        print(f"{univs[code].name}: " + (f"갱신 실패 ({', '.join(failed)}). 직전 게시를 유지합니다" if failed else f"{day} 기준으로 게시했습니다"))
    return int(any(results.values()))


def upload(env, univs):
    if not env.get("NEON_DATABASE_URL"):
        print(".env에 NEON_DATABASE_URL이 없습니다. README의 '공개 데모에 올리기'를 확인하세요")
        return 2
    try:
        results = neon.upload(service_db.publisher(env), neon.Neon(env["NEON_DATABASE_URL"]), list(univs.values()))
    except neon.UploadRefused as e:
        print(e)
        return 2
    except neon.NeonError as e:
        print(f"올리지 못했습니다: {e}. 같은 명령을 다시 실행하세요. 이미 올라갔어도 결과는 같습니다")
        return 1
    for code, (day, new) in results.items():
        print(f"{univs[code].name}: 화면의 기준일 {day or '없음'}, 새로 올린 게시 {new}건")
    return 0


def report(records, univ, days):
    """기준일과 원천마다 결과를 보여 준다. 모두 승인됐으면 0"""
    for day, results in days.items():
        print(f"[{day}]")
        for source, result in results.items():
            last = records.last(univ.id, source, day)
            print(f"{source:12} {result:12} {last and (last['blocked_reason'] or last['failure_detail']) or ''}  {last['run_id'] if last and result == 'BLOCKED' else ''}".rstrip())
    # 산학협력이 거부돼도 게시는 막지 않지만(8장), 사람이 확인해야 하므로 종료 코드는 1이다
    return int(any(r in ("BLOCKED", "FAILED", "LOCKED", "NOT_STARTED") for results in days.values() for r in results.values()))


def daily(env, univs, records, day):
    """모든 대학의 하루치를 수집하고 정제한 뒤 게시한다. 한 대학이 실패해도 나머지는 계속한다. 실패한 대학은 게시가 직전 결과를 유지한다"""
    codes = []
    with records.daily() as lock:
        if not lock:
            print("앞에서 시작한 daily가 끝나지 않아 시작하지 않습니다")
            return 2
        with GlueEngine() as engine:
            for univ in univs.values():
                print(univ.name)
                try:
                    codes.append(report(records, univ, {day: build(env, univ, engine).run_day(day)}))
                except ValueError as e:
                    print(e)
                    codes.append(2)
        return max(*codes, publish(env, univs, records, day))


def yesterday():
    return datetime.now(KST).date() - timedelta(days=1)


def main():
    univs = settings.universities()
    parser = argparse.ArgumentParser(prog="python -m pipeline")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="하루치를 수집하고 정제한다")
    run.add_argument("--univ", choices=univs, required=True)
    run.add_argument("--day", type=date.fromisoformat, required=True, help="데이터 기준일")
    run.add_argument("--recollect", nargs="+", choices=DEPENDS, default=(), help="승인됐어도 다시 수집할 원천")
    run.add_argument("--key-check", action="store_true", help="요일과 관계없이 전체 키 대조를 한다")
    again = commands.add_parser("reprocess", help="저장된 원본으로 그날부터 마지막 기준일까지 다시 정제한다. 원천은 읽지 않는다")
    again.add_argument("--univ", choices=univs, required=True)
    again.add_argument("--from", dest="start", type=date.fromisoformat, required=True, help="다시 정제할 첫 기준일")
    push = commands.add_parser("publish", help="승인된 결과로 모든 대학의 서비스 DB를 새 기준일로 바꾼다")
    push.add_argument("--day", type=date.fromisoformat, required=True, help="데이터 기준일")
    every = commands.add_parser("daily", help="모든 대학을 수집하고 정제한 뒤 게시한다")
    every.add_argument("--day", type=date.fromisoformat, help="데이터 기준일. 기본값은 어제")
    timer = commands.add_parser("schedule", help="켜 두면 매일 정해진 시각에 어제 기준으로 daily를 한 번 실행한다")
    timer.add_argument("--at", type=time.fromisoformat, default=time(2), help="시작할 시각(한국 시간). 기본값은 02:00")
    commands.add_parser("upload", help="로컬에 게시한 결과를 공개 데모의 Neon에 올린다")
    approve = commands.add_parser("approve", help="기준을 넘어 중단된 실행을 승인한다")
    approve.add_argument("run_id")
    approve.add_argument("--by", required=True)
    approve.add_argument("--reason", required=True)
    args, env = parser.parse_args(), settings.load_env()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if args.command == "upload":
        return upload(env, univs)
    records = ops.Ops(ops.login(env))
    if args.command == "approve":
        records.approve(args.run_id, args.by, args.reason, datetime.now(KST))
        print("승인했습니다. run이나 reprocess를 다시 실행하면 이어서 처리합니다.")
        return 0
    if args.command == "publish":
        return publish(env, univs, records, args.day)
    if args.command == "daily":
        return daily(env, univs, records, args.day or yesterday())
    if args.command == "schedule":
        try:
            every_day(args.at, lambda: daily(env, univs, records, yesterday()))
        except KeyboardInterrupt:
            return 130
    univ = univs[args.univ]
    with GlueEngine() as engine:
        runner = build(env, univ, engine)
        try:
            days = runner.reprocess(args.start) if args.command == "reprocess" else {args.day: runner.run_day(args.day, args.recollect, args.key_check)}
        except ValueError as e:
            print(e)
            return 2
    code = report(records, univ, days)
    if args.command == "reprocess" and runner.unfinished():
        print("도중에 멈췄습니다. 고치거나 승인한 뒤 같은 명령을 다시 실행하세요.")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
