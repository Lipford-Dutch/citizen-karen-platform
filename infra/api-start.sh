#!/bin/sh
# Alembic runs as a child until the database is ready for Uvicorn.
migration_pid=
stop_status=0
stop_migration() {
  stop_status=$1
  if [ -n "$migration_pid" ]; then
    trap '' TERM INT
    # POSIX shells start background commands with INT ignored.
    kill -TERM "$migration_pid" 2>/dev/null || :
    wait "$migration_pid" 2>/dev/null
    exit "$stop_status"
  fi
}
trap 'stop_migration 143' TERM
trap 'stop_migration 130' INT

alembic upgrade head &
migration_pid=$!
if [ "$stop_status" -ne 0 ]; then
  stop_migration "$stop_status"
fi
wait "$migration_pid" || exit $?
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
