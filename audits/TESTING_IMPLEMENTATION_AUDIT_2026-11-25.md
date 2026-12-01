# Testing Implementation Audit

**Repository:** `Lipford-Dutch/citizen-karen-platform`

**Audit date:** 2026-11-25

**Overall testing implementation rating:** **5/10**

The project has a fast, passing backend suite and a meaningful 90% backend line-coverage gate. That percentage overstates production confidence: it combines unit and in-process API tests, excludes branch coverage, has no frontend equivalent, and does not exercise Postgres, Redis, a Celery worker, the network FCC connector, or an unmocked browser-to-API journey.

## Verification baseline

| Measurement | Result | Evidence |
|---|---:|---|
| Backend aggregate line coverage | **94.42%** (717 statements, 40 missed) | Measured with Python 3.14.10: `python -m pytest --cov=app --cov-report=term-missing --cov-fail-under=90 -q` |
| Backend tests | **34 passed in 1.82 s** | `backend/tests/` |
| Backend unit-only coverage | **Unable to verify** | Unit, API, static-schema, and SQLite tests are unmarked and run in one coverage process. No unit-only coverage command exists. |
| Backend branch coverage | **Unable to verify** | `.github/workflows/ci.yml:35` does not pass `--cov-branch`. |
| Frontend line/branch coverage | **Unable to verify** | No coverage provider, threshold, or CI coverage command exists in `frontend/package.json:12-16`, `frontend/vite.config.ts:14-19`, or `.github/workflows/ci.yml:53-58`. |
| Frontend component/unit tests | **7 passed in 6.35 s** | `frontend/src/App.test.tsx`, `frontend/src/data/agencies.test.ts` |
| Browser tests | **2 passed in 3.4 s** | Chromium only; `frontend/e2e/demo-smoke.spec.ts` |
| Production-topology integration test | **Absent** | CI only validates Compose syntax at `.github/workflows/ci.yml:61-65`. |
| Performance/load test | **Absent** | No load-test dependency, configuration, script, or CI job exists. |

### Current test pyramid

The numeric shape resembles a pyramid, but the confidence layers are weak:

| Layer | Current implementation | Assessment |
|---|---|---|
| Unit/component | Backend utility and task tests plus 7 frontend tests | Reasonable count, but disproportionately covers mock-data utilities and static rendering. |
| Integration | FastAPI through `httpx.ASGITransport` with temporary SQLite | Present, but not production-parity: no real socket, Postgres, Redis, Celery broker/worker, SMTP service, or FCC HTTP boundary. |
| E2E | 2 Playwright navigation/accessibility smoke cases | Not full-stack. Both API calls are intercepted and the complaint journey is absent. |

## Findings

### T-01 — The reported backend percentage is aggregate line coverage, not unit-test coverage

**Importance: 8/10**

**Evidence**

- `.github/workflows/ci.yml:35` enforces `--cov=app --cov-fail-under=90`, but does not separate test types or enable branch coverage.
- `backend/tests/conftest.py:18-26` invokes the FastAPI application through `httpx.ASGITransport`; those in-process API tests contribute to the same percentage as isolated utility tests.
- The measured aggregate is **94.42%**, while risk-heavy modules are lower: `app/plugins/fcc_plugin.py` is **75%** and `app/observability.py` is **83%**.

**Impact**

The 90% gate can pass while critical branches remain untouched. It cannot answer the requested unit-coverage percentage because the suite has no markers or separate coverage jobs.

**Remediation**

Keep the aggregate gate, add branch measurement, and publish the artifact:

```yaml
# .github/workflows/ci.yml — replace line 35
- run: >-
    python -m pytest
    --cov=app
    --cov-branch
    --cov-report=term-missing
    --cov-report=xml
    --cov-fail-under=90
```

Mark test types before claiming a unit-only percentage. For example, add `@pytest.mark.unit` to isolated tests and `@pytest.mark.integration` to ASGI/SQLite tests, then measure them separately. **Unable to provide a current unit-only percentage until that classification exists.**

### T-02 — Frontend coverage is neither measured nor gated

**Importance: 9/10**

**Evidence**

