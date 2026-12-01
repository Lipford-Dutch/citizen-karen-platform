# Changelog

All notable changes to this project are documented here.

## Unreleased — Phase 2 alpha hardening

Hardens the demo into a self-hostable alpha. Scope boundary is unchanged: connectors remain explicitly simulated and no real complaint data is authorized.

### Security & configuration

- Added a typed, fail-closed configuration surface (`pydantic-settings`): `staging`/`production` refuse to start with demo secrets, demo mode, mock connectors, empty/wildcard CORS, or non-TLS public URLs.
- Readiness now reflects the database and required broker/config; liveness stays independent.
- Resolved all high/critical npm and pip advisories and made the audits hard CI gates.

### Data & schema

- Made Alembic the sole schema authority; `create_all` is gated to `local`/`test`. Archived the stale SQL schemas under `docs/archive/`.

### Containers & deployment

- Reproducible multi-stage, non-root (`10001:10001`) images with read-only-root compatibility, dropped capabilities, resource limits, and OCI metadata.
- Split Compose into a loopback-only `dev` profile and a fail-closed `shared-host` override (`infra/docker-compose.prod.yml`) that keeps data, broker, SMTP, and telemetry internal-only.

### CI/CD

- Added a Postgres + Redis service-backed integration suite and a full-stack Playwright flow through the real reverse proxy.
- Added CodeQL, Gitleaks secret scanning, container image builds with non-root enforcement, Trivy HIGH/CRITICAL image scans, and CycloneDX SBOM artifacts.

### Documentation

- Published the Phase 0 verified baseline, Phase 1 gap backlog, and Phase 2 alpha execution plan; reconciled vision, architecture, and handoff claims to current state.

## 1.0.0-rc.3 — 2026-08-30

### Security

- Updated PyJWT to 2.13.0 to address algorithm-confusion, JWK, SSRF, and denial-of-service advisories.
- Updated python-multipart to 0.0.31 to address multipart parsing, parameter smuggling, and denial-of-service advisories.

### Verification

- Re-ran backend linting, formatting, typing, tests, and the 90% coverage gate.
- Re-generated the OpenAPI 3.1 contract and re-validated the strict documentation build.

## 1.0.0-rc.2 — 2026-08-30

- Upgraded the demo source of truth to Alembic-managed Postgres with immutable state-transition events.
- Added Redis and Celery submission, polling, exponential retry, escalation, and scheduled retention workflows.
- Expanded the plugin registry to eight explicitly simulated integrations with registry-owned dynamic forms and risk declarations.
- Added demo roles, evidence handling and scan stubs, rate and velocity controls, KYC-lite declarations, and confirmation-email capture.
- Added the Citizen Command Center, admin walkthrough, enhanced directory, case evidence, and audit-trail experiences.
- Added Prometheus, Grafana, OpenTelemetry, MailHog, deterministic seed data, and health/readiness gates to the one-command Compose stack.
- Published a screenshot-led GitHub Pages showcase, refreshed repository governance and community surfaces, and consolidated Pages deployment.
- Raised backend coverage above 90%, retained automated accessibility checks, and documented honest production blockers.

## 1.0.0-rc.1 — 2026-08-24

- Rebuilt the frontend as a responsive React and TypeScript civic wayfinding experience.
- Added the 28-destination official complaint directory and complete FCC filing path.
- Added consent validation, durable tracking receipts, agency references, and local-copy deletion.
- Added FastAPI schemas, security headers, structured logging, metrics, and comprehensive tests.
- Added production containers, reverse proxy, current OpenAPI contract, repository governance, and release documentation.
- Consolidated GitHub Actions into post-merge verification to keep development branches dormant.
