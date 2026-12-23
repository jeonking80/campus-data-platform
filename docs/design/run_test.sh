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
create role publisher login nosuperuser nobypassrls;
create role app_user  login nosuperuser nobypassrls;
create database svc owner migrator;
SQL
psql_as migrator -f "$HERE/service_schema.sql"
psql_as postgres -At -c "select version()"
psql_as postgres -f "$HERE/service_schema_test.sql" 2>&1 | sed -E 's/^psql:[^ ]+ (NOTICE|ERROR):  /\1 /; s/^NOTICE //' | grep -v '^$'