- `frontend/package.json:12-16` defines `test` as `vitest run` without coverage.
- `frontend/vite.config.ts:14-19` has no coverage configuration.
- `.github/workflows/ci.yml:55` runs only `npm test`.
- The only component tests cover directory filtering, FCC form presence, and two static axe scans at `frontend/src/App.test.tsx:17-44`.

**Impact**

There is no measurable protection for submission, tracking, deletion, evidence upload, retry, admin, API error rendering, or session-token behavior in `frontend/src/api.ts:89-168`.

**Remediation**

Install the Vitest coverage provider with `npm install --save-dev @vitest/coverage-v8`, then make these drop-in changes:

```json
// frontend/package.json — scripts
"test:coverage": "vitest run --coverage"
```

```ts
// frontend/vite.config.ts — inside test
coverage: {
  provider: "v8",
  reporter: ["text", "json-summary", "lcov"],
  thresholds: { lines: 80, functions: 80, statements: 80, branches: 75 },
  include: ["src/**/*.{ts,tsx}"],
  exclude: ["src/**/*.test.{ts,tsx}", "src/test/**"],
},
```

```yaml
# .github/workflows/ci.yml — replace `npm test`
- run: npm run test:coverage
```

Commit the resulting `frontend/package-lock.json` change with the dependency update.

### T-03 — Integration tests do not exercise production infrastructure

**Importance: 10/10**

**Evidence**

- `backend/tests/conftest.py:38-46` replaces the application store with a temporary SQLite database and forces `FCC_CONNECTOR_MODE=simulate`.
- `infra/docker-compose.yml:3-15` configures production-like local dependencies: Postgres, Redis, asynchronous submissions, a network FCC connector, and MailHog.
- `.github/workflows/ci.yml:61-65` only runs `docker compose ... config --quiet`; it never starts those services.
- `backend/tests/test_schema_sql.py:6-21` checks SQL substrings rather than executing a migration.

**Impact**

The suite cannot detect Postgres-specific constraints, migrations that fail to apply, Redis/Celery delivery failures, worker serialization problems, broker routing errors, or SMTP/network incompatibilities.

**Remediation**

Add a CI integration stage that starts the existing Compose services and uses the existing health endpoints:

```yaml
- name: Start production-parity dependencies
  run: docker compose -f infra/docker-compose.yml up -d --build postgres redis mock-fcc mailhog backend worker
- name: Verify API and worker health
  run: |
    curl --fail --retry 20 --retry-delay 3 http://127.0.0.1:8000/health/ready
    docker compose -f infra/docker-compose.yml exec -T worker \
      celery -A app.celery_app:celery_app inspect ping
- name: Show service logs on failure
  if: failure()
  run: docker compose -f infra/docker-compose.yml logs --no-color
- name: Stop integration stack
  if: always()
  run: docker compose -f infra/docker-compose.yml down -v
```

This is only a smoke gate. A real database integration test must run CRUD, transition, evidence, and deletion behavior against `postgresql+psycopg`; no such fixture exists, so database behavioral parity remains **Unable to verify** until one is added.

### T-04 — The E2E suite is a mocked UI smoke test, not end-to-end coverage

**Importance: 10/10**

**Evidence**

- `frontend/e2e/demo-smoke.spec.ts:3-19` intercepts both demo login and complaint-list API requests.
- The two tests at `frontend/e2e/demo-smoke.spec.ts:21-49` cover only landing-page disclosure, navigation, and keyboard focus.
- `frontend/playwright.config.ts:14-17` starts only Vite, not the backend or Compose stack.
- The suite does not exercise the primary submission code at `frontend/src/pages/FccComplaintPage.tsx:75-97` or tracking/deletion/evidence logic at `frontend/src/pages/TrackCasePage.tsx:132-155`.

**Impact**

Frontend/backend contract drift, authentication failures, serialization defects, proxy errors, and persistence failures can ship while E2E remains green.

**Remediation**

Retain the two fast mocked smoke cases, but add an unmocked Compose-backed Playwright project. First make the base URL externally selectable:

```ts
// frontend/playwright.config.ts
const externalBaseUrl = process.env.E2E_BASE_URL;

export default defineConfig({
  // existing fields
  use: { baseURL: externalBaseUrl ?? "http://127.0.0.1:4173", trace: "retain-on-failure" },
  webServer: externalBaseUrl
    ? undefined
    : {
        command: "npm run dev -- --host 127.0.0.1 --port 4173",
        url: "http://127.0.0.1:4173",
        reuseExistingServer: !process.env.CI,
      },
});
```

