"""
12-digit collision matrix for classify_sample.

Background — May 2026 AWS smoke test found e2e_seed.py generated
Verhoeff-INVALID Aadhaars. The Aadhaar recognizer correctly dropped
them via validate_result(); IND_HFR_ID (no checksum, base score 0.9)
then claimed all 60 values, producing a false-positive DPDP-HEALTH-01
gap on a non-healthcare CRM. The recognizer was right; the fixture
was wrong.

This file pins the resolution behavior of classify_sample on the
crowded 12-digit shape across IND_AADHAAR / IND_UAN / IND_HFR_ID /
IND_UHID / IND_NREGA_JOB_CARD / IND_MUTUAL_FUND_FOLIO /
IND_BANK_ACCOUNT / IND_RATION_CARD. We exercise the full pipeline
(column-name context injection -> analyzer -> per-value voting),
not analyzer.analyze() directly, because classify_sample is the
production hot path.

Future intentional changes (raising HFR_ID's score, adding a
column-name override in the orchestrator, etc.) will require
updating this file — that's the point.
"""
from __future__ import annotations

import pytest

from app.classifiers.classifier import PIIClassifier
from app.classifiers.validators import generate_valid_aadhaar


# ---------------------------------------------------------------------------
# Fixtures: a single shared classifier (expensive to build) + canonical
# Verhoeff-valid Aadhaar in three formats.
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def classifier() -> PIIClassifier:
    return PIIClassifier(confidence_threshold=0.5)


AADHAAR_RAW = generate_valid_aadhaar("23456789012")   # "234567890124"
AADHAAR_SPACED = f"{AADHAAR_RAW[:4]} {AADHAAR_RAW[4:8]} {AADHAAR_RAW[8:]}"
AADHAAR_HYPHENATED = f"{AADHAAR_RAW[:4]}-{AADHAAR_RAW[4:8]}-{AADHAAR_RAW[8:]}"

# Sequential digit-roll — 12 digits starting with 2-9, but Verhoeff-INVALID.
# This is exactly the shape that masqueraded as IND_HFR_ID in the May 2026
# AWS smoke test.
INVALID_12_SPACED = "2345 6789 0123"
INVALID_12_RAW = "234567890123"

# Plain 12-digit numerics with no aadhaar prefix constraint, used for
# HFR/UHID-context cases where we don't want the Aadhaar regex to compete.
HFR_SHAPED_SPACED = "1234 5678 9012"
HFR_SHAPED_RAW = "123456789012"


def _samples(value: str, n: int = 10) -> list[str]:
    return [value] * n


# ---------------------------------------------------------------------------
# Group A — Valid Aadhaar wins regardless of separator format.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "column_name,value",
    [
        ("aadhaar_number", AADHAAR_SPACED),
        ("aadhaar",        AADHAAR_RAW),
        ("aadhaar_number", AADHAAR_HYPHENATED),
        ("uid",            AADHAAR_SPACED),
        ("aadhaar_no",     AADHAAR_RAW),
    ],
    ids=["aadhaar_number+spaced", "aadhaar+raw", "aadhaar_number+hyphenated",
         "uid+spaced", "aadhaar_no+raw"],
)
def test_valid_aadhaar_with_aadhaar_column_wins(classifier, column_name, value):
    """Verhoeff-valid 12-digit + an Aadhaar-naming column must classify as
    IND_AADHAAR. validate_result clamps to 1.0; column context boost
    reinforces. This is the golden path that customers expect."""
    result = classifier.classify_sample(
        samples=_samples(value), column_name=column_name,
    )
    assert result is not None, f"Expected a classification for {column_name!r}={value!r}"
    assert result.entity_type == "IND_AADHAAR", (
        f"Expected IND_AADHAAR for {column_name!r}={value!r}, got {result.entity_type}"
    )
    assert result.confidence >= 0.85


