"""
Classification accuracy regression suite for all Indian PII types.

Covers:
  - Every Indian PII type in realistic field formats
  - With and without column-name context
  - Edge cases (no separator, mixed separators, with/without country code)
  - Regression: DATE_TIME must never win over a stronger Indian PII match

Run standalone:
    pytest tests/test_classification_accuracy.py -v

Run with accuracy report:
    pytest tests/test_classification_accuracy.py -v -s

Goal: >= 95% pass rate across all ACCURACY_CASES.
"""
from dataclasses import dataclass
from typing import List, Optional

import pytest

from app.classifiers.classifier import PIIClassifier


# ---------------------------------------------------------------------------
# Module-scoped classifier — spaCy load is slow; share across all tests
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def clf() -> PIIClassifier:
    return PIIClassifier(confidence_threshold=0.5)


# ---------------------------------------------------------------------------
# Accuracy case registry — each entry is a named scenario
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class AccCase:
    id: str
    column: Optional[str]
    samples: List[str]
    expected_entity: str
    min_match_rate: float = 0.6   # at least 60% of samples must match


# --- IND_AADHAAR samples ---
_AADHAAR_SPACES = [
    "2345 6789 1234", "3456 7890 1235", "4567 8901 2346",
    "5678 9012 3457", "6789 0123 4568", "7890 1234 5679",
    "8901 2345 6780", "9012 3456 7891", "2468 1357 9080",
    "3579 2468 1089",
]
_AADHAAR_HYPHENS = [s.replace(" ", "-") for s in _AADHAAR_SPACES]
_AADHAAR_NOSEP = [s.replace(" ", "") for s in _AADHAAR_SPACES]

# --- IND_PAN samples ---
_PAN = [
    "ABCDE1234F", "PQRST5678G", "XYZCE9012K", "MNOPB3456L",
    "ABCPF7890M", "HIJKH2345N", "LMNOC6789P", "QRSTU1234Q",
    "VWXYA5678R", "BCDEF9012S",
]

# --- IND_PHONE samples ---
_PHONE_PLUS91_NOSPACE = ["+919876543210", "+918765432109", "+917654321098",
                          "+916543210987", "+919123456789", "+918234567890",
                          "+917345678901", "+916456789012", "+919567890123",
                          "+918678901234"]
_PHONE_PLUS91_SPACE = ["+91 9876543210", "+91 8765432109", "+91 7654321098",
                        "+91 6543210987", "+91 9123456789", "+91 8234567890",
                        "+91 7345678901", "+91 6456789012", "+91 9567890123",
                        "+91 8678901234"]
_PHONE_PLUS91_SPACED_NUM = [
    "+91 9876 543210", "+91 8765 432109", "+91 7654 321098",
    "+91 6543 210987", "+91 9123 456789", "+91 8234 567890",
    "+91 7345 678901", "+91 6456 789012", "+91 9567 890123",
    "+91 8678 901234",
]
_PHONE_BARE = ["9876543210", "8765432109", "7654321098", "6543210987",
               "9123456789", "8234567890", "7345678901", "6456789012",
               "9567890123", "8678901234"]

# --- IND_GSTIN samples ---
_GSTIN = [
    "27ABCDE1234F1Z5", "07AAGCB5575C1ZX", "29ABCDE5678G2Z4",
    "19PQRST9012H3Z3", "33MNOPB3456L4Z2", "09XYZCE1234K5Z1",
    "24HIJKH2345N6Z6", "06LMNOC6789P7Z7", "36QRSTU1234Q8Z8",
    "22VWXYA5678R9Z9",
]

# --- IND_IFSC samples ---
_IFSC = [
    "HDFC0001234", "SBIN0001234", "ICIC0001234", "KKBK0001234",
    "UTIB0001234", "PUNB0001234", "BARB0001234", "CNRB0001234",
    "UBIN0001234", "IDIB0001234",
]

# --- IND_VOTER_ID samples ---
_VOTER_ID = [
    "ABC1234567", "DEF2345678", "GHI3456789", "JKL4567890",
    "MNO5678901", "PQR6789012", "STU7890123", "VWX8901234",
    "YZA9012345", "BCD0123456",
]