Run the unmocked suite against `E2E_BASE_URL=http://127.0.0.1:8080` after starting the full Compose stack. The minimum critical journey is: demo login → FCC form → review/consent → submit → tracking page → evidence upload → delete local copy → verify redaction.

### T-05 — Live connector and retry behavior are uncovered on the highest-risk branches

**Importance: 10/10**

**Evidence**

- Measured missed lines include the network request and response path at `backend/app/plugins/fcc_plugin.py:83-87`.
- Measured missed lines include retry state, metrics, and `self.retry(...)` at `backend/app/tasks.py:72-84`.
- `backend/tests/test_tasks_and_seed.py:86-95` raises built-in `TimeoutError` only at the already-exhausted retry count.
- The live client raises `httpx.TimeoutException`, not built-in `TimeoutError`; neither the normal retry branch nor the real exception class is tested.
- The asynchronous enqueue branches at `backend/app/main.py:219-224` and `backend/app/main.py:316-319` are not covered by a broker-backed test.

**Impact**

The retry test passes while a real FCC HTTP timeout follows the generic failure path. This is exactly the class of defect high aggregate coverage should prevent.

**Remediation**

Add a real exception-class regression test to `backend/tests/test_tasks_and_seed.py` and test both pre-exhaustion and exhausted attempts:

```python
import httpx
import pytest
from celery.exceptions import Retry

async def timeout(_tracking_id):
    raise httpx.ReadTimeout("upstream stalled")

monkeypatch.setattr(tasks, "_submit", timeout)
tasks.submit_complaint_task.push_request(retries=0)
try:
    with pytest.raises(Retry):
        tasks.submit_complaint_task.run("CK-3")
finally:
    tasks.submit_complaint_task.pop_request()
```

That test will currently fail, which is useful. Pair it with an application fix that normalizes `httpx.TimeoutException` at `FccPlugin.submit()` or catches it explicitly in `submit_complaint_task()`.

### T-06 — Security coverage is partial and one test normalizes anonymous mutation

**Importance: 10/10**

**Evidence**

- Existing strengths: invalid bearer token (`backend/tests/test_demo_platform.py:29-43`), citizen/admin role separation (`:67-74`), consent and sensitive-number rejection (`backend/tests/test_api.py:35-52`), file type/size/malware-stub checks (`backend/tests/test_demo_platform.py:77-118`), and rate limiting (`:139-145`).
- `backend/tests/test_demo_platform.py:46-65` creates an owned complaint with a citizen token, then retries and escalates it **without any Authorization header** and expects success.
- Mutation endpoints `retry_complaint`, `escalate_complaint`, `upload_evidence`, and `delete_complaint_copy` at `backend/app/main.py:304-428` do not accept an authenticated user dependency.
- No tests cover expired JWTs, wrong audience, wrong signature, owner-to-owner isolation, anonymous deletion/evidence upload, CORS policy, or rate-limit evasion.

**Impact**

The suite encodes behavior that would allow possession of a tracking ID to mutate or delete a case. If that is demo-only behavior, the tests do not prove it is disabled in a production mode.

**Remediation**

After adding owner/admin authorization to the existing mutation routes, replace the anonymous-success expectations with explicit boundary tests:

```python
def test_non_owner_cannot_mutate_case(client, complaint_payload):
    owner = _login(client, "citizen")
    tracking_id = client.post(
        "/api/complaints", json=complaint_payload, headers=_headers(owner)
    ).json()["tracking_id"]

    assert client.post(f"/api/complaints/{tracking_id}/retry").status_code in {401, 403}
    assert client.delete(f"/api/complaints/{tracking_id}").status_code in {401, 403}
```

Also parameterize `optional_user()` tests with expired, wrong-audience, wrong-signature, malformed, and valid tokens. The intended production authorization policy is not documented in the tested contract, so the precise expected status code is currently **Unable to verify**.

### T-07 — Error and edge-case coverage misses state, boundary, and infrastructure failures

**Importance: 9/10**