# ---------------------------------------------------------------------------
# Group B — Valid Aadhaar still wins on generic-numeric column names.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "column_name,value",
    [
        ("id",         AADHAAR_SPACED),
        ("ref",        AADHAAR_SPACED),
        ("account_no", AADHAAR_RAW),
        ("patient_id", AADHAAR_RAW),
    ],
    ids=["id", "ref", "account_no", "patient_id"],
)
def test_valid_aadhaar_with_generic_column_still_wins(classifier, column_name, value):
    """Even with a generic column name, Verhoeff-valid 12-digit values
    must classify as IND_AADHAAR. The Verhoeff clamp to 1.0 dominates
    competing recognizers (UHID/HFR/etc.) that lack a checksum.

    `patient_id` is included as a regression — it's listed in IND_UHID's
    column-name hints, but the sample classifier (which only sees the
    column name as text context, not as a hint dict) does not let UHID's
    weak context boost beat Aadhaar's clamped score."""
    result = classifier.classify_sample(
        samples=_samples(value), column_name=column_name,
    )
    assert result is not None
    assert result.entity_type == "IND_AADHAAR", (
        f"Expected IND_AADHAAR for {column_name!r}={value!r}, got {result.entity_type}"
    )


# ---------------------------------------------------------------------------
# Group C — UAN-y column with a Verhoeff-valid 12-digit value.
#
# Invariant pinned: the result is one of {IND_AADHAAR, IND_UAN}, never
# IND_HFR_ID / IND_UHID / IND_NREGA_JOB_CARD / etc. We deliberately do
# NOT pin which of the two wins because both score 1.0 (Aadhaar via
# validate_result clamp, UAN via context boost) and Presidio's analyze()
# returns ties in non-deterministic order across processes — see the
# UANRecognizer class docstring for the longer explanation. Per the
# codebase's documented design ("the safer compliance posture"), either
# winner is acceptable: both route into Aadhaar-class duties under DPDP.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "column_name,value",
    [
        ("uan",        AADHAAR_SPACED),
        ("uan",        AADHAAR_RAW),
        ("uan_no",     AADHAAR_RAW),
        ("uan_number", AADHAAR_RAW),
        ("uan_number", AADHAAR_SPACED),
    ],
    ids=["uan+spaced", "uan+raw", "uan_no+raw",
         "uan_number+raw", "uan_number+spaced"],
)
def test_uan_column_with_valid_12digit_resolves_to_aadhaar_or_uan(
    classifier, column_name, value,
):
    """A UAN-y column with a Verhoeff-valid 12-digit value MUST classify
    as one of IND_AADHAAR or IND_UAN — never as HFR_ID, UHID, or any
    other 12-digit competitor.

    Both AADHAAR and UAN score 1.0 on this input (Aadhaar via Verhoeff
    clamp; UAN via context boost). Presidio's tie ordering is
    process-non-deterministic, so we pin the SET, not the specific
    winner. This is acceptable per UANRecognizer's design comment:
    'Aadhaar still wins ambiguous 12-digit input — the safer compliance
    posture per the spec.' Either outcome routes into Aadhaar-class
    DPDP duties.

    What this test guards against: a future change quietly letting
    HFR_ID, UHID, or another no-checksum recognizer win this tie. That
    would re-introduce the May 2026 misclassification."""
    result = classifier.classify_sample(
        samples=_samples(value), column_name=column_name,
    )
    assert result is not None, f"Expected a classification for {column_name!r}={value!r}"
    assert result.entity_type in {"IND_AADHAAR", "IND_UAN"}, (
        f"Expected IND_AADHAAR or IND_UAN for {column_name!r}={value!r}, "
        f"got {result.entity_type} (score {result.confidence}). A no-checksum "
        f"recognizer winning this tie is the May 2026 regression."
    )
    assert result.confidence >= 0.99


