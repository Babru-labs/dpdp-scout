# Recognizer Inventory — DPDP Scout

Permanent reference for the PII recognition layer. Update this whenever a
recognizer, DPDP rule, sensitivity tier, or strip-list entry changes.

## Overview

- **40 custom Indian recognizers** across 7 thematic batches.
- **9 DPDP rules** in `DPDPRulesEngine.evaluate()`.
- **4 sensitivity tiers**: SENSITIVE_PERSONAL > HIGH > MEDIUM > LOW.
- **Foundation pieces**: `validators.py` (checksum primitives), shared
  conftest fixtures (`analyzer_engine`, `pii_classifier`),
  `scripts/audit_presidio_collisions.py` (Presidio-default collision rates),
  init-time assertion that every recognizer has a sensitivity entry.

## Recognizer Inventory

### Identity (original 9 — HIGH/MEDIUM/LOW)
| Entity | Sensitivity | Detection mode | Checksum | DPDP rule(s) | Notes |
|---|---|---|---|---|---|
| `IND_AADHAAR` | HIGH | regex (12 digits, [2-9] first) | Verhoeff (`validate_result` → 1.0) | sensitive_data_safeguards (Aadhaar-specific) | UIDAI; safer-default tie winner vs UAN |
| `IND_PAN` | HIGH | regex (5L+4D+1L; entity letter ∈ PCHFATBLJG) | structural only | — | |
| `IND_GSTIN` | LOW | regex (15 chars: state+PAN+entity+Z+chk) | GSTN base-36 (`validate_result` → 1.0) | — | LOW because public for registered businesses |
| `IND_VOTER_ID` | MEDIUM | regex (3L+7D) | — | — | EPIC |
| `IND_DRIVING_LICENSE` | MEDIUM | regex (state+RTO+year+number) | — | — | |
| `IND_PHONE` | MEDIUM | regex (+91 prefix or bare 10D start [6-9]) | — | — | |
| `IND_IFSC` | LOW | regex (4L+0+6 alnum) | — | — | Public; PII only when linked to account holder |
| `IND_BANK_ACCOUNT` | HIGH | regex (9-18D) at 0.3 | — | — | Heavy context-gate; loses to all checksummed recognizers |
| `IND_PASSPORT` | HIGH | regex (1L [A-PR-WY] + 7D) | — | — | |

### Health batch (8 — all SENSITIVE_PERSONAL)
| Entity | Sensitivity | Detection mode | Checksum | DPDP rule(s) | Notes |
|---|---|---|---|---|---|
| `IND_ABHA_NUMBER` | SENSITIVE_PERSONAL | regex (14D, with/without separators) | Verhoeff (`validate_result` → 1.0) | health_data_safeguards | NHA / ABDM |
| `IND_ABHA_ADDRESS` | SENSITIVE_PERSONAL | regex (`username@(abdm\|sbx)`) at 0.95 | — | health_data_safeguards | Beats EMAIL_ADDRESS via score + suffix specificity |
| `IND_UHID` | SENSITIVE_PERSONAL | regex (UHID/MRN/MR + 6-12 alnum) at 0.85; bare 6-12D at 0.3 (gated) | — | health_data_safeguards | Hospital records; bare-numeric loses to Aadhaar Verhoeff |
| `IND_HFR_ID` | SENSITIVE_PERSONAL | regex (4-4-4 digit groups) at 0.9 | — | health_data_safeguards | Aadhaar checksum still wins on ambiguous 12-digit |
| `IND_HPR_ID` | SENSITIVE_PERSONAL | regex (4-4-4-2 digit groups) at 0.95 | — | health_data_safeguards | Beats HFR (0.9) on shared 12-digit prefix; loses to ABHA Number checksum |
| `IND_ICD10` | SENSITIVE_PERSONAL | regex (4-char with period at 0.85; 3-char at 0.4 gated) | — | health_data_safeguards | "I10" alone needs context; "E11.9" fires standalone |
| `IND_PRESCRIPTION_RX` | SENSITIVE_PERSONAL | regex (Rx-prefix + 6-14 alnum) at 0.75 | — | health_data_safeguards | |
| `IND_INSURANCE_POLICY` | SENSITIVE_PERSONAL | Star-Health 0.9 / POL-prefix 0.8 / 14D 0.4 (gated) | — | health_data_safeguards | Default SP because column hints favor mediclaim |

