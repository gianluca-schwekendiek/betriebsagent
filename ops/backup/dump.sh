#!/bin/sh
# Dumps of the databases for the backup (decision 0043), one file per database, as the superuser.
# Runs in the pgvector image, so pg_dump matches the server. The dumps follow one another, so the
# order matters: DBOS before the app, so that DBOS is at most behind the app, as after a crash, and
# repeats steps that are safe to repeat; the other way round, DBOS could wait for rows that are
# missing. n8n and the mock systems last: an action whose result the app lacks goes to
# clarification after the restore (restore-approvals).
set -eu
PGPASSWORD=$(cat /run/secrets/postgres_password)
export PGPASSWORD PGHOST=postgres PGUSER=postgres

target=/backup/staging/databases
rm -rf "$target"
mkdir -p "$target"
for db in business_agent_dbos business_agent n8n mocks; do
  pg_dump --format=custom --file="$target/$db.dump" "$db"
done
echo "database dumps done"
