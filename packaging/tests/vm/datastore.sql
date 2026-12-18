-- Release-lab compatibility check for the 23.06.06 / 26.12.01 matrix.
-- Run through psql -X with ON_ERROR_STOP before an RPM transaction.
BEGIN READ ONLY;
SET LOCAL search_path = pg_catalog;
DO $gate$
DECLARE
    engine integer := current_setting('server_version_num')::integer;
    rows_found bigint;
    schema_version text;
BEGIN
    IF engine <> 100023 THEN
        RAISE EXCEPTION 'Unsupported PostgreSQL server_version_num %. Expected 100023', engine;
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
