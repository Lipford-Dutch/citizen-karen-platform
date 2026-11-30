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
docker compose -f infra/docker-compose.yml --profile dev up --build
```

The packaged app is at <http://localhost:8080>. Every development port binds to loopback. The available overrides are `FRONTEND_PORT`, `API_PORT`, `POSTGRES_PORT`, `REDIS_PORT`, `MOCK_FCC_PORT`, `PROMETHEUS_PORT`, `GRAFANA_PORT`, `MAILHOG_SMTP_PORT`, `MAILHOG_UI_PORT`, `OTEL_GRPC_PORT`, and `OTEL_HTTP_PORT`; each defaults to its container port. Compose uses Alembic-managed Postgres as its source of truth, Redis and Celery for background work, and the network mock FCC connector. Named volumes preserve Postgres, Redis, Prometheus, and Grafana state.

### Shared-host Compose override

Copy `infra/.env.prod.example` to a secret-managed location outside the repository, replace every placeholder, and reference only application images promoted by immutable lowercase `@sha256:` digest. Validate before starting. The preflight applies shell-environment overrides to the image variables, matching Compose precedence, so an unsafe exported value cannot bypass the env-file check:

```bash
python infra/validate_prod_env.py /secure/path/citizen-karen.env
docker compose --env-file /secure/path/citizen-karen.env \
  -f infra/docker-compose.yml -f infra/docker-compose.prod.yml \
  --profile shared-host config --quiet
docker compose --env-file /secure/path/citizen-karen.env \
  -f infra/docker-compose.yml -f infra/docker-compose.prod.yml \
  --profile shared-host up -d
```

The override publishes only the frontend on `127.0.0.1` for an existing host reverse proxy; its `/api` route proxies to the internal backend. PostgreSQL, Redis, Prometheus, Grafana, OpenTelemetry and SMTP have no host ports. The application SMTP client does not implement TLS or authentication, so `SMTP_HOST` must resolve to an internal trusted relay or sidecar on port 25 that handles any upstream TLS and authentication. MailHog and mock FCC are disabled unless their explicit diagnostic profiles are requested. Before enabling mock FCC, set its digest-pinned image and run the preflight with `--include-mock`.

All shared-host containers use read-only root filesystems, `no-new-privileges`, bounded CPU/memory and writable tmpfs mounts only where required. Application and observability containers drop all Linux capabilities. PostgreSQL and Redis also drop all capabilities, then add only `CHOWN`, `DAC_OVERRIDE`, `FOWNER`, `SETGID`, and `SETUID` so their official entrypoints can initialise a clean named volume and change to their unprivileged runtime users.

The alpha exit gate requires digest-pinned application images and the preflight enforces that contract. The Compose-managed Postgres, Redis, Prometheus, Grafana, MailHog and OpenTelemetry images remain version-tagged infrastructure dependencies in this PR. Update them only through a reviewed dependency change that verifies upstream manifests, exercises clean-volume startup, and scans the resolved images; moving those vendor references to immutable digests remains a post-alpha supply-chain improvement.

### Hardened images

Build from the repository root. The packaged API runs Alembic before starting Uvicorn. The standalone backend build starts Uvicorn directly.

```bash
revision=$(git rev-parse HEAD)
docker build --build-arg VCS_REF="$revision" -f infra/Dockerfile.backend -t ck-api:local .
docker build --build-arg VCS_REF="$revision" -t ck-web:local frontend
docker build --build-arg VCS_REF="$revision" -t ck-api-standalone:local backend
docker build --build-arg VCS_REF="$revision" -f infra/Dockerfile.mock-fcc -t ck-mock-fcc:local .
```

All four images run as UID/GID `10001:10001`. Mount `/tmp` for temporary files on a read-only root filesystem. Nginx keeps its PID and buffers there. The API needs a writable `/app/data` for local SQLite. Celery Beat uses the same directory for its schedule. A PostgreSQL-backed API needs no writable data directory. Use a volume owned by `10001:10001` when this state must survive container replacement.

To exercise the packaged API and frontend with disposable synthetic data, run the following in Bash on a Linux Docker engine. Each run creates its own network and publishes no host ports.

```bash
net=$(docker network create "ck-image-check-$$")
flags=(--network "$net" --read-only --cap-drop=ALL --security-opt=no-new-privileges:true
       --tmpfs /tmp:rw,nosuid,nodev,noexec,size=32m,mode=1777)
