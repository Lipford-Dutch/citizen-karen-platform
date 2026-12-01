# Citizen Karen™ — Unified Citizen Intake & Action Platform

A modular, automation-first platform that interfaces with federal & state agencies to submit, track, escalate, and archive citizen complaints, requests, and forms.

---

## 🧠 Core Problem

Today’s gov portals are scattered, inconsistent, and frustrating. Citizens struggle to:

- Find the right agency  
- Determine eligibility  
- Complete outdated, inaccessible forms  
- Track case status or follow-ups  
- Escalate or resolve blocked issues  

---

## 🎯 Our Solution

Citizen Karen™ provides:

- A **unified front-door** for all federal/state complaint and form submissions  
- A modular **plugin system** for agency connectors  
- A dynamic **form engine** that guides users through eligibility and submission  
- An event-driven backend that tracks, escalates, and logs every interaction  
- A fully auditable **Source of Truth** for all citizen requests  

Think of it as:

> 🧩 TurboTax + Zapier + Plaid → for Government  

---

## 🏗️ Key Design Pillars

- **Modular Upstream Integration** (Plugin framework)  
- **Event-Driven Architecture** (Celery + Redis + Retry)  
- **Observability First** (Grafana Cloud, Prometheus, OTel)  
- **Dynamic Form Flow** (XState, validation, PDF output, auto-fill)  
- **Compliance Ready** (SOC2 goals, PII-safe, audit logs, KYC-lite)

---

## 🚀 Phase 0.1 — MVP: FCC Robocall Complaints

- Accept robocall complaints from users  
- Auto-map data into FCC schema  
- Submit via API or auto-form fill  
- Track status & email confirmations  
- Store SOT in encrypted Postgres  

---

## 🧱 System Modules

| Layer           | Role                              |
|----------------|-----------------------------------|
| Frontend        | React + Tailwind + XState forms   |
| Backend         | FastAPI (API) + Celery (routing)  |
| Agency Plugins  | Standard spec: submit, validate, escalate |
| DB              | Postgres (SOT), Redis (jobs)      |
| Infra           | Docker Compose / K8s / Terraform  |
| Observability   | Prometheus + Grafana + OTel       |

---

## 💡 Future Potential

### Citizen Command Center  
- Track cases, auto-fill forms, renew documents  
- Reminders, escalations, history

### GovGPT  
- “Explain this IRS letter”  
- “What form do I need for X?”  

### Enterprise Dashboard  
- Bulk tools for law firms, NGOs, advocacy groups  
- Advanced analytics, SLA tracking

---

## 🧠 Lessons from the Field

- Agencies change without warning — modules need health checks  
- Treat each agency like a “networked device” (drivers/schemas)  
- Implement AI-guided form repair & observability from Day 1  
- Never pretend to be the user for restricted portals — comply fully  
- Abuse and fraud are real — velocity limits, KYC-lite needed

---

## 🗺️ Roadmap (High-Level)

| Phase     | Key Milestone                   |
|-----------|----------------------------------|
| POC       | FCC complaints + system skeleton |
| MVP       | IRS, DMV modules + escalation    |
| Beta      | 10+ modules, OCR, AI navigator   |
| Enterprise| RBAC, bulk ops, reporting        |
| Full Prod | 50+ modules, mobile, full DR     |

---

## ✅ Status

| Area       | Status     |
|------------|------------|
| Demo stack | ✅ Complete for the local/self-host demo boundary |
| Phase 2 hardening (alpha) | ✅ Fail-closed config, Alembic authority, hardened non-root images, Compose `dev`/`shared-host` profiles, service-backed + supply-chain CI |
| Plugins    | 🧪 All eight connectors are explicit local simulations (FCC via repo mock); no production agency endpoint or credential is included |
| Observability | 🧪 Local Prometheus, Grafana, and OpenTelemetry only — no managed/cloud telemetry sink |
| Docs & readiness | ✅ Platform-level docs, specs, guides; Phase 0 baseline and Phase 2 alpha plan published |

> The Phase 2 alpha is hardened for a single controlled host. Connectors remain simulated and **no real complaint PII is authorized** — real IdP/authorization, durable workflows, cloud, and a real agency connector are Phases 3–5 (see the [gap remediation backlog](GAP_REMEDIATION_BACKLOG.md)).