# ---------------------------------------------------------------------------
# Group D — Health recognizers win on their own column hints.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "column_name,value,expected",
    [
        ("hfr_id",      HFR_SHAPED_SPACED, "IND_HFR_ID"),
        ("hfr_id",      HFR_SHAPED_RAW,    "IND_HFR_ID"),
        ("facility_id", HFR_SHAPED_RAW,    "IND_HFR_ID"),
        # uhid + Verhoeff-valid Aadhaar shape: UHID context boost is strong
        # enough to beat Aadhaar's clamp on this column name. Pinned;
        # changing this means we've changed how UHID context interacts
        # with Aadhaar's checksum win.
        ("uhid",        AADHAAR_RAW,       "IND_UHID"),
    ],
    ids=["hfr_id+spaced", "hfr_id+raw", "facility_id+raw", "uhid+aadhaar_raw"],
)
def test_health_column_hints_win(classifier, column_name, value, expected):
    """Strong health-id column hints win on 12-digit values. HFR_ID has
    no checksum so it stays at base 0.9 + context — that's enough to
    beat the no-Aadhaar-shape values. UHID with Aadhaar-shaped value
    is a documented edge case where UHID's column boost wins."""
    result = classifier.classify_sample(
        samples=_samples(value), column_name=column_name,
    )
    assert result is not None
    assert result.entity_type == expected, (
        f"Expected {expected} for {column_name!r}={value!r}, got {result.entity_type}"
    )


# ---------------------------------------------------------------------------
# Group E — Invalid-checksum 12-digit values surface the next-highest
# scoring recognizer (current behavior — pinned).
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "column_name,value",
    [
        ("aadhaar_number", INVALID_12_SPACED),
        ("aadhaar",        INVALID_12_RAW),
        ("uan",            INVALID_12_SPACED),
        ("uan_number",     INVALID_12_RAW),
    ],
    ids=["aadhaar_number+invalid_spaced", "aadhaar+invalid_raw",
         "uan+invalid_spaced", "uan_number+invalid_raw"],
)
def test_invalid_checksum_12digit_falls_through_to_hfr(classifier, column_name, value):
    """When the column is named 'aadhaar_number' (or similar) but the
    values fail Verhoeff, classify_sample returns whatever the
    next-highest scoring recognizer is — currently IND_HFR_ID at 0.9.

    This is correct in spirit: we shouldn't claim invalid data is real
    Aadhaar PII when the checksum disproves it. The orchestrator does
    NOT use classify_column_name as a fallback override today (it only
    stashes the hint in evidence). A future enhancement may surface
    'naming mismatch' as its own signal — but it should be a deliberate
    decision, not an accidental override.

    Pinned here as the May 2026 smoke-test failure mode: the value
    shape claims Aadhaar-ness, the recognizer correctly disagrees, and
    HFR_ID claims the leftover. The fix that landed alongside this test
    was to make the seed data Verhoeff-valid; this test ensures we
    notice if we ever silently change the fallback."""
    result = classifier.classify_sample(
        samples=_samples(value), column_name=column_name,
    )
    # Two acceptable outcomes:
    #   - IND_HFR_ID (the documented winner today)
    #   - None (if any future change drops HFR_ID's score below threshold)
    # Either is a defensible posture; we pin against silently flipping
    # to a NEW recognizer that lacks a checksum.
    if result is None:
        return
    assert result.entity_type in {"IND_HFR_ID"}, (
        f"Unexpected fallback for {column_name!r}={value!r}: "
        f"got {result.entity_type} (score {result.confidence}). "
        f"If this is intentional, update the test."
    )


# ---------------------------------------------------------------------------
# Group F — End-to-end smoke: the actual seed data must classify as Aadhaar.
# This is the regression for the bug we just fixed — kept tight and direct.
# ---------------------------------------------------------------------------
def test_e2e_seed_aadhaar_values_classify_as_aadhaar(classifier):
    """The 20 seed Aadhaar values from e2e_seed.py must classify as
    IND_AADHAAR with confidence 1.0. If this fails, the seed data has
    drifted out of Verhoeff validity — re-run generate_valid_aadhaar
    on the prefixes."""
    # Import is intentionally local to keep e2e_seed.py's boto3 import
    # off the test suite's hot path when this test isn't selected.
    from e2e_seed import ROWS

    samples = [r["aadhaar_number"] for r in ROWS]
    result = classifier.classify_sample(samples=samples, column_name="aadhaar_number")
    assert result is not None
    assert result.entity_type == "IND_AADHAAR"
    assert result.confidence >= 0.99
    # Every single seed value must vote for IND_AADHAAR.
    assert result.sample_matches == len(ROWS), (
        f"Only {result.sample_matches}/{len(ROWS)} seed Aadhaars classified "
        f"as IND_AADHAAR — regenerate the seed prefixes."
    )
