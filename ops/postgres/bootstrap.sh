#!/bin/sh
# Idempotent database bootstrap with the superuser; runs on every "docker compose up".
set -eu
PGPASSWORD=$(cat "$SECRETS_DIR/postgres_password")
export PGPASSWORD
app_password=$(cat "$SECRETS_DIR/app_db_password")
app_owner_password=$(cat "$OWNER_SECRETS_DIR/app_owner_db_password")
n8n_password=$(cat "$SECRETS_DIR/n8n_db_password")
mocks_password=$(cat "$SECRETS_DIR/mocks_db_password")
reader_password=$(cat "$SECRETS_DIR/reader_db_password")

# Wait for TCP connections (the health check may turn green early on a fresh volume).
i=0
until psql -d postgres -Atc 'SELECT 1' >/dev/null 2>&1; do
  i=$((i + 1))
  if [ "$i" -ge 30 ]; then
    echo "postgres not reachable" >&2
    exit 1
  fi
  sleep 1
done

psql -v ON_ERROR_STOP=1 -v app_password="$app_password" -v n8n_password="$n8n_password" \
  -v mocks_password="$mocks_password" -v app_owner_password="$app_owner_password" \
  -v reader_password="$reader_password" -d postgres -f /ops/bootstrap.sql
for db in business_agent business_agent_test business_agent_dbos business_agent_dbos_test; do
  # Schemas and tables from before milestone 9 belonged to app; afterwards app owns nothing.
  psql -v ON_ERROR_STOP=1 -d "$db" -c 'REASSIGN OWNED BY app TO app_owner;'
done
for db in business_agent business_agent_test; do
  # pgvector is not a trusted extension: creating it needs the superuser.
  psql -v ON_ERROR_STOP=1 -d "$db" -c 'CREATE EXTENSION IF NOT EXISTS vector;'
done
for db in business_agent_dbos business_agent_dbos_test; do
  # The read-only role (decision 0066) reads DBOS's schema once migrate-workflows has made it;
  # the schema of the application gets its grants from migration 0034.
  psql -v ON_ERROR_STOP=1 -d "$db" -c "DO \$\$ BEGIN
    IF EXISTS (SELECT FROM pg_namespace WHERE nspname = 'dbos') THEN
      GRANT USAGE ON SCHEMA dbos TO reader;
      GRANT SELECT ON ALL TABLES IN SCHEMA dbos TO reader;
      ALTER DEFAULT PRIVILEGES FOR ROLE app_owner IN SCHEMA dbos GRANT SELECT ON TABLES TO reader;
    END IF;
  END \$\$;"
done
echo "database bootstrap done"
