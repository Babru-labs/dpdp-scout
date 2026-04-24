# DPDP Scout — MVP Skeleton
<!-- trailer-test -->

**DPDP compliance tool for Indian tech companies. Discover personal data, assess gaps, generate evidence.**

## What this MVP does

1. **Connects to AWS** (via read-only IAM role) and inventories data stores
2. **Scans** S3 buckets, RDS databases, DynamoDB tables
3. **Classifies** what it finds against Indian PII patterns (Aadhaar, PAN, phone, email, etc.) using Microsoft Presidio + custom recognizers
4. **Maps findings to DPDP Act requirements** and generates a gap report
5. **Exposes a REST API** the frontend dashboard calls

## Architecture

```
┌─────────────────┐       ┌──────────────────────┐       ┌─────────────────┐
│  Next.js        │──────▶│  FastAPI Backend     │──────▶│  Customer's AWS │
│  Dashboard      │◀──────│  (scanners + rules)  │       │  (read-only)    │
└─────────────────┘       └──────────────────────┘       └─────────────────┘
                                    │
                                    ▼
                          ┌──────────────────────┐
                          │  Postgres            │
                          │  (metadata, findings)│
                          └──────────────────────┘
```

**Critical design principle:** customer data never leaves their cloud. We scan metadata + small samples, classify, and store only *findings* (e.g., "table `users.profile` column `phone_number` contains IND_PHONE with 98% confidence, 45,000 rows").

## Open-source foundations

| Component | Library | Why |
|---|---|---|
| PII detection engine | Microsoft Presidio | Industry standard, custom recognizers, spaCy-backed |
| NLP | spaCy (`en_core_web_lg`) | Named entity recognition |
| DB schema scanning | PIICatcher (inspired) | Battle-tested pattern for DB introspection |
| AWS SDK | boto3 | Official Python SDK |
| API | FastAPI | Async, type-safe, auto-docs |
| ORM | SQLAlchemy + Alembic | Standard |
| Frontend | Next.js + shadcn/ui | Fast to build, looks professional |

## Repo layout

```
backend/
  app/
    scanners/       # AWS service scanners (S3, RDS, DynamoDB)
    classifiers/    # Presidio + Indian custom recognizers
    compliance/     # DPDP rules engine + gap analysis
    models/         # SQLAlchemy models
    api/            # FastAPI routes
  tests/
frontend/           # Next.js app (stage 2)
docs/
```

## What's NOT in the MVP

- Authentication/multi-tenancy (add with Supabase Auth or Clerk in week 3)
- Payments/billing (Razorpay integration in week 4)
- Consent management (stage 2)
- Policy generation (stage 2)
- GCP/Azure (stage 3)

Ship narrow. Talk to customers. Expand based on demand.
