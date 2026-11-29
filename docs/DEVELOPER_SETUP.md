# Developer setup

## Prerequisites

- Python 3.14
- Node.js 24 and npm
- Docker Desktop with Compose v2 for the packaged stack

## Backend

```bash
cd backend
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000
```

Local backend development defaults to SQLite at `backend/data/citizen-karen.db` so contributors can run without infrastructure. Set `DATABASE_URL` to use another SQLAlchemy database URL. API documentation is at <http://localhost:8000/api/docs>.

## Frontend

```bash
cd frontend
npm ci
npm run dev
```

Open <http://localhost:5173>. Vite proxies API calls to <http://localhost:8000>.

## Complete Docker stack

```bash
docker compose -f infra/docker-compose.yml up --build
```

The packaged app is at <http://localhost:8080>. Compose uses Alembic-managed Postgres as its source of truth, Redis and Celery for background work, and the network mock FCC connector. Named volumes preserve Postgres, Redis, Prometheus, and Grafana state.

## Database migrations

Use one migration process per database. The single-backend Compose demo already runs `alembic upgrade head` before Uvicorn. For shared deployments, serialize releases, run one migration job with the release image and the shared configuration, and wait for a successful exit before starting API replicas, workers, or seed commands. When scaling the Compose image, override its default command on API replicas to start Uvicorn directly. The standalone backend image starts Uvicorn directly by default.

From `backend/`, run `python -m alembic upgrade head`, then `python -m alembic current --check-heads` and `python -m alembic check`. These confirm the database revision and compare the migrated schema with the models. In staging and production, `/health/ready` requires the release's single Alembic head and readable application tables and columns. Local and test startup can still initialize disposable databases.

**Rollback.** The current downgrade to `base` drops complaints, events, and evidence. Exercise downgrades only on disposable databases. Before a shared migration, stop writers and verify a full backup by restoring it into a separate database and comparing the data. To roll back, restore that backup into a fresh database, verify it, and point the matching previous application release to the restored database. If writes have resumed, reconcile them against the backup before switching traffic.

### Adopt an unversioned rc.3 PostgreSQL database

An rc.3 API started directly could create all three application tables without an Alembic version. Its schema has a unique tracking index but lacks the migration's separate unique constraint and database default for `retry_count`. Stamping it would record a revision without applying those definitions. Keep the source intact and import its rows into a newly migrated database.

Run the following Bash blocks together from `backend/`. Stop all API, worker, seed, and other writers through cutover. These commands assume the stock rc.3 tables in `public`, the same PostgreSQL cluster for all three databases, and the same owner and access policy on the target. Supply the release's validated configuration and the PostgreSQL client variables `PGHOST`, `PGPORT`, `PGUSER`, and `PGSSLMODE`. Use a passfile for authentication. The example uses a DNS hostname and simple database names. Choose two unused database names and an access-controlled, encrypted backup directory outside the repository.

```bash
set -euo pipefail
umask 077
source_db=citizen_karen
restore_db=citizen_karen_rc3_rehearsal
target_db=citizen_karen_migrated
backup_dir=$(mktemp -d "${BACKUP_ROOT:?set BACKUP_ROOT}/rc3.XXXXXXXX")
sql() { psql -X -v ON_ERROR_STOP=1 -At -d "$1" -c "$2"; }
counts() {
  sql "$1" 'SELECT count(*), count(DISTINCT tracking_id),
      (SELECT count(*) FROM public.events), (SELECT count(*) FROM public.evidence)
      FROM public.complaints'
}

# Expect only the three rc.3 public tables and one non-null, unique ID per complaint.
test "$(sql "$source_db" "SELECT string_agg(tablename, ',' ORDER BY tablename)
  FROM pg_tables WHERE schemaname='public'")" = "complaints,events,evidence"
test "$(sql "$source_db" 'SELECT count(*) = count(DISTINCT tracking_id)
  FROM public.complaints')" = t
source_counts=$(counts "$source_db")
pg_dump --format=custom --file="$backup_dir/full.dump" "$source_db"
createdb --template=template0 "$restore_db"
pg_restore --single-transaction --exit-on-error --dbname="$restore_db" "$backup_dir/full.dump"
test "$(counts "$restore_db")" = "$source_counts"
```

Create the empty target and migrate it. Export only the three application tables and the event ID sequence from the verified restore. The import runs in one transaction with the target's foreign keys and uniqueness rules active.

