#!/usr/bin/env bash
set -Eeuo pipefail
[[ $(systemd-detect-virt --vm) == qemu && $(ls /sys/class/net) == lo && -f /run/openpbs-disposable-vm ]]
[[ $(hostname -s) == pbs-lab && -f /root/seed.id ]]
data=/var/spool/pbs/datastore
[[ ! -e $data/postmaster.pid && ! -L $data ]]
if [[ $(cat "$data/PG_VERSION") != 10 ]]; then
    echo 'Unsupported datastore directory. This release lab requires PostgreSQL major version 10.' >&2
    exit 1
fi
if pgrep -x pbs_server.bin; then exit 1; fi
sock=$(mktemp -d /var/lib/pgsql/labdb.XXXXXXXX)
case ${1:-} in
    preflight|seed|inspect) databases=pbs_datastore ;;
    logical) databases=pbs_datastore,labrestore ;;
    *) exit 2 ;;
esac
echo "local $databases postgres peer" >"$sock/peer"
chown -R postgres:postgres "$sock"
restorecon -RF "$sock"
chcon -R -t postgresql_db_t "$data"
cd /tmp
pg() { runuser -u postgres -- pg_ctl -D "$data" -w "$@"; }
sql() { runuser -u postgres -- psql -X -v ON_ERROR_STOP=1 -h "$sock" -p 55432 -d pbs_datastore "$@"; }
pg -o "-c listen_addresses='' -c unix_socket_directories=$sock -c hba_file=$sock/peer -p 55432" -l "$sock/log" start || { cat "$sock/log"; exit 1; }
trap 'pg -m fast stop' EXIT
sql -f - </lab/datastore.sql
if [[ $1 == preflight ]]; then exit 0; fi
sql -c "SELECT nd_name, nd_state, nd_state & 1 AS admin_offline FROM pbs.node"
if [[ $1 == seed ]]; then
    [[ $(sql -Atc "SELECT nd_state & 1 FROM pbs.node WHERE nd_name='pbs-lab'") == 1 ]]
    sql -v job="$(cat /root/seed.id)" -f - </lab/history.sql
fi
sql -c "SELECT ji_state,ji_substate,count(*),count(distinct attributes->'history_timestamp') AS timestamps FROM pbs.job GROUP BY 1,2 ORDER BY 1,2"
sql -c "SELECT ji_jobid,attributes->'Job_Name',attributes->'history_timestamp' FROM pbs.job WHERE split_part(ji_jobid,'.',1) in ('1000001','1000365','1220001') ORDER BY 1"
signature=$(sql -Atc "SELECT count(*),md5(string_agg(ji_jobid,',' ORDER BY ji_jobid)) FROM pbs.job WHERE ji_state=9 AND ji_jobid ~ '^1[0-9]{6}[.]'")
echo "$signature"
[[ $signature == '220001|89ea0173aa45c22c14b89c77b955f4b3' ]]
if [[ $1 == logical ]]; then
    # Use a new database. Never overwrite a source database or a prior restore.
    date -u
    conn=(-h "$sock" -p 55432)
    runuser -u postgres -- pg_dump "${conn[@]}" -Fc -Z0 -f "$sock/history.dump" pbs_datastore
    sha256sum "$sock/history.dump"
    sql -c 'CREATE DATABASE labrestore TEMPLATE template0'
    runuser -u postgres -- pg_restore "${conn[@]}" --exit-on-error -d labrestore "$sock/history.dump"
    for database in pbs_datastore labrestore; do
        query() { runuser -u postgres -- psql "${conn[@]}" -X -v ON_ERROR_STOP=1 -qAt -d "$database" -c "$1"; }
        echo "$database"
        runuser -u postgres -- psql "${conn[@]}" -X -v ON_ERROR_STOP=1 -d "$database" -f - </lab/datastore.sql
        query 'SELECT count(*) FROM pbs.job'
        query 'SELECT nd_name, nd_state FROM pbs.node'
        query 'SELECT pbs_schema_version FROM pbs.info'
        query 'COPY (SELECT * FROM pbs.job ORDER BY ji_jobid COLLATE "C") TO STDOUT' |
            sha256sum > "$sock/$database.sha256"
        cat "$sock/$database.sha256"
    done
    diff -u "$sock/pbs_datastore.sha256" "$sock/labrestore.sha256"
    date -u
    echo 'PASS logical restore'
fi
