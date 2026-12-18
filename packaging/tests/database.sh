#!/usr/bin/env bash
set -Eeuo pipefail
# Use only a new, private Unix socket and a disposable PostgreSQL data directory.
[[ $(id -un) == postgres ]]
unset PGHOSTADDR PGSERVICE PGSERVICEFILE PGOPTIONS PGPASSWORD
tmp=$(mktemp -d /tmp/pbs-database.XXXXXXXX)
export PGHOST=$tmp PGDATA=$tmp/data PGUSER=postgres PGPORT=55432 PGDATABASE=postgres
trap 'if [[ -f $PGDATA/postmaster.pid ]]; then pg_ctl -m fast -w stop; fi; rm -rf -- "$tmp"' EXIT
cd "$tmp"
initdb --auth-local=peer --auth-host=reject -E UTF8 --locale=C
pg_ctl -l "$tmp/postgres.log" -o "-k $tmp -h '' -p $PGPORT" -w start
psql -XAtc 'show server_version' | grep '^10\.23'
createdb lab
psql -X -v ON_ERROR_STOP=1 -d lab -c 'create schema pbs' -f /opt/pbs/libexec/pbs_db_schema.sql
psql -X -v ON_ERROR_STOP=1 -d lab <<'SQL'
INSERT INTO pbs.server VALUES (42, now(), now(), hstore('large',repeat('x',65536)) || hstore('obsolete','yes'));
UPDATE pbs.server SET attributes = attributes - ARRAY['obsolete']::text[];
SQL
pg_dump -Fc lab > lab.dump
createdb recovered
pg_restore --exit-on-error -d recovered lab.dump
psql -XAt -d recovered -c "select pbs_schema_version, length(attributes->'large'), defined(attributes,'obsolete') from pbs.info,pbs.server" | grep -Fx '1.5.0|65536|f'
