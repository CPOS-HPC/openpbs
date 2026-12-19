-- Release-lab compatibility check for the 23.06.06 / 26.12.x matrix.
-- Run through psql -X with ON_ERROR_STOP before an RPM transaction.
BEGIN READ ONLY;
SET LOCAL search_path = pg_catalog;
-- The EL8 upgrade lab uses the original strict default. Native installation
-- tests explicitly supply their Rocky major version from the RPM database.
\if :{?rocky_major}
\else
    \set rocky_major 8
\endif
SET LOCAL openpbs.rocky_major = :'rocky_major';
DO $gate$
DECLARE
    rocky text := current_setting('openpbs.rocky_major');
    engine integer := current_setting('server_version_num')::integer;
    rows_found bigint;
    schema_version text;
BEGIN
    IF NOT ((rocky = '8' AND engine = 100023)
         OR (rocky = '9' AND engine / 10000 = 13)
         OR (rocky = '10' AND engine / 10000 = 16)) THEN
        RAISE EXCEPTION 'Unsupported PostgreSQL server_version_num % on Rocky %', engine, rocky;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'hstore') THEN
        RAISE EXCEPTION 'Missing hstore extension in PBS datastore';
    END IF;
    IF to_regclass('pbs.info') IS NULL THEN
        RAISE EXCEPTION 'Missing pbs.info in PBS datastore';
    END IF;
    SELECT count(*), min(pbs_schema_version) INTO rows_found, schema_version FROM pbs.info;
    IF rows_found <> 1 OR schema_version IS DISTINCT FROM '1.5.0' THEN
        RAISE EXCEPTION 'Unsupported PBS schema version % (% rows). Expected one 1.5.0 row',
            schema_version, rows_found;
    END IF;
    RAISE NOTICE 'Datastore gate passed. PostgreSQL %, PBS schema %, hstore present',
        engine, schema_version;
END
$gate$;
COMMIT;
