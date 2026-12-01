# System Resilience Audit

**Date:** 2026-11-25  
**Baseline:** `3b8dd47807ea27ee6a3a51beed7281e87f34b97d` plus the uncommitted Phase 0/1 audit documentation  
**Scope:** timeout handling, retry logic, circuit breaking, bulkheads, graceful degradation, and resilience verification  
**Method:** static code/configuration review. Existing unit and remote Compose results were considered, but no new failure-injection or load test was executed for this report.

## Executive rating

**Overall resilience: 3/10.**

The system has a credible demo foundation: an explicit FCC HTTP timeout, SMTP timeout, bounded Celery retries with exponential delay, health checks, durable complaint state, Redis/Celery processing, and a deterministic failure simulator. Production resilience remains weak because the real HTTP timeout type bypasses the retry branch, database and frontend calls can wait indefinitely, background work is neither idempotent nor isolated, recovery jobs do not perform recovery, readiness ignores the queue path, and there is no circuit breaker.

| Area | Rating | Reason |
| --- | ---: | --- |
| Timeout handling | 3/10 | FCC and SMTP timeouts exist, but the FCC exception type is mismatched; database, task, and browser request limits are absent. |
| Retry logic | 4/10 | Three retries and exponential delays exist, but real HTTP timeouts do not use them; there is no jitter, idempotency, dead-letter path, or duplicate-delivery protection. |
| Circuit breaker | 1/10 | No breaker state, failure threshold, open/half-open behavior, or automated recovery test is implemented. |
| Bulkhead isolation | 2/10 | Worker concurrency is capped at two, but all tasks share one queue, one worker pool, one Redis instance, and an implicitly configured database pool. |
| Graceful degradation | 3/10 | Static demo/simulation flags and official links exist, but there is no runtime degradation policy, safe queue fallback, cached read path, or dependency-aware readiness. |

## Findings

### R-01 — Real FCC timeouts bypass retry logic

**Importance: 10/10**  
**Category:** Timeout handling / retry correctness

**Evidence**

- `FccPlugin.submit()` uses `httpx.AsyncClient(timeout=10)` and does not translate `httpx.TimeoutException`: `backend/app/plugins/fcc_plugin.py:77-85`.
- `submit_complaint_task()` retries only Python's built-in `TimeoutError`: `backend/app/tasks.py:44-84`.
- Other exceptions immediately transition the complaint to `needs_attention`: `backend/app/tasks.py:85-99`.
- The timeout unit test raises built-in `TimeoutError` directly, so it cannot detect this mismatch: `backend/tests/test_tasks_and_seed.py:86-95`.

`httpx.ConnectTimeout`, `ReadTimeout`, `WriteTimeout`, and `PoolTimeout` inherit from `httpx.TimeoutException`, not built-in `TimeoutError`. A real FCC timeout therefore follows the generic failure branch and receives no retry.

**Drop-in remediation — `backend/app/plugins/fcc_plugin.py`**

```python
timeout = httpx.Timeout(connect=2.0, read=8.0, write=5.0, pool=2.0)
try:
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(self.endpoint, json=complaint)
        response.raise_for_status()
except httpx.TimeoutException as exc:
    raise TimeoutError("FCC upstream timed out") from exc
```

Add a test that makes `AsyncClient.post()` raise `httpx.ReadTimeout` and asserts that `submit_complaint_task` enters `submission_retry_scheduled`, not `submission_failed`.

### R-02 — Database calls have no acquisition, connection, statement, or lock timeout

**Importance: 9/10**  
**Category:** Timeout handling / resource exhaustion

**Evidence**

- `ComplaintStore.__init__()` enables only `pool_pre_ping`: `backend/app/db.py:90-100`.
- `ready()` and every repository method use synchronous SQLAlchemy sessions without a query deadline: `backend/app/db.py:105-111`, `backend/app/db.py:113-315`.
- Pool size, overflow, acquisition timeout, recycle interval, PostgreSQL `statement_timeout`, and `lock_timeout` are not configured anywhere in the repository.