```bash
createdb --template=template0 "$target_db"
export DATABASE_URL="postgresql+psycopg://${PGHOST:?}:${PGPORT:?}/${target_db}?sslmode=${PGSSLMODE:?}"
python -m alembic upgrade head
pg_dump --format=custom --data-only --strict-names \
  --table=public.complaints --table=public.events --table=public.evidence \
  --table=public.events_id_seq --file="$backup_dir/rows.dump" "$restore_db"
pg_restore --single-transaction --exit-on-error --dbname="$target_db" "$backup_dir/rows.dump"

test "$(counts "$target_db")" = "$source_counts"
seq_query='SELECT last_value, is_called FROM public.events_id_seq'
test "$(sql "$target_db" "$seq_query")" = "$(sql "$restore_db" "$seq_query")"
test "$(sql "$target_db" 'SELECT last_value + is_called::int >
  COALESCE((SELECT max(id) FROM public.events), 0) FROM public.events_id_seq')" = t
python -m alembic current --check-heads
python -m alembic check
```

Verify the application role's grants, point every service at the target, and confirm `/health/ready` returns HTTP 200 before allowing writes. Keep the original database and the verified backup through the rollback window. For a failed import, provision another fresh target and repeat from the verified restore. PostgreSQL documents the [archive export](https://www.postgresql.org/docs/current/app-pgdump.html) and [restore options](https://www.postgresql.org/docs/current/app-pgrestore.html). The [archived SQL files](archive/README.md) describe an earlier schema.

## Environment

| Variable | Default | Purpose |
| --- | --- | --- |
| `APP_ENV` | `local` | Runtime safety profile: `local`, `test`, `staging`, or `production` |
| `DATABASE_URL` | local SQLite URL | SQLAlchemy database URL; Compose supplies Postgres |
| `CORS_ORIGINS` | local Vite origins | Comma-separated browser origins |
| `FCC_CONNECTOR_MODE` | `simulate` | `simulate` or `network` |
| `FCC_API_URL` | local mock endpoint | Endpoint used in network mode |
| `FCC_APPROVED_ENDPOINTS` | empty | Exact comma-separated HTTPS FCC endpoints allowed in staging/production; a listed non-default port is explicitly allowed |
| `REDIS_URL` | local Redis URL | Celery broker and result backend |
| `INSECURE_INTERNAL_HOSTS` | empty | Exact hosts allowed to use cleartext Redis, OTLP, FCC, or PostgreSQL transport in staging/production; no host is trusted implicitly |
| `DEMO_MODE` | `true` in Compose | Enables synthetic demo identities and seeded walkthroughs |

Never put production complaint data or credentials in `.env` files checked into Git.

Generate shared-environment JWT secrets with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Validation requires URL-safe base64 that decodes to at least 32 bytes, at least 16 distinct encoded characters, at least 4 bits of Shannon entropy per encoded character, no periodic or repeated-substring pattern, and no common demo or placeholder markers. These checks are format and quality guards, not proof that a secret was generated randomly; use the documented generator rather than constructing a token manually. Production CORS values must be canonical HTTPS origins such as `https://app.example.com` with no wildcard, path, credentials, query, or fragment. `FCC_API_URL` must exactly match an entry in `FCC_APPROVED_ENDPOINTS`; an explicit matching entry is also how a non-default HTTPS port is authorized. IP literals in loopback, private, and link-local ranges are always rejected.

In staging and production, external Redis uses `rediss://`, external OTLP uses `https://`, and external PostgreSQL uses `sslmode=require` or `sslmode=verify-full`. Cleartext transport is permitted only when the exact destination host appears in `INSECURE_INTERNAL_HOSTS`; short Docker service names are not trusted automatically. The Compose demo explicitly lists its controlled internal service names. SQLite is local/test-only.

## Quality commands

```bash
cd backend
python -m ruff check .
python -m ruff format --check .
python -m mypy app --ignore-missing-imports
python -m pytest --cov=app --cov-fail-under=90

cd ../frontend
npm run lint
npm test
npm run build
npm audit --audit-level=high
```

From the repository root:

```bash
python -m pip install -r requirements-docs.txt
python -m mkdocs build --strict
docker compose -f infra/docker-compose.yml config --quiet
```

## Agency integrations

FCC can route to the repository-owned network mock. Every other registered plugin is an explicit local simulation. Add a real connector only after completing the legal-risk, consent, data-minimization, failure-mode, accessibility, and test review in the [agency plugin guide](AGENCY_PLUGIN_GUIDE.md).
