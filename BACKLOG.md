# DPDP Scout -- Known Issues Backlog

Issues confirmed during smoke testing but deferred from the initial fix round.
Reference: `backend/SMOKE_TEST_REPORT_v2.md`.

---

## BUG-007 -- `user_id` values (U001, U002...) classified as PERSON [LOW]

**Observed:** DynamoDB `user_id` field with values `U001`–`U010` is classified
as `PERSON` (confidence 0.85, match_rate 0.5) by spaCy NER.

**Root cause:** spaCy's en_core_web_sm NER model reads short uppercase
sequences as potential person name tokens. `U001` pattern triggers the NER
despite being an internal surrogate key with no PII content.

**Impact:** False positive finding in every scan of any table using this
common ID pattern. Inflates findings count and compliance deduction. Does
not cause false negatives on real PII.

**Fix direction (options, pick one):**
1. Add a deny-list pattern in `PIIClassifier`: skip PERSON findings where
   all sample values match `^[A-Z]\d+$` (surrogate key shape).
2. Raise the minimum match_rate threshold for PERSON from 0.3 to 0.5
   (already at 0.5 in this case — so tighten to 0.6 or require column
   name hint to confirm).
3. Add `PERSON` to the column-name-hint required list: only accept PERSON
   classification when the column name contains "name", "first", "last",
   etc. Bare `user_id` / `id` / `uid` columns should never be PERSON.

Option 3 is the cleanest: it aligns with how `classify_column_name()` 
works and avoids tuning numeric thresholds.

**First noted:** SMOKE_TEST_REPORT_v2.md, smoke test v2 (2026-04-25)  
**Severity:** LOW -- false positive, no missed PII  
**Blocking merge:** No (deferred by user after v2 smoke test)

---

## BUG-008 -- xhtml2pdf transitive cairo dependency [LOW]

Investigate `xhtml2pdf`'s transitive cairo dependency. The original selection
rationale (pure Python, no GTK) no longer holds after `svglib` upstream drift:
`xhtml2pdf 0.2.17` -> `svglib >=1.2.1` -> `rlpycairo >=0.4.0` -> `pycairo >=1.20.0`.
On macOS, `pip install` now requires `brew install pkg-config cairo pango libffi`
before the install will succeed. When migrating to WeasyPrint later, this
becomes moot. Until then, document the cairo requirement clearly (done in
`backend/CLAUDE.md` Platform Notes).

**First noted:** macOS dev env setup (2026-04-29)  
**Severity:** LOW -- one-time setup friction, not a runtime issue  
**Blocking merge:** No

---

## TECH-DEBT: datetime.utcnow() → datetime.now(timezone.utc)

Python 3.13 deprecation warning. ~30 sites across the codebase.
One-shot codemod when convenient. No functional impact today;
becomes a hard error in Python 3.14.

**First noted:** Prompt 4 (job queue + scan resilience), 2026-05-05
**Severity:** LOW -- DeprecationWarning noise only
**Blocking merge:** No

---

## UX-DEFER: surface "scheduled run skipped due to in-flight manual scan"

When the scheduler advances next_run_at without enqueueing because
a scan was already running for the connection, surface this in the
UI so customers understand why a tick was missed. Cheap to add —
already logged at INFO level. Wait for a customer to ask.

**First noted:** Prompt 5 (scheduled scans), 2026-05-05
**Severity:** LOW -- diagnostic UX, no functional impact
**Blocking merge:** No

---

## OPS-DEFER: soft-delete archival policy

Soft-deleted scan_schedules and aws_connections accumulate without
bound. Audit_events also accumulate (append-only by design — no
soft-delete). Add a periodic archival job (move to *_archive tables
or hard-delete after N months) before scaling beyond ~10 customers.
For audit_events specifically: estimate ~50k rows/month per active
customer. After 12 months of beta growth this is manageable; beyond
that, consider a 12-month rolling retention with compliance-export-
on-delete to satisfy DPDP audit obligations.

**First noted:** Prompt 5 (scheduled scans), 2026-05-05; expanded in Prompt 7 (audit logs), 2026-05-05
**Severity:** LOW -- table bloat only at small customer counts
**Blocking merge:** No

---

## OPS-DEFER: notifications_dispatched table for idempotency + audit

When "retry notification" or external dispatch APIs land, add a
notifications_dispatched(scan_id, event_type, channel_id, status,
sent_at, error) table with UNIQUE(scan_id, event_type, channel_id) for
idempotency. Audit log in Prompt 7 will start without this; add when a
use case demands it.

**First noted:** Prompt 6 (notifications), 2026-05-05
**Severity:** LOW -- worker logs are sufficient for current scale
**Blocking merge:** No

---

## OPS-DEFER: Slack incoming-webhook rate limiting

Slack throttles incoming webhooks at ~1/sec per app. Bursty simultaneous
scan completions could brown out a channel. Add a per-channel async
send-queue or token-bucket throttle when a customer reports dropped
notifications.

**First noted:** Prompt 6 (notifications), 2026-05-05
**Severity:** LOW -- single-channel throughput limit only at burst
**Blocking merge:** No

---

## TECH-DEFER: fastapi-users login.failed and logout audit events

fastapi-users 15.x lacks on_after_login_failed and on_after_logout
hooks. To capture these audit events we'd need either a custom
login/logout endpoint shim or a Starlette middleware watching for
the relevant routes. The success-side auth.login is the higher-value
signal; add the failure side when security review or compliance
review asks for it.

**First noted:** Prompt 7 (audit logs), 2026-05-05
**Severity:** LOW -- success-side login event captures the main signal
**Blocking merge:** No

---

## OBSERVABILITY-DEFER: error tracking

Removed Sentry pre-deployment to avoid configuration overhead
without production traffic. When deploying, add error tracking —
Sentry, Honeybadger, Bugsnag, or self-hosted GlitchTip are all
viable. The previous integration shape (DSN-guarded init,
org_id/user_id tags via middleware, separate process tags for
api vs worker) was correct; reuse the pattern.

**First noted:** Prompt 7 added Sentry in PR #14; removed in chore/remove-sentry, 2026-05-05
**Severity:** LOW -- not needed pre-deployment; reintroduce when staging exists
**Blocking merge:** No

---

## TECH-DEFER: JSONSchema validation per audit event_type

The audit_events.metadata JSONB column has no schema validation.
Each event_type has an implicit shape documented in code. If the
audit UI starts breaking because a hook site forgot a key, add
JSONSchema validation indexed by event_type. Until then, the
implicit contract is fine.

**First noted:** Prompt 7 (audit logs), 2026-05-05
**Severity:** LOW -- failures are local to the audit UI, easy to spot
**Blocking merge:** No
