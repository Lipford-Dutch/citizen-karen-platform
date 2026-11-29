-- Supply source_db, independently verified system_id, hostaddr, port and new_db as psql variables.
-- A creation collision aborts before any privileges or settings can change.
\set ON_ERROR_STOP on
SET search_path = pg_catalog;
SELECT current_database() = :'source_db' AND system_identifier::text = :'system_id'
       AND inet_server_addr() = :'hostaddr'::inet AND inet_server_port() = :'port'::integer
       AND NOT pg_is_in_recovery() AND current_setting('transaction_read_only') = 'off'
       AND (SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid())
       AS expected_source FROM pg_control_system()
\gset
\if :expected_source
\else
DO $$ BEGIN RAISE EXCEPTION 'Unexpected source database, cluster, TLS connection or primary'; END $$;
\endif

DO $$
DECLARE
    source pg_database%ROWTYPE;
BEGIN
    SELECT * INTO STRICT source FROM pg_database WHERE datname = current_database();
    IF pg_get_userbyid(source.datdba) = 'none' THEN
        RAISE EXCEPTION 'The stock procedure does not support a source owner named none';
    END IF;
    IF NOT pg_has_role(current_user, source.datdba, 'SET') OR EXISTS (
        SELECT FROM aclexplode(coalesce(source.datacl, acldefault('d', source.datdba)))
        WHERE grantor <> source.datdba
    ) THEN
        RAISE EXCEPTION 'Provisioning requires owner-issued database grants and SET ROLE to the source owner';
    END IF;
END $$;
SELECT format('CREATE DATABASE %I TEMPLATE template0 OWNER %I ENCODING %L
               TABLESPACE %I LC_COLLATE %L LC_CTYPE %L LOCALE_PROVIDER %s %s %s
               CONNECTION LIMIT %s ALLOW_CONNECTIONS false',
              :'new_db', pg_get_userbyid(d.datdba), pg_encoding_to_char(d.encoding),
              t.spcname, d.datcollate, d.datctype,
              CASE d.datlocprovider WHEN 'b' THEN 'builtin' WHEN 'i' THEN 'icu' ELSE 'libc' END,
              CASE d.datlocprovider WHEN 'b' THEN format('BUILTIN_LOCALE %L', d.datlocale)
                                   WHEN 'i' THEN format('ICU_LOCALE %L', d.datlocale) ELSE '' END,
              CASE WHEN d.daticurules IS NOT NULL THEN format('ICU_RULES %L', d.daticurules)
                   ELSE '' END, d.datconnlimit)
FROM pg_database d JOIN pg_tablespace t ON t.oid = d.dattablespace
WHERE d.datname = current_database()
\gexec

BEGIN;
SELECT format('SET LOCAL ROLE %I', pg_get_userbyid(datdba))
FROM pg_database WHERE datname = current_database()
\gexec
DO $$ BEGIN
    IF current_user <> (SELECT pg_get_userbyid(datdba)
                        FROM pg_database WHERE datname = current_database()) THEN
        RAISE EXCEPTION 'Effective database owner role was not assumed';
    END IF;
END $$;
REVOKE ALL ON DATABASE :"new_db" FROM PUBLIC;
SELECT format('REVOKE ALL ON DATABASE %I FROM %I', :'new_db', pg_get_userbyid(datdba))
FROM pg_database WHERE datname = current_database()
\gexec
SELECT format('GRANT %s ON DATABASE %I TO %s %s', a.privilege_type, :'new_db',
              CASE WHEN a.grantee = 0 THEN 'PUBLIC'
                   ELSE quote_ident(pg_get_userbyid(a.grantee)) END,
              CASE WHEN a.is_grantable THEN 'WITH GRANT OPTION' ELSE '' END)
FROM pg_database d, aclexplode(coalesce(d.datacl, acldefault('d', d.datdba))) a
WHERE d.datname = current_database()
\gexec

-- Compare normalized grants, including their lineage, before opening the database.
WITH grants AS (
    SELECT d.datname, a.*
    FROM pg_database d, aclexplode(coalesce(d.datacl, acldefault('d', d.datdba))) a
    WHERE d.datname IN (current_database(), :'new_db')
)
SELECT NOT EXISTS (
    SELECT FROM grants GROUP BY grantor, grantee, privilege_type, is_grantable
    HAVING count(DISTINCT datname) <> 2
) AS same_acl
\gset
\if :same_acl
\else
DO $$ BEGIN RAISE EXCEPTION 'Database ACL differs from the source'; END $$;
\endif
COMMIT;

-- FROM CURRENT preserves list-valued settings such as search_path. Scope each
-- setting to its own transaction so it cannot change how later commands run.
SELECT format('BEGIN;
               DO %L; %s SET %I FROM CURRENT; COMMIT',
              format('BEGIN PERFORM pg_catalog.set_config(%L, %L, true); END',
                     split_part(entry, '=', 1), substr(entry, strpos(entry, '=') + 1)),
              CASE WHEN s.setrole = 0 THEN format('ALTER DATABASE %I', :'new_db')
                   ELSE format('ALTER ROLE %I IN DATABASE %I', pg_get_userbyid(s.setrole), :'new_db') END,
              split_part(entry, '=', 1))
FROM pg_db_role_setting s CROSS JOIN LATERAL unnest(s.setconfig) entry
WHERE s.setdatabase = (SELECT oid FROM pg_database WHERE datname = current_database())
\gexec
ALTER DATABASE :"new_db" ALLOW_CONNECTIONS true;