### Finance A — payment instruments (5 — HIGH)
| Entity | Sensitivity | Detection mode | Checksum | DPDP rule(s) | Notes |
|---|---|---|---|---|---|
| `IND_RUPAY` | HIGH | regex (BIN 81/82 only) | Luhn (`validate_result` → 1.0) | payment_card_storage | Narrow scope — Presidio CREDIT_CARD covers 60/65/508 |
| `IND_UPI_ID` | HIGH | regex (`username@<curated PSP>`) at 0.95 | — | — | NPCI handles + major fintechs; beats EMAIL_ADDRESS |
| `IND_UAN` | HIGH | regex (12D, with/without separators) at 0.65/0.45 | Verhoeff (**`invalidate_result`** — drops on fail, no clamp on pass) | — | Subordinate to Aadhaar in 12D Verhoeff overlap |
| `IND_DEMAT` | HIGH | NSDL `IN`+14D at 0.95; CDSL bare 16D at 0.4 (gated) | — | — | CDSL form intentionally loses to Luhn-validated CREDIT_CARD |
| `IND_CVV` | HIGH | regex (3D/4D) at 0.2 | — | payment_card_storage | Heavy context-gate; column-name + context boost lifts above 0.5 |

### Finance B — corporate / tax / investment (5 — HIGH)
| Entity | Sensitivity | Detection mode | Checksum | DPDP rule(s) | Notes |
|---|---|---|---|---|---|
| `IND_CIN` | HIGH | regex (21 chars: L\|U+5D+2L+4D+3L+6D) at 0.95 | structural only | — | MCA; structural pattern is highly diagnostic |
| `IND_DIN` | HIGH | regex (8D) at 0.4 | — | — | Director ID; context-gated (8D is everywhere) |
| `IND_TAN` | HIGH | regex (4L+5D+1L) at 0.95 | — | — | Income Tax; distinct from PAN's 5L+4D+1L |
| `IND_MUTUAL_FUND_FOLIO` | HIGH | slash-form 0.7; bare-numeric 0.35 (gated); generic alnum 0.3 (gated) | — | — | Slash form fires without context; others gated |
| `IND_LIC_POLICY` | HIGH | regex (9D at 0.4 / 8D at 0.3) | — | — | Both context-gated; coexists with IND_INSURANCE_POLICY |

### Identity gaps (4 — HIGH)
| Entity | Sensitivity | Detection mode | Checksum | DPDP rule(s) | Notes |
|---|---|---|---|---|---|
| `IND_RATION_CARD` | HIGH | bare 8-12D 0.3 (gated); state-prefix 0.6 | — | — | PDS / NFSA; format varies by state |
| `IND_EPF_ACCOUNT` | HIGH | slash-form 0.95; compact 0.85 | — | — | Distinct from IND_UAN (letters at start) |
| `IND_ESIC` | HIGH | 17D at 0.4 (gated); 10D at 0.35 (gated) | — | — | 10D + `esi_no` column boost beats IND_PHONE 0.65 |
| `IND_NREGA_JOB_CARD` | HIGH | hyphenated 0.9; compact alnum 0.55; bare numeric 0.35 (gated) | — | — | Rural employment |