# --- IND_DRIVING_LICENSE samples ---
_DL_SPACED = [
    "MH 01 2019 1234567", "KA 05 2020 2345678", "DL 03 2021 3456789",
    "TN 09 2018 4567890", "GJ 01 2022 5678901", "MH 02 2017 6789012",
    "UP 83 2019 7890123", "RJ 14 2020 8901234", "WB 02 2021 9012345",
    "AP 09 2022 0123456",
]
_DL_COMPACT = [s.replace(" ", "") for s in _DL_SPACED]

# --- IND_PASSPORT samples ---
_PASSPORT = [
    "A1234567", "B2345678", "C3456789", "E4567890", "G5678901",
    "J6789012", "K7890123", "L8901234", "M9012345", "N0123456",
]


ACCURACY_CASES: List[AccCase] = [
    # ---- IND_AADHAAR ----
    AccCase("aadhaar_spaces_with_col",     "aadhaar_number", _AADHAAR_SPACES,        "IND_AADHAAR"),
    AccCase("aadhaar_hyphens_with_col",    "aadhaar",        _AADHAAR_HYPHENS,       "IND_AADHAAR"),
    AccCase("aadhaar_nosep_with_col",      "uid",            _AADHAAR_NOSEP,         "IND_AADHAAR"),
    AccCase("aadhaar_spaces_no_col",       None,             _AADHAAR_SPACES,        "IND_AADHAAR"),
    AccCase("aadhaar_hyphens_no_col",      None,             _AADHAAR_HYPHENS,       "IND_AADHAAR"),

    # ---- IND_PAN ----
    AccCase("pan_with_col",                "pan_number",     _PAN,                   "IND_PAN"),
    AccCase("pan_lenient_col",             "pan_card",       _PAN,                   "IND_PAN"),
    AccCase("pan_no_col",                  None,             _PAN,                   "IND_PAN"),

    # ---- IND_PHONE ----
    AccCase("phone_plus91_nospace_with_col",  "mobile",    _PHONE_PLUS91_NOSPACE,    "IND_PHONE"),
    AccCase("phone_plus91_space_with_col",    "mobile",    _PHONE_PLUS91_SPACE,      "IND_PHONE"),
    AccCase("phone_plus91_spaced_num",        "phone",     _PHONE_PLUS91_SPACED_NUM, "IND_PHONE"),
    AccCase("phone_bare_with_col",            "contact",   _PHONE_BARE,              "IND_PHONE"),
    AccCase("phone_plus91_no_col",            None,        _PHONE_PLUS91_NOSPACE,    "IND_PHONE"),

    # ---- IND_GSTIN ----
    AccCase("gstin_with_col",              "gstin",          _GSTIN,                 "IND_GSTIN"),
    AccCase("gstin_no_col",                None,             _GSTIN,                 "IND_GSTIN"),

    # ---- IND_IFSC ----
    AccCase("ifsc_with_col",               "ifsc_code",      _IFSC,                  "IND_IFSC"),
    AccCase("ifsc_no_col",                 None,             _IFSC,                  "IND_IFSC"),

    # ---- IND_VOTER_ID ----
    AccCase("voter_id_with_col",           "voter_id",       _VOTER_ID,              "IND_VOTER_ID"),
    AccCase("voter_id_epic_col",           "epic_number",    _VOTER_ID,              "IND_VOTER_ID"),

    # ---- IND_DRIVING_LICENSE ----
    AccCase("dl_spaced_with_col",          "driving_license", _DL_SPACED,            "IND_DRIVING_LICENSE"),
    AccCase("dl_compact_with_col",         "dl_number",      _DL_COMPACT,            "IND_DRIVING_LICENSE"),

    # ---- IND_PASSPORT ----
    AccCase("passport_with_col",           "passport_number", _PASSPORT,             "IND_PASSPORT"),
    AccCase("passport_short_col",          "passport",       _PASSPORT,              "IND_PASSPORT"),

    # ---- DATE_TIME must NOT win over Indian PII ----
    AccCase("aadhaar_not_date_time",       "aadhaar_number", _AADHAAR_SPACES,        "IND_AADHAAR"),
    AccCase("phone_not_date_time",         "mobile",         _PHONE_PLUS91_SPACED_NUM, "IND_PHONE"),
]


