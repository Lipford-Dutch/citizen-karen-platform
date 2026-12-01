# Phase 2 Exit-Gate Verification

**Date:** 2026-11-29  
**Target:** hardened local/self-host alpha on `hamlet-server` (`10.168.1.215`)  
**Scope boundary:** simulated agency connectors and synthetic data only; cloud IaC, real identity, durable workflows, and real agency integrations remain later-phase work.

## Gate status

| Gate | Status | Evidence |
| --- | --- | --- |
| Fail-closed shared configuration | Pass | Production rejects demo mode, fallback secrets, wildcard/non-HTTPS CORS, and `mock-fcc`; unit coverage is in `backend/tests/test_config.py`. |
| Alembic schema authority | Pass | One-shot `migrate` service completed with exit code 0 on clean PostgreSQL; backend waited for `service_completed_successfully`. Runtime schema creation is restricted to local/test. |
| Backend regression | Pass | Ruff check and format passed; 101 tests passed and four service-gated tests skipped in the local unit run. The two PostgreSQL/Redis service tests then passed against the isolated Compose stack. |
| Frontend regression | Pass | ESLint passed, seven Vitest tests passed, and the Vite production build completed. |
| Full-stack synthetic flow | Pass | Playwright completed demo login, submit, track, retry, evidence upload, and delete through the real frontend/backend/PostgreSQL/Redis stack. |
| Hardened runtime | Pass | Backend/worker ran as `10001:10001`, frontend as `nginx`, and mock FCC as `appuser`; all used read-only root filesystems, `cap_drop: [ALL]`, and `no-new-privileges:true`. |
| Shared-host exposure | Pass | Only frontend published a port, bound to `127.0.0.1:28180`; API, PostgreSQL, Redis, mock FCC, and MailHog remained internal. |
| Clean lifecycle | Pass | Both verification projects used isolated names and volumes and were removed after testing. No existing Hamlet volumes were modified. |
| Dependency and image security gates | Pending PR CI | PR dependency gates are green. The final combined PR must pass `pip-audit`, `npm audit --audit-level=high`, Gitleaks, CodeQL, Trivy high/critical scans, and SBOM generation before merge. |

## Defects found and corrected during the gate

1. The non-root frontend could not write `/run/nginx.pid`. `frontend/Dockerfile` now rewrites the NGINX PID location to writable `/tmp/nginx.pid`.
2. Inline production `tmpfs` entries containing commas were split into invalid mounts. `infra/docker-compose.prod.yml` now quotes each complete mount specification.
3. The synthetic browser fixture used the reserved `example.test` email domain, which `EmailStr` correctly rejected. The fixture now uses `integration@example.com`.
4. Production-style verification initially supplied an HTTP CORS origin. Fail-closed validation rejected it as designed; the successful gate used an HTTPS origin.

## Commands used

```powershell
python -m ruff check app tests
python -m ruff format --check app tests
python -m pytest -q
npm ci
npm run lint
npm test -- --run
npm run build

docker --host ssh://willyd61@10.168.1.215 compose \
  -p ckp2verify20261129 -f infra/docker-compose.yml \
  up -d --build --wait frontend worker mailhog

$env:TEST_DATABASE_URL='postgresql+psycopg://citizen_karen:***@127.0.0.1:35432/citizen_karen'
$env:TEST_REDIS_URL='redis://127.0.0.1:36379/0'
python -m pytest -q tests/test_service_integration.py

$env:E2E_BASE_URL='http://127.0.0.1:38080'
$env:E2E_FULL_STACK='1'
npx playwright test e2e/full-stack.spec.ts --reporter=line
```

## Final merge condition

Phase 2 is eligible to close only after PRs are landed in dependency order and the final combined head is green in GitHub Actions. A failing dependency, secret, SAST, image, integration, or SBOM gate blocks merge; it is not an approved exception.