A database stall can consume all API or worker execution capacity indefinitely. Defaults also allow each process to create its own pool without a deployment-wide connection budget.

**Drop-in remediation — replace the engine construction in `ComplaintStore.__init__()`**

```python
is_sqlite = self.database_url.startswith("sqlite")
connect_args = {"check_same_thread": False} if is_sqlite else {
    "connect_timeout": 5,
    "options": "-c statement_timeout=5000 -c lock_timeout=2000",
}
engine_options: dict[str, Any] = {
    "pool_pre_ping": True,
    "connect_args": connect_args,
}
if not is_sqlite:
    engine_options.update(
        pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
        max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "5")),
        pool_timeout=int(os.getenv("DB_POOL_TIMEOUT_SECONDS", "5")),
        pool_recycle=int(os.getenv("DB_POOL_RECYCLE_SECONDS", "300")),
    )
self.engine = create_engine(self.database_url, **engine_options)
```

The connection budget must be calculated as `(API processes + worker processes) × (pool_size + max_overflow)` and kept below the managed PostgreSQL limit.

### R-03 — Browser and background operations can run without end-to-end deadlines

**Importance: 8/10**  
**Category:** Timeout handling

**Evidence**

- The shared frontend `request()` calls `fetch()` without `AbortSignal`: `frontend/src/api.ts:89-110`.
- Evidence upload also calls `fetch()` without a deadline: `frontend/src/api.ts:131-145`.
- Celery has no soft or hard task limit: `backend/app/celery_app.py:9-22`.
- The evidence handler bounds bytes to 5 MB, which is good, but has no request-duration or scan-duration limit: `backend/app/main.py:337-378`.

**Drop-in remediation — inside the existing `request()` in `frontend/src/api.ts`**

```typescript
const controller = new AbortController();
const timeoutId = window.setTimeout(() => controller.abort(), 10_000);
try {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    signal: init?.signal ?? controller.signal,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...init?.headers,
    },
  });
  // Keep the existing response handling here.
} finally {
  window.clearTimeout(timeoutId);
}
```

Apply the same `AbortController` pattern to `uploadEvidence()` with a separately configured upload deadline.

**Drop-in remediation — add to `celery_app.conf.update()` in `backend/app/celery_app.py`**

```python
task_soft_time_limit=25,
task_time_limit=30,
broker_connection_retry_on_startup=True,
broker_transport_options={
    "socket_connect_timeout": 5,
    "socket_timeout": 5,
    "visibility_timeout": 300,
},
```

Task-specific limits should replace global limits if real connectors need materially different budgets.

### R-04 — Delivery and manual retry paths are not idempotent

**Importance: 10/10**  
**Category:** Retry logic / data consistency

**Evidence**

- Every submission creates a new UUID/tracking ID and immediately enqueues work; no idempotency key is accepted or stored: `backend/app/main.py:193-224`.
- `_submit()` always calls the upstream plugin before marking the record submitted: `backend/app/tasks.py:23-41`.
- Manual retry changes state, increments the retry count, and enqueues another task without checking current state or an existing in-flight task: `backend/app/main.py:304-320`.
- `ComplaintStore.transition()` has no compare-and-set state/version check: `backend/app/db.py:159-190`.
- Celery acknowledgement/redelivery behavior is not configured: `backend/app/celery_app.py:9-22`.

A client retry, duplicate button press, worker redelivery, or concurrent manual retry can submit the same complaint upstream more than once.

**Required code-level change**

1. Add a unique `idempotency_key` column to `ComplaintRecord` and an Alembic revision.
2. Accept `Idempotency-Key` on `submit_complaint()` and return the existing receipt on conflict.
3. Add a durable submission-attempt record or compare-and-set transition that claims only `received`/`retrying` rows.
4. Pass the stable complaint ID/idempotency key to any connector that supports upstream idempotency.
5. Only after those controls exist, enable:

```python
task_acks_late=True,
task_reject_on_worker_lost=True,
worker_prefetch_multiplier=1,
```

