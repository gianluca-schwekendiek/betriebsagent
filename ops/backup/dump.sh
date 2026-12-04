#!/bin/sh
# Dumps of the databases for the backup (decision 0043), one file per database, as the superuser.
# Runs in the pgvector image, so pg_dump matches the server. App and DBOS are dumped one after the
# other, not at one point in time; the restore clarifies what that leaves open (restore-db.sh).
set -eu
PGPASSWORD=$(cat /run/secrets/postgres_password)
export PGPASSWORD PGHOST=postgres PGUSER=postgres

target=/backup/staging/databases
rm -rf "$target"
mkdir -p "$target"
for db in business_agent business_agent_dbos n8n mocks; do
  pg_dump --format=custom --file="$target/$db.dump" "$db"
done
echo "database dumps done"