**Evidence**

- `backend/tests/test_demo_platform.py:107-111` checks 5,000,001-byte rejection but not the exact 5,000,000-byte acceptance boundary or an empty file.
- `backend/app/models.py:27-38` defines length, format, honeypot, and dynamic-field constraints; tests cover only consent and two sensitive-number patterns.
- `backend/app/main.py:133-139` has a 503 readiness branch; measured coverage shows line 136 missed.
- `backend/app/main.py:420-428` has missing, already-deleted, and conflict branches; measured coverage shows lines 424, 426, and 428 missed.
- No test simulates database unavailability, broker unavailability, malformed upstream JSON, upstream 4xx/5xx, duplicate submission, concurrent retry/delete, or lost worker acknowledgement.

**Impact**

Most tests validate happy paths and deterministic demo failures, while production failure modes remain behaviorally undefined.

**Remediation**

Add table-driven boundary tests to the existing API test modules:

```python
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("full_name", " "),
        ("email", "not-an-email"),
        ("description", "x" * 19),
        ("description", "4111 1111 1111 1111"),
        ("consent_version", "stale-version"),
        ("website", "bot-filled"),
    ],
)
def test_submission_validation_boundaries(client, complaint_payload, field, value):
    complaint_payload[field] = value
    assert client.post("/api/complaints", json=complaint_payload).status_code == 422
```

Add explicit tests for exact upload-size boundaries, idempotent repeated deletion, readiness failure, and every documented complaint-state transition.

### T-08 — Some tests are brittle or test implementation details rather than behavior

**Importance: 6/10**

**Evidence**

- `backend/tests/test_schema_sql.py:6-21` asserts literal SQL text. It passes even if the migration cannot execute or creates incorrect columns, types, constraints, indexes, or foreign keys.
- `backend/tests/test_health.py:1-6` proves two installed packages expose `__version__`; package installation already proves importability and this does not test application health.
- `backend/tests/test_mock_data.py:7-75` contributes 13 tests to aggregate coverage for development-only random data, while network submission remains at 75% coverage.
- `frontend/src/data/agencies.test.ts:7-10` hard-codes exactly 28 entries; this will fail on any legitimate directory addition even if behavior remains correct.

**Impact**

Low-risk edits create maintenance noise while high-risk behavior receives less test depth. The coverage percentage rewards assertion volume rather than risk reduction.

**Remediation**

- Replace SQL substring checks with migration execution plus SQLAlchemy inspection against Postgres.
- Replace `test_backend_dependencies_importable` with the untested `/health/ready` failure behavior.
- Keep one mock-data schema test, one deterministic batch test, and one uniqueness test; redirect effort to connector and state-transition tests.
- Replace the exact directory count with invariants such as unique slugs, valid official URLs, and required fields unless 28 is a documented product constraint.

### T-09 — Test isolation is generally sound, but mock fidelity is too low

**Importance: 7/10**

**Evidence**

- Positive: `backend/tests/conftest.py:38-46` creates a function-scoped temporary database, resets velocity state, and disposes the engine.
- Positive: `complaint_payload` at `backend/tests/conftest.py:49-60` is function-scoped, so mutations in tests do not leak.
- `FakeStore` at `backend/tests/test_tasks_and_seed.py:45-66` accepts any transition and returns a minimal record. It cannot expose transaction conflicts, illegal state changes, lost updates, or persistence failures.
- Playwright's global route interception at `frontend/e2e/demo-smoke.spec.ts:3-19` makes every browser test independent of API availability and contract behavior.

**Impact**

Tests are repeatable, but mocks allow unrealistic behavior and can make broken integration code appear healthy.

**Remediation**

Use fakes only for isolated retry-policy tests. Add contract tests for the actual `ComplaintStore`, actual FCC HTTP serialization through a local mock server, and unmocked browser journeys. Assert observable state/events rather than the fake's `transitions` list.

### T-10 — No performance, concurrency, or recovery test exists

**Importance: 8/10**

**Evidence**

- No load-testing package, scenario, threshold, or CI command is present.
- `ComplaintStore` serializes writes through a process-local lock at `backend/app/db.py:100,138,182,247,263`; no test measures concurrent behavior across worker processes.
- `infra/docker-compose.yml:52-69` runs a Celery worker with concurrency 2, but CI never starts or loads it.
- `frontend/playwright.config.ts:7` retries browser tests twice in CI, but no flake report is retained to distinguish recovered failures from clean first-pass success.

