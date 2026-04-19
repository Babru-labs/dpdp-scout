# Quickstart — Getting the MVP running locally

## Prerequisites

- Python 3.11+
- PostgreSQL 14+ (optional for MVP; in-memory works initially)
- An AWS account with some test data (your own sandbox, NOT production)

## Setup (10 minutes)

```bash
# 1. Clone/navigate to the project
cd dpdp-scout/backend

# 2. Create a virtualenv
python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows

# 3. Install dependencies
pip install -r requirements.txt

# 4. Download spaCy English model
python -m spacy download en_core_web_sm

# 5. Run the demo (no AWS credentials needed)
python demo_mock_scan.py

# 6. Run the tests
pytest tests/ -v
```

## Running the API server

```bash
# From backend/
uvicorn app.api.main:app --reload --port 8000

# Swagger docs at http://localhost:8000/docs
```

## Running a real AWS scan

You need AWS credentials with read permissions for S3, RDS, DynamoDB.
For testing, create an IAM user with the AWS-managed `SecurityAudit` policy
(it's read-only across most services).

```bash
# Example: call the API to start a scan
curl -X POST http://localhost:8000/api/scans \
  -H "Content-Type: application/json" \
  -d '{
    "aws_credentials": {
      "access_key_id": "AKIA...",
      "secret_access_key": "...",
      "region": "ap-south-1"
    },
    "sample_size": 100
  }'

# Response: {"scan_id": "abc-123", "status": "running", ...}

# Poll for results:
curl http://localhost:8000/api/scans/abc-123
```

## What to build next (week-by-week)

### Week 1: Get this running + first real AWS scan
- [ ] Set up local dev environment
- [ ] Run the demo (proves regex + rules engine work)
- [ ] Run a real scan against your own AWS sandbox
- [ ] Fix any crashes, improve logging

### Week 2: Persistence + simple auth
- [ ] Postgres schema (scans, findings, gaps tables)
- [ ] SQLAlchemy models + Alembic migrations
- [ ] Simple API key auth for MVP (upgrade to Supabase Auth later)
- [ ] Store scan reports durably

### Week 3: Frontend dashboard
- [ ] Next.js app with shadcn/ui
- [ ] Dashboard: list of scans, detailed report view
- [ ] "Connect AWS" flow with IAM role instructions
- [ ] Export to PDF (for sharing with auditors)

### Week 4: Add RDS table-level scanning
- [ ] Customer provides DB connection string (securely, via Hashicorp Vault
      or AWS Secrets Manager integration)
- [ ] Adapt PIICatcher logic to sample columns from Postgres, MySQL
- [ ] Integrate into the existing pipeline

### Week 5-6: First 3 customers
- [ ] Reach out to 10 Indian SaaS/fintech CTOs on LinkedIn
- [ ] Offer: "Free DPDP assessment — 30 minutes of your time, we'll show
      you where your PII lives and your biggest gaps"
- [ ] Use insights to harden the product

### Week 7-8: Payment + onboarding polish
- [ ] Razorpay integration
- [ ] Self-serve onboarding flow
- [ ] Simple pricing page
- [ ] First 5 paying customers

## Open source components leveraged

| Component | License | Usage |
|---|---|---|
| [Microsoft Presidio](https://github.com/microsoft/presidio) | MIT | PII detection engine |
| [spaCy](https://github.com/explosion/spaCy) | MIT | NLP / NER |
| [FastAPI](https://github.com/tiangolo/fastapi) | MIT | Web framework |
| [SQLAlchemy](https://github.com/sqlalchemy/sqlalchemy) | MIT | ORM |

All dependencies are permissively licensed. No GPL contamination.
Commercial use is fine.

## Security notes

- **Never store customer AWS credentials at rest.** Use short-lived STS
  AssumeRole credentials via the customer's cross-account IAM role.
- **Never log sample values.** Only log: store name, field name, entity type,
  confidence. The actual PII should never leave memory.
- **Use external IDs** in AssumeRole trust policies to prevent confused
  deputy attacks.
- **Rate-limit scans per customer** to avoid accidentally DDoSing their
  own AWS account with API calls.

## Known limitations of this MVP

- Single-tenant (no auth yet)
- In-memory scan storage (restarts lose history)
- No RDS table-level sampling (schema-only discovery)
- No Parquet/Avro/Image file parsing
- No continuous monitoring (one-shot scans only)
- No frontend yet (API only)

All addressable in weeks 2-6 per the plan above.