# ---------------------------------------------------------------------------
# Helper: run all cases and return detailed results
# ---------------------------------------------------------------------------
def _run_all(classifier: PIIClassifier) -> List[dict]:
    results = []
    for case in ACCURACY_CASES:
        result = classifier.classify_sample(case.samples, column_name=case.column)
        if result is None:
            passed = False
            actual = "None"
            rate = 0.0
        else:
            passed = (
                result.entity_type == case.expected_entity
                and result.match_rate >= case.min_match_rate
            )
            actual = result.entity_type
            rate = result.match_rate
        results.append({
            "id": case.id,
            "expected": case.expected_entity,
            "actual": actual,
            "match_rate": rate,
            "passed": passed,
        })
    return results


def _accuracy(results: List[dict]) -> float:
    return sum(r["passed"] for r in results) / len(results)


# ---------------------------------------------------------------------------
# Omnibus accuracy test — reports the overall percentage
# ---------------------------------------------------------------------------
class TestOverallAccuracy:
    def test_accuracy_at_least_95_percent(self, clf):
        results = _run_all(clf)
        acc = _accuracy(results)

        # Always print the table so -v/-s shows the breakdown
        print(f"\n{'ID':<42} {'EXPECTED':<22} {'ACTUAL':<22} {'RATE':>6}  PASS")
        print("-" * 105)
        for r in results:
            mark = "OK" if r["passed"] else "FAIL"
            print(f"{r['id']:<42} {r['expected']:<22} {r['actual']:<22} {r['match_rate']:>5.2f}  {mark}")
        print("-" * 105)
        print(f"Accuracy: {acc:.1%}  ({sum(r['passed'] for r in results)}/{len(results)} passed)\n")

        assert acc >= 0.95, (
            f"Classifier accuracy {acc:.1%} is below the 95% target.\n"
            f"Failed cases: {[r['id'] for r in results if not r['passed']]}"
        )


# ---------------------------------------------------------------------------
# Per-type tests — individual failures point to the specific PII type
# ---------------------------------------------------------------------------
class TestAadhaarAccuracy:
    def test_formatted_spaces_with_column(self, clf):
        r = clf.classify_sample(_AADHAAR_SPACES, column_name="aadhaar_number")
        assert r is not None and r.entity_type == "IND_AADHAAR", \
            f"Got {r.entity_type if r else None}, expected IND_AADHAAR"

    def test_formatted_hyphens_with_column(self, clf):
        r = clf.classify_sample(_AADHAAR_HYPHENS, column_name="aadhaar")
        assert r is not None and r.entity_type == "IND_AADHAAR", \
            f"Got {r.entity_type if r else None}"

    def test_no_separator_with_column(self, clf):
        r = clf.classify_sample(_AADHAAR_NOSEP, column_name="uid")
        assert r is not None and r.entity_type == "IND_AADHAAR", \
            f"Got {r.entity_type if r else None}"

    def test_not_classified_as_date_time(self, clf):
        r = clf.classify_sample(_AADHAAR_SPACES, column_name="aadhaar_number")
        assert r is None or r.entity_type != "DATE_TIME", \
            "Aadhaar numbers must not be classified as DATE_TIME"

    def test_match_rate_in_bounds(self, clf):
        r = clf.classify_sample(_AADHAAR_SPACES, column_name="aadhaar_number")
        if r is not None:
            assert r.match_rate <= 1.0, f"match_rate={r.match_rate} exceeds 1.0"


class TestPANAccuracy:
    def test_with_column(self, clf):
        r = clf.classify_sample(_PAN, column_name="pan_number")
        assert r is not None and r.entity_type == "IND_PAN", \
            f"Got {r.entity_type if r else None}"

    def test_without_column(self, clf):
        r = clf.classify_sample(_PAN, column_name=None)
        assert r is not None and r.entity_type == "IND_PAN", \
            f"Got {r.entity_type if r else None}"

    def test_high_confidence(self, clf):
        r = clf.classify_sample(_PAN, column_name="pan_number")
        assert r is not None and r.confidence >= 0.85, \
            f"PAN confidence {r.confidence if r else 0} too low"


