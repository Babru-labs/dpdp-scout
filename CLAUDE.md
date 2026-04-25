# CLAUDE.md — DPDP Scout

_Product context, roadmap, and business decisions live here.
For implementation details see [backend/CLAUDE.md](backend/CLAUDE.md) and [frontend/CLAUDE.md](frontend/CLAUDE.md)._

## What DPDP Scout Is

DPDP Scout is a compliance scanning tool for Indian tech companies operating under the
Digital Personal Data Protection (DPDP) Act 2023. It discovers personal data stored in
AWS, classifies it against Indian PII patterns, maps findings to DPDP Act requirements,
and produces a compliance gap report with a letter grade and PDF evidence package.

**Target customer:** Indian SaaS, fintech, and healthtech CTOs who need to demonstrate
DPDP Act compliance to auditors, investors, or enterprise procurement teams. The pitch
is speed: a defensible compliance baseline in one afternoon, not a six-month consulting
engagement.

**Core privacy guarantee:** Customer data never leaves their cloud. The scanner reads
metadata and small field samples, classifies entity types and confidence, then stores only
findings (e.g., `users.phone_number` → `IND_PHONE`, 98% confidence, 45 000 rows). Raw
sample values are never written to the backend database and must never be logged.

## Architecture

Monorepo with two deployable services:

```
┌─────────────────┐       ┌──────────────────────┐       ┌─────────────────┐
│  Next.js 16     │──────▶│  FastAPI Backend     │──────▶│  Customer's AWS │
│  Dashboard      │◀──────│  (scanners + rules)  │       │  (read-only)    │
└─────────────────┘       └──────────────────────┘       └─────────────────┘
                                    │
                                    ▼
                          ┌──────────────────────┐
                          │  Postgres            │
                          │  (metadata, findings)│
                          └──────────────────────┘
```

- `backend/` — FastAPI + SQLAlchemy async + Postgres. Presidio PII classification runs
  in-process. Scans run as background tasks via `asyncio.to_thread()`.
- `frontend/` — Next.js 16 App Router, Tailwind, shadcn/ui. Calls the backend REST API.
  No direct AWS access from the browser.
- `docker/` — Docker Compose for local dev (Postgres only).

**AWS connection model:** Customers deploy a CloudFormation stack that creates a
read-only cross-account IAM role with an external ID in the trust policy. The scanner
AssumeRoles into it per scan. No credentials are stored server-side.

## Roadmap

From the original eight-week MVP plan:

| Week | Focus | Status |
|---|---|---|
| 1 | Core pipeline: scanners, classifiers, rules engine, demo | Done |
| 2 | Persistence: Postgres, SQLAlchemy, Alembic, connection flow | Done |
| 3 | Frontend dashboard: connections, scan list/detail, PDF export | Done |
| 4 | RDS table-level scanning (currently schema-metadata only) | Next |
| 5–6 | First 3 customers — outreach to Indian SaaS/fintech CTOs | Pending |
| 7–8 | Razorpay payments, self-serve onboarding, pricing page | Pending |

**As of 2026-04-25:** Weeks 1–3 complete on `main`. Full stack running end-to-end:
connections flow, scan pipeline, compliance scoring, PDF export.

## Do Not Build

Out of scope for the MVP. Do not add these unless the product direction explicitly changes:

- **Consent management / cookie banners** — separate product category entirely
- **Privacy policy text generation** — stage 2; requires LLM integration
- **GCP / Azure scanning** — after AWS is solid and a customer specifically asks
- **US-market compliance** (SOC 2, CCPA, GDPR) — wrong market for this MVP
- **Continuous / always-on monitoring** — one-shot scans only for now
- **Multi-tenant auth** — Supabase Auth or Clerk in week 7+, not before
- **Billing / payments** — Razorpay in week 7+

## Key Business Decisions

**Indian PII is first-class, not bolted on.** Aadhaar, PAN, GSTIN, Voter ID, Driving
License, IFSC, Bank Account, Passport — built as dedicated Presidio recognizers with
regex + checksum validation. US-centric patterns (SSN, credit card) are lower priority.

**Evidence-grade reports, not checklists.** The PDF output names specific data stores,
field names, confidence scores, row count estimates, and DPDP Act citations. That is what
an auditor or enterprise procurement team actually needs. Checkbox-style "you passed/failed"
summaries are not sufficient.

**No purple gradients, no emojis in UI.** The product is for CISOs and CTOs at companies
filing for regulatory compliance. Authoritative, dense, professional. Light mode only.

**BackgroundTasks, not Celery.** Scans run via FastAPI BackgroundTasks + `asyncio.to_thread()`.
Production should migrate to Celery or Arq for reliability, but the dev stack has no
Redis dependency on purpose. Do not add a message broker to dev.

## Known Issues (Deferred)

See `BACKLOG.md` for the full list. Current open item:

- **BUG-007 (LOW):** `user_id` values such as `U001`, `U002` are misclassified as
  `PERSON` by spaCy NER (short uppercase sequences trigger entity recognition). Fix
  direction: require `PERSON` classification only when the column name contains a
  name-indicating token (`name`, `first`, `last`, etc.). No real PII is missed; this
  only produces false positives that inflate the findings count.

## Security Non-Negotiables

These apply regardless of what else changes:

- Never store customer AWS credentials. Use STS AssumeRole with external ID only.
- Never log or persist sample cell values. Log: store name, field name, entity type,
  confidence. Nothing else.
- Never remove the external ID from the AssumeRole trust policy — it prevents confused
  deputy attacks.
- Rate-limit scans per connection to avoid overwhelming the customer's own AWS quotas.
