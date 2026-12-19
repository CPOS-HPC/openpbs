#!/usr/bin/env bash
set -Eeuo pipefail
# Use only a new, private Unix socket and a disposable PostgreSQL data directory.
[[ $(id -un) == postgres ]]
unset PGHOSTADDR PGSERVICE PGSERVICEFILE PGOPTIONS PGPASSWORD
tmp=$(mktemp -d /var/lib/pgsql/pbs-database.XXXXXXXX)
export PGHOST=$tmp PGDATA=$tmp/data PGUSER=postgres PGPORT=55432 PGDATABASE=postgres
trap 'if [[ -f $PGDATA/postmaster.pid ]]; then pg_ctl -m fast -w stop; fi; rm -rf -- "$tmp"' EXIT
gate=$(dirname "$(readlink -f "$0")")/vm/datastore.sql
cd "$tmp"
initdb --auth-local=peer --auth-host=reject -E UTF8 --locale=C
pg_ctl -l "$tmp/postgres.log" -o "-k $tmp -h '' -p $PGPORT" -w start
rocky=$(rpm --eval '%{rhel}')
psql -XAtc 'show server_version' | cut -d' ' -f1 | grep -Fx "$(rpm -q --qf '%{VERSION}' postgresql-server)"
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

check_schema() {
    psql -X -v ON_ERROR_STOP=1 -v rocky_major="$rocky" -d "$1" -f "$gate"
}
reject_schema() {
    if check_schema incompatible >gate.log 2>&1; then
        echo "Accepted invalid datastore: $1" >&2
        exit 1
    fi
    grep -F "$1" gate.log
}
check_schema lab
check_schema recovered
# The upgrade VM calls the gate without a target and must stay on PG 10.23.
if [[ $rocky == 8 ]]; then
    psql -X -v ON_ERROR_STOP=1 -d lab -f "$gate"
else
    if psql -X -v ON_ERROR_STOP=1 -d lab -f "$gate" >gate.log 2>&1; then
        echo 'EL8 upgrade gate accepted a newer PostgreSQL server' >&2
        exit 1
    fi
    grep -F 'Unsupported PostgreSQL server_version_num' gate.log
fi
createdb incompatible
reject_schema 'Missing hstore'
psql -X -v ON_ERROR_STOP=1 -d incompatible -c 'CREATE EXTENSION hstore'
reject_schema 'Missing pbs.info'
for change in "INSERT INTO pbs.info VALUES ('1.6.0')" \
              "INSERT INTO pbs.info VALUES ('1.5.0'), ('1.5.0')" \
              "INSERT INTO pbs.info VALUES (NULL)" "DELETE FROM pbs.info"; do
    psql -X -v ON_ERROR_STOP=1 -d incompatible -c \
        "CREATE SCHEMA IF NOT EXISTS pbs; CREATE TABLE IF NOT EXISTS pbs.info (pbs_schema_version text);
         TRUNCATE pbs.info; $change"
    reject_schema 'Unsupported PBS schema version'
done
echo 'PASS datastore compatibility matrix'
