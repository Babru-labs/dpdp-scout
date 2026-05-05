# DPDP Scout backend — local dev shortcuts.
#
# Local dev needs THREE things running:
#   1. Postgres + Redis  (docker-compose up -d, from project root)
#   2. uvicorn API       (make dev — terminal 1)
#   3. Arq worker        (make worker — terminal 2)
#
# Without the worker, POST /api/scans returns 200 but no scan executes
# until the worker comes up; the janitor flips it to failed after
# scan_timeout_seconds.

.PHONY: dev worker test demo migrate

dev:
	uvicorn app.api.main:app --reload --host 0.0.0.0 --port 8000

worker:
	arq app.tasks.worker.WorkerSettings

test:
	pytest tests/ --timeout=60 -q

demo:
	python demo_mock_scan.py

migrate:
	alembic upgrade head
