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
# 시험용 비밀번호는 실행할 때마다 새로 만들고 저장하지 않는다
export PUBLISHER_PASSWORD="$(head -c 18 /dev/urandom | base64)" APP_USER_PASSWORD="$(head -c 18 /dev/urandom | base64)"
psql -X -q -h "$WORK" -U postgres -d postgres -v ON_ERROR_STOP=1 -f "$HERE/service_roles.sql"
psql_as migrator -f "$HERE/service_schema.sql"
psql_as postgres -At -c "select version()"
psql_as postgres -f "$HERE/service_schema_test.sql" 2>&1 | sed -E 's/^psql:[^ ]+ (NOTICE|ERROR):  /\1 /; s/^NOTICE //' | grep -v '^$'

echo '── 조회 중 슬롯 비우기: 2초 안에 잠금을 얻지 못하면 포기'
psql_as app_user -c "begin; select count(*) from svc.student; select pg_sleep(5); commit" >/dev/null 2>&1 &
reader=$!
for _ in $(seq 50); do   # 조회가 잠금을 잡을 때까지 기다린다
  [ "$(psql_as postgres -At -c "select count(*) from pg_locks where relation='svc.student_a'::regclass and mode='AccessShareLock'")" != 0 ] && break; sleep 0.1
done
out="$(psql_as publisher -v VERBOSITY=sqlstate -c "select svc.reset_inactive_slot()" 2>&1 || true)"
wait "$reader" || true
case "$out" in *55P03*) echo '통과: 잠금 시간 초과 (55P03)';; *) echo "실패: 55P03 기대, 실제 $out"; exit 1;; esac
# 앞 시험에서 슬롯 a에는 누리대 3,440명만 옮겨 두었다
n="$(psql_as postgres -At -c "select count(*) from svc.student where slot='a'")"
[ "$n" = 3440 ] && echo "통과: 비우지 못한 슬롯의 데이터 유지 = $n" || { echo "실패: 데이터 유지 $n"; exit 1; }
echo '모든 검사 통과'
