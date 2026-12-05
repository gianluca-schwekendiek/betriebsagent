#!/bin/sh
# Second part of a restore (decision 0043), in the pgvector image after db-bootstrap: the dumps
# back into their databases, as the superuser, with owners and rights as they were dumped. Only
# into empty databases: a newer schema would make pg_restore stop halfway.
set -eu
PGPASSWORD=$(cat /run/secrets/postgres_password)
export PGPASSWORD PGHOST=postgres PGUSER=postgres

if [ -n "$(psql -d business_agent -Atc "SELECT 1 FROM pg_namespace WHERE nspname = 'auth'")" ]; then
  echo "not a fresh environment: business_agent has tables already (docs/OPERATIONS.md)" >&2
  exit 2
fi
source=/backup/staging/databases
for db in business_agent business_agent_dbos n8n mocks; do
  pg_restore --exit-on-error --clean --if-exists --dbname="$db" "$source/$db.dump"
done
echo "databases restored"