**Unable to verify:** no real agency contract is present, so support for upstream idempotency keys cannot be verified.

### R-05 — Retry policy is bounded but incomplete

**Importance: 8/10**  
**Category:** Retry logic

**Evidence**

- `max_retries=3` provides a hard cap: `backend/app/tasks.py:44`.
- Delays are exponential (`2`, `4`, `8` seconds under current settings) and capped at 30 seconds: `backend/app/tasks.py:84`.
- There is no jitter, `Retry-After` handling, failure classification beyond timeout versus all other exceptions, or dead-letter queue.
- The generic exception branch returns a normal task result instead of raising, so Celery records the task as successful even when the complaint is moved to `needs_attention`: `backend/app/tasks.py:85-99`.
- `QUEUE_DEPTH` decrements on every task execution, including retries, but increments only at initial enqueue: `backend/app/main.py:219-224`, `backend/app/tasks.py:45-46`. The gauge can become negative and mislead operators.

**Minimal remediation**

```python
import random

base = min(2 ** (self.request.retries + 1), 30)
raise self.retry(exc=exc, countdown=base + random.uniform(0, base * 0.25))
```

Then classify retryable HTTP statuses (`408`, `425`, `429`, `502`, `503`, `504`), honor bounded `Retry-After`, and route exhausted/permanent failures to an explicit dead-letter/manual-review queue. Replace the process-local queue gauge with broker-derived queue depth or make it an enqueue/start counter pair.

### R-06 — No circuit breaker exists

**Importance: 9/10**  
**Category:** Circuit breaker

**Evidence**

- The FCC connector calls the configured endpoint on every network-mode submission: `backend/app/plugins/fcc_plugin.py:73-90`.
- No circuit state, rolling failure counter, open interval, half-open probe, or breaker metric exists in `backend/app/`, `infra/`, or tests.
- Prometheus records submission outcomes but does not control request admission: `backend/app/metrics.py:15-24`.

Retries alone amplify an outage. A failing agency can consume worker slots and increase its own traffic by up to four attempts per complaint.

**Required behavior**

- Breaker key: agency plus connector version/endpoint.
- Open after five retryable failures in 30 seconds.
- Stay open for 60 seconds; reject new connector calls into durable `retrying` state.
- Permit one half-open probe; close after two successes, reopen on failure.
- Publish state changes and rejection counts as bounded metrics.
- Never fall back to the simulated connector in production, because that would falsely represent submission success.

**Unable to provide a safe drop-in implementation:** the repository has no selected production breaker backend or service mesh. An in-process breaker would diverge across API/worker replicas. Existing Redis could hold shared state, but the atomic state-transition design requires an explicit decision and tests.

### R-07 — Scheduled recovery jobs do not perform recovery

**Importance: 10/10**  
**Category:** Circuit recovery / graceful degradation

**Evidence**

- `poll_active()` only counts up to 200 records: `backend/app/tasks.py:102-110`.
- `escalation_scan()` only counts up to 200 records: `backend/app/tasks.py:113-121`.
- Neither calls `AgencyPlugin.status()` or `AgencyPlugin.escalate()`, claims due work, changes state, or reschedules work.
- The tests assert only candidate counts: `backend/tests/test_tasks_and_seed.py:96-97`.
- In synchronous mode, an upstream timeout leaves a complaint in `retrying`, but no Celery retry is scheduled: `backend/app/main.py:219-255`.

The documented claim that queued complaints eventually submit after an outage is unproven and currently false for these paths.

**Required remediation in the existing task/store modules**

- Query due records by state and `next_action_at` in SQL rather than filtering `list_cases(limit=200)` in memory.
- Atomically claim bounded batches with `FOR UPDATE SKIP LOCKED` or an equivalent lease.
- Call `plugin.status()`/`plugin.escalate()` under the same timeout and breaker policy as submission.
- Persist attempt IDs and state transitions idempotently.
- Advance `next_action_at` using capped exponential backoff and jitter.
- Add an outage test that fails the mock FCC service for N attempts, restores it, and proves eventual submission exactly once.

