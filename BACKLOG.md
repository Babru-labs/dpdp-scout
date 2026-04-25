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