**Impact**

Capacity, queue saturation, duplicate processing, database contention, recovery after dependency restart, and latency budgets are all **Unable to verify**.

**Remediation**

Select and commit a load-test tool before setting thresholds; the repository currently establishes no convention, so inventing a tool-specific file would be inappropriate. The minimum acceptance scenario should submit, read, retry, and delete synthetic complaints against the Compose stack while recording p50/p95/p99 latency, error rate, queue depth, and duplicate agency submissions. Add a recovery scenario that restarts Redis and the worker during load and verifies eventual processing without duplicate upstream delivery.

## Test quality assessment

| Quality area | Rating | Assessment |
|---|---:|---|
| Naming clarity | 8/10 | Names usually describe observable outcomes; `test_actual_submission_task_helper` and the combined task test are less specific. |
| Arrange–Act–Assert | 7/10 | Most tests follow the pattern implicitly. Large combined tests mix multiple behaviors and failure modes. |
| Independence | 8/10 | Temporary databases, `monkeypatch`, and state cleanup are good. External service independence is achieved by over-mocking. |
| Mock appropriateness | 4/10 | Useful for unit isolation, but browser and task mocks replace the boundaries most in need of verification. |
| Test data management | 7/10 | Reusable function-scoped payload and deterministic seed are good; random mock-data generation is unseeded and production-like datasets are absent. |
| Behavioral focus | 5/10 | Core API tests are behavioral; SQL substring, dependency-version, exact count, and fake-transition assertions are implementation-oriented. |
| Speed | 9/10 | All measured suites are fast. The missing production-parity layer explains part of that speed. |

## Prioritized test improvement plan

| Order | Change | Exit criterion |
|---:|---|---|
| 1 | Add the real `httpx.TimeoutException` retry regression and cover retry scheduling/exhaustion. | `fcc_plugin.py` network path and `tasks.py:72-84` execute; timeout produces bounded retry, then `needs_attention`. |
| 2 | Define and test owner/admin authorization for retry, escalation, evidence, and deletion. | Anonymous and non-owner mutations fail; owner/admin behavior passes; expired/wrong-audience tokens fail. |
| 3 | Add frontend V8 coverage and component tests for submission, tracking, errors, evidence, retry, and deletion. | CI publishes frontend coverage and enforces the initial 80/80/80/75 thresholds. |
| 4 | Add Postgres/Redis/Celery/SMTP/FCC Compose integration in CI. | Stack starts cleanly; migrations/CRUD execute on Postgres; a real worker processes a queued complaint and MailHog captures the receipt. |
| 5 | Add an unmocked Playwright critical journey while retaining fast mocked smoke tests. | Browser completes submit → track → evidence → delete against the running stack. |
| 6 | Replace static/brittle tests with migration execution and behavior assertions. | Migrations apply from empty Postgres; schema constraints and indexes are inspected; low-value tests no longer inflate coverage. |
| 7 | Add boundary/error matrices and branch coverage. | Backend branch coverage is reported; readiness failure, upload boundaries, invalid fields, upstream 4xx/5xx/malformed JSON, and repeated deletion are covered. |
| 8 | Establish load and recovery thresholds after the functional gates pass. | Repeatable results record latency/error/queue metrics and demonstrate recovery without duplicate upstream delivery. |

## Unable-to-verify boundaries

- **Unit-test coverage percentage:** tests are not classified or measured separately; only aggregate backend line coverage is available.
- **Frontend coverage percentage:** no coverage provider or report exists.
- **Postgres migration and query behavior:** tests use SQLite and SQL substring assertions.
- **Redis/Celery delivery and recovery:** the worker and broker are never started in CI tests.
- **Real FCC contract behavior:** the repository contains only the local mock endpoint and simulated connector mode in tests.
- **Cross-browser behavior:** Playwright config defines Chromium only at `frontend/playwright.config.ts:13`.
- **Performance and recovery objectives:** no SLOs, load scenarios, or recovery thresholds are defined in tested documentation or configuration.