### R-08 — All background workloads share one failure domain

**Importance: 9/10**  
**Category:** Bulkhead isolation

**Evidence**

- All Celery tasks use the default queue; `task_routes` is absent: `backend/app/celery_app.py:6-22`.
- One worker with concurrency two processes submissions, confirmations, polling, and escalation: `infra/docker-compose.yml:52-69`.
- A slow agency or SMTP incident can consume the same worker pool needed for recovery/control work.
- CPU, memory, process, and connection limits are not configured in Compose.

**Drop-in routing configuration — `backend/app/celery_app.py`**

```python
task_routes={
    "citizen_karen.submit": {"queue": "submissions"},
    "citizen_karen.send_confirmation": {"queue": "notifications"},
    "citizen_karen.poll_active": {"queue": "maintenance"},
    "citizen_karen.escalation_scan": {"queue": "maintenance"},
},
worker_prefetch_multiplier=1,
```

This routing is not a bulkhead until separate worker processes/containers consume each queue with independent concurrency and resource limits. Reserve maintenance capacity so submission saturation cannot block recovery scans.

### R-09 — Readiness reports healthy when the asynchronous path is unavailable

**Importance: 9/10**  
**Category:** Failure detection / graceful degradation

**Evidence**

- `/health/ready` checks only `store.ready()`: `backend/app/main.py:133-139`.
- Compose requires Redis and mock FCC to be healthy before backend startup, but readiness does not recheck them after startup: `infra/docker-compose.yml:38-50`.
- `submit_complaint()` persists and calls `.delay()` without handling broker publication failure: `backend/app/main.py:219-224`.

The load balancer can continue sending requests when Redis is down. A complaint may be committed to Postgres and then return a server error before work is queued.

**Minimal remediation**

- When `ASYNC_SUBMISSIONS=true`, readiness must check Redis with a one-second connect/socket deadline.
- Add a worker heartbeat/lag signal rather than using Celery remote-control inspection on every HTTP probe.
- Catch broker publication failure, persist `queue_unavailable`, and expose a safe retry action instead of losing the dispatch intent.
- Use an outbox table written in the same database transaction as complaint creation; a dispatcher publishes unsent outbox rows to Celery.

An outbox is required for atomic database-plus-broker behavior; a health check alone cannot close that failure window.

### R-10 — Static flags are not a safe degradation strategy

**Importance: 7/10**  
**Category:** Graceful degradation / feature flags

**Evidence**

- `DEMO_MODE`, `ASYNC_SUBMISSIONS`, and `FCC_CONNECTOR_MODE` are environment flags evaluated at startup or request time: `backend/app/auth.py:55-56`, `backend/app/main.py:169-178`, `backend/app/main.py:219`, `backend/app/plugins/fcc_plugin.py:73-81`.
- Defaults silently enable demo authentication, SQLite, local Redis, and FCC simulation when configuration is missing: `backend/app/auth.py:30-31`, `backend/app/auth.py:55-56`, `backend/app/db.py:78-84`, `backend/app/celery_app.py:5`, `backend/app/plugins/fcc_plugin.py:73-75`.
- The official FCC URL is available in the manifest, but there is no runtime degraded-state response contract: `backend/app/plugins/fcc_plugin.py:20-27`.

Simulation is a development mode, not a production fallback. Automatically switching to it would create false success receipts.

**Remediation**

- Fail startup in staging/production if demo mode, SQLite, mock endpoints, or default secrets are active.
- Treat connector availability as a runtime state: `available`, `degraded`, `open`, `manual_only`.
- When unavailable, retain the durable complaint as `retrying` or `needs_attention`, display the official portal URL, and clearly state that no agency submission occurred.
- In production, reject `ASYNC_SUBMISSIONS=false`; the synchronous timeout branch cannot guarantee recovery.

### R-11 — Cached-response and fallback-data behavior is absent or inappropriate

**Importance: 4/10**  
**Category:** Graceful degradation

**Evidence**