### DPDP sensitive — gazetteer (5 — SENSITIVE_PERSONAL)
| Entity | Sensitivity | Detection mode | Checksum | DPDP rule(s) | Notes |
|---|---|---|---|---|---|
| `IND_CASTE` | SENSITIVE_PERSONAL | regex (allowlist; phrases 0.4, codes 0.25) gated | — | protected_characteristic_data | "SC"/"ST" etc. need column or context |
| `IND_RELIGION` | SENSITIVE_PERSONAL | regex (allowlist) at 0.3 gated | — | protected_characteristic_data | NRP stripped from spaCy so we can win |
| `IND_SEXUAL_ORIENTATION` | SENSITIVE_PERSONAL | regex (allowlist) at 0.25 gated | — | protected_characteristic_data | "Straight"/"Bi" deliberately omitted (FP-prone) |
| `IND_POLITICAL_AFFILIATION` | SENSITIVE_PERSONAL | placeholder 0.1; column-name only | — | protected_characteristic_data | Party abbrevs (BJP/INC/etc.) collide with too much |
| `IND_TRADE_UNION` | SENSITIVE_PERSONAL | placeholder 0.1; column-name only | — | protected_characteristic_data | Same model as political |

### DPDP sensitive — context-required (4)
| Entity | Sensitivity | Detection mode | Checksum | DPDP rule(s) | Notes |
|---|---|---|---|---|---|
| `IND_BIOMETRIC` | SENSITIVE_PERSONAL | placeholder 0.1; column-name only | — | (HIGH-tier rules via SP bump) | Biometric values are blobs/hashes — no safe regex |
| `IND_GENETIC` | SENSITIVE_PERSONAL | DNA 0.4 (gated); SNP 0.85; chr 0.85 | — | (HIGH-tier rules via SP bump) | SNP/chr fire standalone |
| `IND_DOB` | HIGH | DOB regex (2 formats) at 0.4 + column boost | — | — | Plain adult DOB |
| `IND_CHILDRENS_DATA` | SENSITIVE_PERSONAL | Same DOB regex + age check | **`validate_result` → minor age** clamps to 1.0 | childrens_data | Wins over IND_DOB on minor-aged values; drops on adult |

## Sensitivity Tiers

| Tier | DPDP mapping | Behavior |
|---|---|---|
| `SENSITIVE_PERSONAL` | DPDP S.8(4) heightened safeguards; Constitution Art. 15; sector-specific (DISHA, RBI, etc.) | **Triggers CRITICAL bump in `_rule_unencrypted_personal_data` and `_rule_cross_border_location` when present.** |
| `HIGH` | DPDP S.8 personal data — financial / identity / contact | Triggers HIGH-severity safeguards rules; cross-border review |
| `MEDIUM` | Generally identifying personal data | Triggers HIGH safeguards rule (unencrypted); MEDIUM cross-border |
| `LOW` | Public or low-sensitivity | Doesn't fire most rules; remains in scan reports for completeness |

`SENSITIVITY_TIERS = ("SENSITIVE_PERSONAL", "HIGH", "MEDIUM", "LOW")` is exported from `indian_recognizers.py` for downstream import (rules engine, PDF template, frontend).

## DPDP Rules

| Rule ID | Title | Trigger | Citation | Severity |
|---|---|---|---|---|
| `DPDP-008-4-A` | Personal data in unencrypted storage | finding + `is_encrypted is False` + sensitivity ∈ {SP, HIGH, MEDIUM} | DPDP S.8(4); Rules R.6 | **CRITICAL** if SP, else HIGH |
| `DPDP-008-4-B` | PII in publicly accessible storage | finding + `is_publicly_accessible is True` | DPDP S.8(4) and 8(6); Rules R.7 | **CRITICAL** |
| `DPDP-AADHAAR-01` | Aadhaar UIDAI safeguards | `entity_type == "IND_AADHAAR"` | Aadhaar Act 2016 + DPDP | HIGH |
| `DPDP-HEALTH-01` | Health data Section 8 safeguards | entity ∈ `HEALTH_ENTITIES` | DPDP S.4, 8; DISHA | HIGH |
| `DPDP-PROTECTED-CHAR-01` | Protected-characteristic data | entity ∈ `PROTECTED_CHARACTERISTIC_ENTITIES` | DPDP S.4, 8(4); Constitution Art. 15; Transgender Persons Act | HIGH |
| `DPDP-CHILDREN-01` | Children's data Section 9 obligations | entity ∈ `CHILDRENS_DATA_ENTITIES` | DPDP S.9, 10; Rule R.10; JJ Act §74 | HIGH |
| `DPDP-PAYMENT-01` | RBI Card Storage + PCI-DSS | entity ∈ `PAYMENT_CARD_ENTITIES` | DPDP S.8; RBI Card Storage Framework; PCI-DSS v4.0 R.3.2 | HIGH if CVV, else MEDIUM |
| `DPDP-006-01` | Untagged stores (purpose limitation) | finding + store has no `tags` metadata | DPDP S.5, 6 | MEDIUM |
| `DPDP-016-01` | Cross-border transfer review | finding + region ∉ {ap-south-1, ap-south-2} + sensitivity ∈ {SP, HIGH, MEDIUM} | DPDP S.16; R.14 | **CRITICAL** if SP, else MEDIUM |
| `DPDP-008-4-C` | Unencrypted stores (no PII confirmed; advisory) | unencrypted store with no PII findings | DPDP S.8(4) advisory | LOW |

