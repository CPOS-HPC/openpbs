-- Disposable, stopped lab server only. No changes to schema or PBS code.
\set ON_ERROR_STOP on
BEGIN;
LOCK TABLE pbs.job IN EXCLUSIVE MODE;
CREATE TEMP TABLE fixture (nrows integer NOT NULL CHECK (nrows IN (220001, 250001)));
INSERT INTO fixture VALUES (:'history_count');
CREATE TEMP TABLE prototype AS
  SELECT * FROM pbs.job WHERE ji_jobid = :'job' AND ji_state = 9
    AND ji_substate = 92 AND ji_exitstat = 0 AND ji_queue = 'lab';
DO $$
BEGIN
  IF (SELECT count(*) FROM prototype) <> 1 OR
     (SELECT count(*) FROM pbs.job) > 100 OR
     (SELECT pbs_schema_version FROM pbs.info) <> '1.5.0' THEN
    RAISE EXCEPTION 'Unexpected seed or nonempty lab';
  END IF;
END $$;
SELECT ji_jobid, ji_state, ji_substate, ji_exitstat, akeys(attributes) FROM prototype;
-- Preserve the flags prefix of PBS hstore values, shift actual timestamps
-- together, and keep the full range inside the 365-day retention window.
CREATE TEMP TABLE days AS
SELECT age, attributes || hstore(ARRAY(
  SELECT key FROM each(attributes)
  WHERE key IN ('ctime','mtime','qtime','etime','stime','obittime','history_timestamp','sample_starttime')
    AND value ~ '^[0-9]+\.[0-9]{10}$' ORDER BY key),
  ARRAY(SELECT split_part(value,'.',1)||'.'||(split_part(value,'.',2)::bigint-age*86400)::text
  FROM each(attributes)
  WHERE key IN ('ctime','mtime','qtime','etime','stime','obittime','history_timestamp','sample_starttime')
    AND value ~ '^[0-9]+\.[0-9]{10}$' ORDER BY key)) AS attrs
FROM prototype CROSS JOIN generate_series(0,364) age;
INSERT INTO pbs.job
SELECT (1000000+n)::text || substring(ji_jobid from '\..*$'),
 ji_state,ji_substate,ji_svrflags,ji_stime-age*86400,ji_queue,ji_destin,ji_un_type,
 ji_exitstat,ji_quetime,ji_rteretry,ji_fromsock,ji_fromaddr,ji_jid,ji_credtype,
 ji_qrank+n,ji_savetm-age*interval '1 day',ji_creattm-age*interval '1 day',
 attrs || hstore('Job_Name',split_part(attrs->'Job_Name','.',1)||'.hist'||n)
       || hstore('queue_rank',coalesce(nullif(split_part(attrs->'queue_rank','.',1),''),'1')||'.'||(ji_qrank+n))
FROM prototype CROSS JOIN generate_series(1,(SELECT nrows FROM fixture)) n JOIN days ON age=(n-1)%365;
DO $$
BEGIN
  IF (SELECT count(*) FROM pbs.job WHERE ji_state=9 AND ji_jobid ~ '^1[0-9]{6}\.') <> (SELECT nrows FROM fixture) OR
     (SELECT count(DISTINCT attributes->'history_timestamp') FROM pbs.job WHERE ji_state=9) < 365 THEN
    RAISE EXCEPTION 'Unexpected synthetic population';
  END IF;
END $$;
COMMIT;
ANALYZE pbs.job;