- No backend cache implementation or response-cache policy was found.
- The frontend stores the demo token and FCC draft in `sessionStorage`, but not successful API responses: `frontend/src/api.ts:87-90`, `frontend/src/pages/FccComplaintPage.tsx:34-84`.
- The agency directory is bundled static data, so it remains available when the API fails: `frontend/src/data/agencies.ts`.

**Recommendation**

- Do not cache complaint mutations or status responses without explicit freshness/authorization semantics.
- Cache only low-risk read-mostly metadata such as plugin manifests, with a short TTL, version key, stale-if-error window, and visible “possibly stale” state.
- Keep the static official-agency directory as the manual fallback.

### R-12 — Resilience verification does not cover production failure modes

**Importance: 9/10**  
**Category:** Recovery testing

**Evidence**

- Existing task tests use fake stores and directly raise built-in `TimeoutError`: `backend/tests/test_tasks_and_seed.py:45-97`.
- No test exercises `httpx.TimeoutException`, Redis loss during publish, worker loss after upstream success, duplicate task delivery, database pool exhaustion, circuit transitions, queue saturation, or recovery after an outage.
- Browser E2E tests mock API/auth and do not exercise the containerized backend: `frontend/e2e/demo-smoke.spec.ts`.
- No load-test definition is present.

**Required gate**

1. Use the real Compose proxy, Postgres, Redis, worker, and mock FCC service.
2. Inject latency, connection refusal, `429`, `503`, malformed responses, worker termination, Redis restart, and database connection exhaustion.
3. Prove eventual recovery, exactly-once observable state, bounded retries, breaker transitions, queue isolation, and no lost outbox entries.
4. At 50 concurrent users, prove average submission latency below 500 ms with fewer than 5% errors, matching the supplied PoC guide.

## Positive controls already present

- FCC network calls have an explicit 10-second client timeout: `backend/app/plugins/fcc_plugin.py:83`.
- SMTP connect/operation timeout is five seconds: `backend/app/tasks.py:136-142`.
- Celery retries are capped at three and use exponential delays: `backend/app/tasks.py:44`, `backend/app/tasks.py:57-84`.
- Evidence reads are capped at 5,000,001 bytes: `backend/app/main.py:348-350`.
- Compose includes health checks and dependency ordering for the demo topology: `infra/docker-compose.yml:23-183`.
- Postgres sessions use `pool_pre_ping`, which detects stale pooled connections before use: `backend/app/db.py:97-99`.
- The static official-agency directory provides a legitimate manual path when automation is unavailable: `frontend/src/data/agencies.ts`.

## Recommended implementation order

| Order | Work | Exit criterion |
| ---: | --- | --- |
| 1 | Fix HTTP timeout translation and add real `httpx` timeout tests | Real connect/read timeouts enter bounded retry. |
| 2 | Add idempotency, transactional outbox, and compare-and-set state claims | Duplicate requests/tasks produce one upstream submission. |
| 3 | Configure database, broker, task, and frontend deadlines | Every dependency wait has a documented finite budget. |
| 4 | Implement actual polling/escalation recovery | Simulated outage recovers exactly once after service restoration. |
| 5 | Split queues/workers and bound database/resource pools | Submission saturation cannot starve notifications or recovery. |
| 6 | Add a distributed per-agency circuit breaker | Open/half-open/closed behavior and metrics pass fault injection. |
| 7 | Make readiness dependency-aware and production config fail closed | Traffic stops before unsafe queueing and demo fallback cannot activate. |
| 8 | Add Compose fault-injection and 50-user load gates | Recovery and PoC performance targets pass in CI/staging. |

## Verification boundaries

- **Unable to verify:** production upstream API behavior, agency rate-limit contract, and upstream idempotency support; only a repository mock exists.
- **Unable to verify:** managed database connection limit, load-balancer timeout, container CPU/memory limits, autoscaling, multi-replica behavior, or service-mesh policies; no cloud/IaC deployment exists.
- **Unable to verify:** recovery point/recovery time behavior during infrastructure failure; backup/restore automation is absent.
