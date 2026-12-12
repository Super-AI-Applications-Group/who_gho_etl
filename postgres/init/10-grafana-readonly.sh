#!/bin/sh
# Creates the read-only role that Grafana uses. Runs once, when the database
# volume is first created. For an existing volume, run it by hand:
#   docker compose exec postgres sh /docker-entrypoint-initdb.d/10-grafana-readonly.sh
# It is safe to run again: it creates the role only when it is missing.
set -eu

: "${GRAFANA_DB_USER:?GRAFANA_DB_USER is not set}"
: "${GRAFANA_DB_PASSWORD:?GRAFANA_DB_PASSWORD is not set}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v role="$GRAFANA_DB_USER" -v pw="$GRAFANA_DB_PASSWORD" -v db="$POSTGRES_DB" <<'SQL'
SELECT NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'role') AS create_role \gset
\if :create_role
    CREATE ROLE :"role" LOGIN PASSWORD :'pw';
\else
    ALTER ROLE :"role" LOGIN PASSWORD :'pw';
\endif
-- Reads only, enforced by the role itself.
ALTER ROLE :"role" SET default_transaction_read_only = on;
GRANT CONNECT ON DATABASE :"db" TO :"role";
GRANT USAGE ON SCHEMA public TO :"role";
GRANT SELECT ON ALL TABLES IN SCHEMA public TO :"role";
-- Tables the ETL creates later get SELECT too. This applies to objects created
-- by POSTGRES_USER, which is the role the ETL connects as.
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO :"role";
SQL