## Standing Rules / Conventions

### Checksum tie rule
When two recognizers share a regex shape and both want checksum validation, **only ONE uses `validate_result`** (clamps to 1.0 on pass). The other uses `invalidate_result` (drops on fail, no clamp on pass — keeps the pattern's base score). Tie-breaking via registration order does NOT work — Presidio's `analyze()` does not preserve order in results.

Active example: `IND_AADHAAR.validate_result` clamps to 1.0; `IND_UAN.invalidate_result` drops on Verhoeff fail. On 12-digit Verhoeff-valid values, Aadhaar wins (1.0 vs UAN's 0.65). UAN reachable via `column_name="uan_no"` boost or via `classify_column_name` fallback.

### name_hints rules
- **Banned bare common words** as hints: `card`, `account`, `id`, `no`, `number`. Each shadows too many unrelated columns.
- **Use full multi-char tokens**. Prefer `epfno` over `account`; prefer `licpolicy` over `policy`.
- **`classify_column_name` uses longest-match wins** (with iteration order as tiebreak). This resolves shadowings cleanly: a longer specific hint beats a shorter generic one. Implies you can have both `email` and `emailaddress` as hints — the longer one wins for "email_address" columns.

### Score floor
- **spaCy NER tags English column names at ~0.85** (PERSON / LOCATION). Non-checksummed recognizers need base score >= 0.9 to beat NER reliably, OR be intentionally context-gated below the 0.5 detection threshold.
- **classify_sample threshold = 0.5**. Pattern scores below 0.5 only fire when context boost (~0.35) lifts them above. This is the standard column-gating mechanism for entities with high-FP value patterns.

### Separator regex convention
Use `[-:\s]*` (zero-or-more) not `[-:\s]?` (zero-or-one). Real-world inputs often have multi-character separators like `": "` (colon + space).

### Module-level constant style
New recognizers should declare patterns as module-level `*_PATTERNS` constants (with `*_CONTEXT` lists adjacent). The original 9 recognizers use a mix of inline-in-`__init__` and module-level — accepted inconsistency, not refactored.

## Strip List

Removed at `PIIClassifier._build_analyzer()` time:

### Presidio default recognizers
| Name | Why stripped |
|---|---|
| `DateRecognizer` | Aadhaar / DL / phone formats trigger date NER |
| `InAadhaarRecognizer` | Collides with our `IND_AADHAAR` (Verhoeff at 1.0 → non-deterministic tie) |
| `InPanRecognizer` | Collides with our `IND_PAN` |
| `InPassportRecognizer` | Collides with our `IND_PASSPORT` |
| `InVoterRecognizer` | Collides with our `IND_VOTER_ID` |
| `AuAcnRecognizer` | 14% hit rate on 9-digit Indian-shape numerics (LIC/NREGA/employee IDs) |
| `AuTfnRecognizer` | 12% hit rate on 9-digit Indian-shape numerics |
| `AuMedicareRecognizer` | 6% hit rate on 10-digit-starting-[2-6] Indian-shape numerics |

### spaCy NER entities (rebuilt SpacyRecognizer without these)
| Entity | Why stripped |
|---|---|
| `DATE_TIME` | spaCy NER tags Aadhaar / DL / phone formats as DATE_TIME at ~0.85 |
| `NRP` | spaCy NORP (Nationality / Religious / Political) tags every religion / community / party value at 0.85, beating context-gated `IND_RELIGION` / `IND_CASTE` |

### Kept (not stripped) — collision risk acceptable
- `AuAbnRecognizer` — Mod-89 checksum tight enough (0-2% hit on random 11-digit Indian data)
- `CREDIT_CARD` — its Luhn is what we want; we add `IND_RUPAY` only for BIN ranges Presidio misses (81/82)
- `EMAIL_ADDRESS`, `PERSON`, `LOCATION`, `IP_ADDRESS`, `URL`, `US_*` — useful complements

## Audit Script Usage

`backend/scripts/audit_presidio_collisions.py` measures Presidio default recognizer hit rates against random Indian-shape numerics. Run:

```bash
# All shapes, all entities
python -m scripts.audit_presidio_collisions

# Specific shape
python -m scripts.audit_presidio_collisions --shape 9digit --samples 100

# Filter to a prefix
python -m scripts.audit_presidio_collisions --filter UK_
```

**When to run:**
- After bumping `presidio-analyzer` or its model files
- Before adding any new bare-numeric Indian recognizer (audit which Presidio defaults already claim that shape)
- As a sanity check after editing `PIIClassifier._strip_presidio_*_recognizers`

Output is deterministic (RNG seed 42 by default) and renders as a markdown table — paste into PRs / commit messages.

## Known Limitations

| Limitation | Severity | Why accepted | What would change to fix |
|---|---|---|---|
| `demat_account` could route to either IND_DEMAT or IND_BANK_ACCOUNT | LOW | Genuinely ambiguous column name; longest-match resolves to IND_DEMAT (`dematacc` 8 chars > `account` 7 chars), so this is now resolved — kept entry for historical context | None needed |
| `IND_HFR_ID` shadows IND_UAN on bare 12-digit (no col) | LOW | UAN samples without column context can't be distinguished from HFR by shape alone | Drop `_HFR_ID` no-col path or add a UAN-specific heuristic |
| `IND_DEMAT` CDSL bare-16 loses to Luhn-validated CC | INTENTIONAL | A Luhn-valid 16-digit string is overwhelmingly more likely to be a CC than a demat | None — design choice |
| 9-digit values w/o context match `AU_ACN` 14% of the time | RESOLVED | AU_ACN stripped | — |
| Religion / caste values match spaCy `NRP` at 0.85 | RESOLVED | NRP stripped from SpacyRecognizer | — |
| LGBT / LGBTQ self-classify as orientation even bare | INTENTIONAL | Value matches a context word in own recognizer's list, triggering self-boost. Bare LGBT in any text is unambiguously orientation-related | None — defensible policy |
| Single-word adult DOB without column doesn't classify | INTENTIONAL | DOB pattern at 0.4 is below the 0.5 detection threshold without column boost | None — design choice |

## Future Work — next strip candidates

- **`UK_NHS`** — fires at 8-12% on 10-digit Indian-shape numerics. Harmless today (no Indian recognizer competes on 10-digit at score >= 0.85 except IND_PHONE which IS the right answer). Strip when adding any Indian 10-digit recognizer in the future.
- **`AU_ABN`** — currently kept (Mod-89 too tight to collide). Re-audit after Presidio bumps.
- **`MEDICAL_LICENSE`** — Presidio default; not yet collision-tested. Worth checking before adding any Indian medical-license recognizer.
- **Move `PIIClassifier` build to FastAPI lifespan** — currently rebuilt per scan (~1-2s spaCy load + 40 recognizer registrations). Caching at app start would shave that off every scan.
- **Refactor inline-pattern-style original 9 recognizers** to match the module-level-constant style of every later batch. Cosmetic, not functional.
