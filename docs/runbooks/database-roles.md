# Database roles

Two CIS PostgreSQL benchmark items, both reported in the Control Center's "needs attention" list when they are not met (`db-superuser`, `db-public-create`).

## What the app should connect as

A role that owns only the `quantfolio` database and is not a superuser. Check from the app server:

```sql
SELECT rolname, rolsuper FROM pg_roles WHERE rolname = current_user;
```

## Close the public schema

PostgreSQL 14 and older let every role create tables in `public`. From PostgreSQL 15 that is off by default.

```sql
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
```

## A read-only role for checks

Weekly prod checks and the research scripts only read. Give them their own role so a slip cannot write:

```sql
CREATE ROLE quantfolio_ro LOGIN PASSWORD '<generated>';
GRANT CONNECT ON DATABASE quantfolio TO quantfolio_ro;
GRANT USAGE ON SCHEMA public TO quantfolio_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO quantfolio_ro;
ALTER DEFAULT PRIVILEGES FOR ROLE quantfolio IN SCHEMA public GRANT SELECT ON TABLES TO quantfolio_ro;
ALTER ROLE quantfolio_ro SET default_transaction_read_only = on;
```

Keep the password out of the repository and out of logs. The role can read `api_keys`, whose values are encrypted, so treat its login like the app's own.
