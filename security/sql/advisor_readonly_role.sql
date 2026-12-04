-- The advisor path's database role (ADR 0008, least privilege): it can read and nothing else.
-- Run once as the owner of the schema, for example from the Postgres container's init scripts.
-- The password is set by the operator outside this file (ALTER ROLE ... PASSWORD), never here.
-- Point PA_ADVISOR_DATABASE_URL at this role; policy_advisor.security.readonly also marks
-- every session it opens read-only, as a second line behind these grants.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pa_advisor_ro') THEN
        CREATE ROLE pa_advisor_ro LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
    END IF;
END
$$;

REVOKE ALL ON SCHEMA public FROM pa_advisor_ro;
GRANT USAGE ON SCHEMA public TO pa_advisor_ro;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM pa_advisor_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO pa_advisor_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO pa_advisor_ro;
ALTER ROLE pa_advisor_ro SET default_transaction_read_only = on;