class TestPhoneAccuracy:
    def test_plus91_no_space_with_col(self, clf):
        r = clf.classify_sample(_PHONE_PLUS91_NOSPACE, column_name="mobile")
        assert r is not None and r.entity_type == "IND_PHONE", \
            f"Got {r.entity_type if r else None}"

    def test_plus91_space_after_cc_with_col(self, clf):
        r = clf.classify_sample(_PHONE_PLUS91_SPACE, column_name="mobile")
        assert r is not None and r.entity_type == "IND_PHONE", \
            f"Got {r.entity_type if r else None}"

    def test_plus91_spaced_number_with_col(self, clf):
        """'+91 9876 543210' format — space inside the 10-digit number."""
        r = clf.classify_sample(_PHONE_PLUS91_SPACED_NUM, column_name="phone")
        assert r is not None and r.entity_type == "IND_PHONE", \
            f"Got {r.entity_type if r else None}"

    def test_bare_10_digit_with_col(self, clf):
        r = clf.classify_sample(_PHONE_BARE, column_name="contact")
        assert r is not None and r.entity_type == "IND_PHONE", \
            f"Got {r.entity_type if r else None}"

    def test_not_classified_as_date_time(self, clf):
        r = clf.classify_sample(_PHONE_PLUS91_SPACED_NUM, column_name="mobile")
        assert r is None or r.entity_type != "DATE_TIME", \
            "Phone numbers must not be classified as DATE_TIME"


class TestGSTINAccuracy:
    def test_with_column(self, clf):
        r = clf.classify_sample(_GSTIN, column_name="gstin")
        assert r is not None and r.entity_type == "IND_GSTIN", \
            f"Got {r.entity_type if r else None}"

    def test_without_column(self, clf):
        r = clf.classify_sample(_GSTIN, column_name=None)
        assert r is not None and r.entity_type == "IND_GSTIN", \
            f"Got {r.entity_type if r else None}"


class TestIFSCAccuracy:
    def test_with_column(self, clf):
        r = clf.classify_sample(_IFSC, column_name="ifsc_code")
        assert r is not None and r.entity_type == "IND_IFSC", \
            f"Got {r.entity_type if r else None}"

    def test_without_column(self, clf):
        r = clf.classify_sample(_IFSC, column_name=None)
        assert r is not None and r.entity_type == "IND_IFSC", \
            f"Got {r.entity_type if r else None}"


class TestVoterIDAccuracy:
    def test_with_column(self, clf):
        r = clf.classify_sample(_VOTER_ID, column_name="voter_id")
        assert r is not None and r.entity_type == "IND_VOTER_ID", \
            f"Got {r.entity_type if r else None}"

    def test_epic_column(self, clf):
        r = clf.classify_sample(_VOTER_ID, column_name="epic_number")
        assert r is not None and r.entity_type == "IND_VOTER_ID", \
            f"Got {r.entity_type if r else None}"


class TestDrivingLicenseAccuracy:
    def test_spaced_format_with_col(self, clf):
        r = clf.classify_sample(_DL_SPACED, column_name="driving_license")
        assert r is not None and r.entity_type == "IND_DRIVING_LICENSE", \
            f"Got {r.entity_type if r else None}"

    def test_compact_format_with_col(self, clf):
        r = clf.classify_sample(_DL_COMPACT, column_name="dl_number")
        assert r is not None and r.entity_type == "IND_DRIVING_LICENSE", \
            f"Got {r.entity_type if r else None}"


class TestPassportAccuracy:
    def test_with_column(self, clf):
        r = clf.classify_sample(_PASSPORT, column_name="passport_number")
        assert r is not None and r.entity_type == "IND_PASSPORT", \
            f"Got {r.entity_type if r else None}"

    def test_match_rate(self, clf):
        r = clf.classify_sample(_PASSPORT, column_name="passport")
        assert r is not None and r.match_rate >= 0.6, \
            f"Passport match_rate={r.match_rate if r else 0} too low"
