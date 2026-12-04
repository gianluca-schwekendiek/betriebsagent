#!/bin/sh
# Second part of a restore (decision 0043), in the pgvector image after db-bootstrap: the dumps
# back into their databases, as the superuser, with owners and rights as they were dumped.
set -eu
PGPASSWORD=$(cat /run/secrets/postgres_password)
export PGPASSWORD PGHOST=postgres PGUSER=postgres

source=/backup/staging/databases
for db in business_agent business_agent_dbos n8n mocks; do
  pg_restore --exit-on-error --clean --if-exists --dbname="$db" "$source/$db.dump"
done
echo "databases restored"
