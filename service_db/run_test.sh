#!/usr/bin/env bash
# 빈 임시 PostgreSQL을 만들어 서비스 DB 구조를 검증하고 지운다. 기존 DB에는 접속하지 않는다.
# 사용법: PG_BIN=/usr/lib/postgresql/17/bin ./run_test.sh   (root로 실행하면 postgres 계정으로 바꿔 실행)
set -euo pipefail
PG_BIN="${PG_BIN:-$(pg_config --bindir)}"
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="$(mktemp -d "${TMPDIR:-/var/tmp}/svc-schema.XXXXXX")"
run() { if [ "$(id -u)" = 0 ]; then runuser -u postgres -- "$@"; else "$@"; fi; }
cleanup() { run "$PG_BIN/pg_ctl" -D "$WORK/data" -m immediate stop >/dev/null 2>&1 || true; rm -rf "$WORK"; }
trap cleanup EXIT
[ "$(id -u)" = 0 ] && chown postgres "$WORK"
run "$PG_BIN/initdb" -D "$WORK/data" -U postgres -A trust -E UTF8 --locale=C >/dev/null
run "$PG_BIN/pg_ctl" -D "$WORK/data" -o "-c listen_addresses='' -k $WORK" -l "$WORK/log" -w start >/dev/null
psql_as() { local u="$1"; shift; PGOPTIONS="-c client_encoding=UTF8" psql -X -q -h "$WORK" -U "$u" -d svc "$@"; }
psql -X -q -h "$WORK" -U postgres -d postgres -v ON_ERROR_STOP=1 <<'SQL'
create role migrator  login nosuperuser bypassrls;   -- Neon의 기본 소유자와 같은 조건
create database svc owner migrator;
SQL
for _ in 1 2; do psql -X -q -h "$WORK" -U postgres -d postgres -v ON_ERROR_STOP=1 -f "$HERE/roles.sql"; done   # 두 번 실행해도 된다
psql_as migrator -v ON_ERROR_STOP=1 -f "$HERE/schema.sql"
psql_as postgres -At -c "select version()"
psql_as postgres -f "$HERE/schema_test.sql" 2>&1 | sed -E 's/^psql:[^ ]+ (NOTICE|ERROR):  /\1 /; s/^NOTICE //' | grep -v '^$'

echo '── 조회 중 슬롯 비우기: 2초 안에 잠금을 얻지 못하면 포기'
psql_as app_user -c "begin; select count(*) from svc.student; select pg_sleep(5); commit" >/dev/null 2>&1 &
reader=$!
for _ in $(seq 50); do   # 조회가 잠금을 잡을 때까지 기다린다
  [ "$(psql_as postgres -At -c "select count(*) from pg_locks where relation='svc.student_a'::regclass and mode='AccessShareLock'")" != 0 ] && break; sleep 0.1
done
next_xid() { psql_as postgres -At -c "select pg_snapshot_xmax(pg_current_snapshot())"; }
xid="$(next_xid)"
out="$(psql_as publisher -v VERBOSITY=sqlstate -c "select svc.reset_inactive_slot()" 2>&1 || true)"
wait "$reader" || true
used=$(( $(next_xid) - xid ))
case "$out" in *55P03*) echo '통과: 잠금 시간 초과 (55P03)';; *) echo "실패: 55P03 기대, 실제 $out"; exit 1;; esac
# 한 트랜잭션이 하위 트랜잭션을 64개보다 많이 쓰면 그동안 다른 조회가 느려진다
[ "$used" -gt 0 ] && [ "$used" -lt 64 ] && echo "통과: 기다리는 동안 쓴 트랜잭션 번호가 64개보다 적음 = $used" || { echo "실패: 트랜잭션 번호 $used개"; exit 1; }
# 앞 시험에서 슬롯 a에는 누리대 3,440명만 옮겨 두었다
n="$(psql_as postgres -At -c "select count(*) from svc.student where slot='a'")"
[ "$n" = 3440 ] && echo "통과: 비우지 못한 슬롯의 데이터 유지 = $n" || { echo "실패: 데이터 유지 $n"; exit 1; }
echo '모든 검사 통과'