api=$(docker run -d "${flags[@]}" --network-alias backend \
  --tmpfs /app/data:rw,nosuid,nodev,noexec,size=16m,uid=10001,gid=10001,mode=0750 \
  ck-api:local)
web=$(docker run -d "${flags[@]}" ck-web:local)
```

After startup, check API readiness, the frontend liveness route, and the proxied OpenAPI document. Each container must accept writes to its temporary mount, reject writes to its application directory and shut down within the stop timeout. The API should log completion of application shutdown. Nginx should log workers gracefully shutting down.

```bash
docker exec "$web" wget -qO- http://backend:8000/health/ready
docker exec "$web" wget -qO- http://127.0.0.1:8080/healthz
docker exec "$web" wget -qO /dev/null http://127.0.0.1:8080/api/openapi.json
docker exec "$web" sh -ec 'test "$(id -u):$(id -g)" = 10001:10001 && touch /tmp/probe && ! touch /srv/citizen-karen/probe'
docker exec "$api" sh -ec 'test "$(id -u):$(id -g)" = 10001:10001 && touch /app/data/probe && ! touch /app/probe'
docker inspect -f '{{.HostConfig.ReadonlyRootfs}} {{.HostConfig.CapDrop}} {{.HostConfig.SecurityOpt}}' "$web" "$api"
docker stop --signal TERM --timeout 15 "$web" "$api"
docker logs "$web"
docker logs "$api"
docker inspect -f '{{.State.ExitCode}} {{.State.OOMKilled}}' "$web" "$api"
docker rm "$web" "$api"
docker network rm "$net"
```

The Python runtime uses the official Python 3.14 image on Alpine 3.24. Keep Python base overrides compatible with Alpine's BusyBox account commands. The frontend uses the official Nginx Alpine slim runtime, which includes the features used by the site and API proxy.

The Python, Node and Nginx build inputs use multi-platform manifest digests. For an update, run `docker buildx imagetools inspect <repository>:<tag>`, verify the target architecture, and use the top-level digest in the affected Dockerfiles. The build arguments `PYTHON_BASE_IMAGE`, `NODE_BASE_IMAGE` and `NGINX_BASE_IMAGE` accept complete `repository:tag@sha256:…` references. Rebuild and scan the resulting runtime images after changing a base or dependency. For example, `trivy image --severity HIGH,CRITICAL --exit-code 1 ck-api:local` scans the packaged API. Repeat for each shipped image. A release deployment should reference the published **application image** digest recorded after scanning. Base-image digests identify build inputs.

Python requirements pin direct dependencies. Pip resolves transitive versions at build time, so a later rebuild of the same commit can produce a different application image. Scan each new build and promote the same published digest through deployment environments. For rollback, redeploy the previously approved digest.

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
python -m unittest infra/test_validate_prod_env.py
docker compose -f infra/docker-compose.yml --profile dev config --quiet
python infra/validate_prod_env.py /secure/path/citizen-karen.env
docker compose --env-file /secure/path/citizen-karen.env -f infra/docker-compose.yml -f infra/docker-compose.prod.yml --profile shared-host config --quiet
```

## Agency integrations

FCC can route to the repository-owned network mock. Every other registered plugin is an explicit local simulation. Add a real connector only after completing the legal-risk, consent, data-minimization, failure-mode, accessibility, and test review in the [agency plugin guide](AGENCY_PLUGIN_GUIDE.md).
