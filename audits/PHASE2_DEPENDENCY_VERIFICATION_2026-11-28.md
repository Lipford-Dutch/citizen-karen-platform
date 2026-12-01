# Phase 2 dependency verification

Date: 2026-11-28. Base commit: `3b8dd47807ea27ee6a3a51beed7281e87f34b97d`.

Scope: reconcile the dependency manifests with Dependabot group PRs #97 and #98, apply the named transitive security fixes, and verify the result from clean Python and Node installations. Compatibility edits are limited to two backend API/tooling changes and one Vitest matcher declaration.

## Results

| Check | Command | Observed result |
| --- | --- | --- |
| Frontend clean install | `npm ci` | Pass; 279 packages installed, 0 vulnerabilities reported |
| Frontend lint | `npm run lint` | Pass |
| Frontend tests | `npm test` | 7 passed; 4.47 s |
| Frontend build | `npm run build` | Pass; Vite 8.3.8 and Rolldown 1.2.19 |
| Frontend advisory gate | `npm audit --audit-level=high` | Pass; 0 vulnerabilities |
| Browser smoke | `npm run test:e2e` | 2 passed; APIs remain mocked |
| Node 24 compatibility | Node 24.22.3: engine-strict dry-run, peer tree, lint, tests, build, e2e | Pass; optional peer omissions only |
| Backend lint | `python -m ruff check .` | Pass |
| Backend formatting | `python -m ruff format --check .` | Pass; 27 files |
| Backend types | `python -m mypy app --ignore-missing-imports` | Pass; 18 source files |
| Backend line coverage | `python -m pytest --cov=app --cov-fail-under=90 -q` | 34 passed; 94.42%; 1.74 s |
| Backend branch measurement | `python -m pytest --cov=app --cov-branch --cov-report=term-missing -q` | 34 passed; 80.39% branch coverage; 92.67% combined line/branch coverage; 5.71 s |
| SQLAlchemy telemetry | Execute `SELECT 1` through an instrumented SQLite engine | Pass on SQLAlchemy 2.0.58; two spans emitted (`connect`, `SELECT :memory:`) |
| OpenAPI semantic comparison | Compare `app.openapi()` with parsed `api/openapi.yaml` | Pass; unchanged |
| Compose configuration | `docker compose -f infra/docker-compose.yml config --quiet` | Pass; syntax only |
| Python advisory gate | `pip-audit -r requirements.txt --no-deps --disable-pip` | Pass; no known vulnerabilities found in exact direct pins |
| Python installed graph | `pip-audit --path <isolated-site-packages>` | Pass after upgrading the temporary environment's own `pip`; no project-package vulnerabilities found |

Backend commands used Python 3.14.5 in an isolated temporary virtual environment. A host-wide install attempt was abandoned after Windows locked `typing_extensions`; verification did not rely on that environment.

## Compatibility decisions

- Dependabot #97 proposed SQLAlchemy 2.1.9, but OpenTelemetry SQLAlchemy instrumentation 0.66b2 declares support only for SQLAlchemy `<2.1.0` and emitted `nothing can be instrumented`. SQLAlchemy uses the latest compatible 2.0.x release, 2.0.58; a live span test proves database telemetry stays active.
- Ruff 0.17.6 requires the standard `datetime.UTC` alias; the one-line equivalent replacement was applied.
- FastAPI 0.165.0 no longer accepts the redundant `openapi_version` constructor argument. Removing it preserves the unchanged OpenAPI 3.1 contract.
- Vitest 5.1.1 requires a local two-parameter assertion declaration for the existing `jest-axe` matcher. Runtime tests are unchanged.
- Vite is pinned to the Dependabot target 8.3.8; the lock remains on Rolldown 1.2.19 rather than drifting to the later 1.3 toolchain.
- No transitive override is required. The Node 24 lock resolves undici 8.14.0, brace-expansion 5.0.13, source-map-js 1.2.4, and zod 4.6.7; `npm audit` reports no vulnerabilities.

## Testing audit follow-up

This measurement resolves the previously unmeasured backend branch percentage in `audits/TESTING_IMPLEMENTATION_AUDIT_2026-11-25.md`. It does not resolve unit-only coverage: the existing suite still combines unit and API/SQLite tests.

Of 102 branches, 82 were covered and 20 missed. The network FCC connector remains uncovered at `backend/app/plugins/fcc_plugin.py:83-87`; retry scheduling remains uncovered at `backend/app/tasks.py:72-84`; asynchronous submission enqueue remains uncovered at `backend/app/main.py:220-224`.

## Gate status

**Dependency verification passed. Phase 2 remains open.** Both ecosystems pass direct and installed-graph advisory scans with the upgraded dependencies. Phase 2 still requires configuration validation, migration authority, container hardening, shared-host networking, and real service-backed tests listed in `docs/PHASE2_ALPHA_EXECUTION_PLAN.md`.

No cloud work or production cutover is authorized by this verification result. No remote Docker volumes were deleted or reset.
