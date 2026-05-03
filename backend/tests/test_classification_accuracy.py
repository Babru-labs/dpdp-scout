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
from app.classifiers.validators import gstin_check_digit, verhoeff_check_digit


# ---------------------------------------------------------------------------
# Module-scoped classifier comes from conftest.py as `pii_classifier`.
# We alias it locally as `clf` so existing test signatures stay unchanged.
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def clf(pii_classifier) -> PIIClassifier:
    return pii_classifier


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
# Synthetic, Verhoeff-valid. Check digits computed from fixed 11-digit prefixes
# at module load — guarantees self-consistency with the validator.
_AADHAAR_PREFIXES_11 = [
    "23456789012", "34567890123", "45678901234", "56789012345", "67890123456",
    "78901234567", "89012345678", "90123456789", "24681357907", "35792468108",
]
_AADHAAR_NOSEP = [p + str(verhoeff_check_digit(p)) for p in _AADHAAR_PREFIXES_11]
_AADHAAR_SPACES = [f"{a[:4]} {a[4:8]} {a[8:]}" for a in _AADHAAR_NOSEP]
_AADHAAR_HYPHENS = [s.replace(" ", "-") for s in _AADHAAR_SPACES]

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
# Synthetic, GSTN-checksum-valid. Check char computed from fixed 14-char
# prefixes (state code + 5-letter PAN owner + 4 digits + entity letter +
# entity num + 'Z') at module load.
_GSTIN_PREFIXES_14 = [
    "27ABCDE1234F1Z", "07AAGCB5575C1Z", "29ABCDE5678G2Z",
    "19PQRST9012H3Z", "33MNOPB3456L4Z", "09XYZCE1234K5Z",
    "24HIJKH2345N6Z", "06LMNOC6789P7Z", "36QRSTU1234Q8Z",
    "22VWXYA5678R9Z",
]
_GSTIN = [p + gstin_check_digit(p) for p in _GSTIN_PREFIXES_14]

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

# --- Health batch ---

# IND_ABHA_NUMBER — 14 digits, Verhoeff-valid. Computed from 13-digit prefixes.
_ABHA_PREFIXES_13 = [
    "1234567890101", "2345678901202", "3456789012303", "4567890123404",
    "5678901234505", "6789012345606", "7890123456707", "8901234567808",
    "9012345678909", "1357924681012",
]
_ABHA_NUMBERS = [p + str(verhoeff_check_digit(p)) for p in _ABHA_PREFIXES_13]

# IND_ABHA_ADDRESS — username@{abdm,sbx}
_ABHA_ADDRESSES = [
    "rahul.sharma@abdm", "amit.kumar@abdm", "priya.patel@abdm",
    "arjun.reddy@abdm", "nisha.singh@abdm", "vikram.gupta@sbx",
    "ananya.iyer@abdm", "rohan.menon@abdm", "kavita.nair@sbx",
    "sandeep.rao@abdm",
]

# IND_UHID — varied alphanumeric prefixed (a real customer would have many forms)
_UHID = [
    "UHID-A12345678", "MRN-B98765432", "MR-C45678901", "UHIDA1234567B",
    "MRN12345678", "MR987654321", "UHID-X11122233", "MRN-Y22233344",
    "UHID-Z33344455", "MR-Q44455566",
]

# IND_HFR_ID — 12 digits with hyphens (NHA Health Facility Registry)
_HFR_ID = [
    "1234-5678-9012", "2345-6789-0123", "3456-7890-1234", "4567-8901-2345",
    "5678-9012-3456", "6789-0123-4567", "7890-1234-5678", "8901-2345-6789",
    "9012-3456-7890", "0123-4567-8901",
]

# IND_HPR_ID — 14 digits as 4-4-4-2 with hyphens
_HPR_ID = [
    "1234-5678-9012-34", "2345-6789-0123-45", "3456-7890-1234-56",
    "4567-8901-2345-67", "5678-9012-3456-78", "6789-0123-4567-89",
    "7890-1234-5678-90", "8901-2345-6789-01", "9012-3456-7890-12",
    "0123-4567-8901-23",
]

# IND_ICD10 — 4-char-with-period form (the high-confidence pattern)
_ICD10 = [
    "E11.9", "I10.0", "F33.1", "J44.0", "K35.80",
    "M54.5", "N18.4", "C50.1", "G40.9", "B20.0",
]

# IND_PRESCRIPTION_RX — Rx-prefixed
_PRESCRIPTION_RX = [
    "Rx-A123456789", "RX-B234567890", "rx#C345678901", "Rx D456789012",
    "RX:E567890123", "Rx-F678901234", "RX-G789012345", "rx-H890123456",
    "Rx#J901234567", "RX K012345678",
]

# IND_INSURANCE_POLICY — mix of Star Health format and POLICY-prefixed
_INSURANCE_POLICY = [
    "P/123456/12/2024/123456", "P/234567/12/2024/234567", "P/345678/12/2024/345678",
    "P/456789/12/2024/456789", "P/567890/12/2024/567890",
    "POLICY-A123456789BCD", "POL-B234567890CDE", "POLICY#C345678901DEF",
    "POL D456789012EFG", "POLICY-E567890123FGH",
]


# --- Finance batch A ---

# IND_RUPAY — 81/82-prefixed Luhn-valid 16-digit numbers. Generated via
# Luhn check digit so we never commit a real card number.
def _luhn_cd(prefix: str) -> int:
    """Compute Luhn check digit for a numeric prefix (test-helper)."""
    cleaned = prefix
    n = len(cleaned) + 1
    parity = n % 2
    total = 0
    for i, ch in enumerate(cleaned):
        d = int(ch)
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return (10 - total % 10) % 10


_RUPAY_PREFIXES_15 = [
    "810000000000000", "811234567890123", "812345678901234", "813456789012345",
    "814567890123456", "820000000000001", "821234567890123", "822345678901234",
    "823456789012345", "824567890123456",
]
_RUPAY = [p + str(_luhn_cd(p)) for p in _RUPAY_PREFIXES_15]

# IND_UPI_ID — VPAs across a spread of PSPs in IND_UPI_PSPS
_UPI_ID = [
    "rahul.sharma@phonepe", "amit.kumar@paytm", "priya.patel@oksbi",
    "arjun@okhdfcbank", "nisha@okaxis", "vikram@ybl",
    "ananya.iyer@ibl", "rohan@axisbank", "kavita@hdfcbank",
    "sandeep@upi",
]

# IND_UAN — 12-digit Verhoeff-valid. Use prefixes starting with 1 to
# guarantee no Aadhaar collision (Aadhaar regex requires [2-9] first).
_UAN_PREFIXES_11 = [
    "12345678901", "13456789012", "14567890123", "15678901234", "16789012345",
    "17890123456", "18901234567", "19012345678", "11357924681", "12468135790",
]
_UAN = [p + str(verhoeff_check_digit(p)) for p in _UAN_PREFIXES_11]

# IND_DEMAT — NSDL "IN"-prefix form. Strict pattern, no checksum.
_DEMAT = [
    "IN30001234567890", "IN30002345678901", "IN30003456789012",
    "IN30004567890123", "IN30005678901234", "IN30006789012345",
    "IN30007890123456", "IN30008901234567", "IN30009012345678",
    "IN30010123456789",
]

# IND_CVV — 3-digit values (Amex 4-digit handled by separate test)
_CVV = ["123", "456", "789", "234", "567", "890", "012", "345", "678", "901"]


# --- Finance batch B ---

# IND_CIN — public-record CINs (MCA filings; not personal data, safe to commit)
_CIN = [
    "L17110MH1973PLC019786",  # Reliance Industries
    "L22210MH1995PLC084781",  # TCS
    "L85110KA1981PLC013115",  # Infosys
    "L01403MH1908PLC000020",  # Tata Steel
    "L24239MH1968PLC014107",  # Asian Paints
    "L65190MH1994PLC080618",  # HDFC Bank
    "L24232MH1964PLC012869",  # Pidilite
    "L65990MH1990PLC056347",  # Bajaj Finance
    "L65191MH2004PLC148838",  # ICICI Securities
    "L31900MH1945PLC004520",  # Bharat Forge
]

# IND_DIN — 8-digit synthetic
_DIN = ["12345678", "23456789", "34567890", "45678901", "56789012",
        "67890123", "78901234", "89012345", "90123456", "01234567"]

# IND_TAN — 4 letters + 5 digits + 1 letter, structurally valid
_TAN = ["BLRA12345C", "DELA23456D", "MUMB34567E", "BLRC45678F",
        "DELC56789G", "MUMD67890H", "CHEN78901J", "HYDR89012K",
        "KOLR90123L", "PUNE01234M"]

# IND_MUTUAL_FUND_FOLIO — slash-separated form (highest-confidence pattern)
_FOLIO = ["12345678/01", "23456789/02", "34567890/03", "45678901/04",
          "56789012/05", "67890123/06", "78901234/07", "89012345/08",
          "90123456/09", "01234567/10"]

# IND_LIC_POLICY — 9-digit synthetic
_LIC = ["123456789", "234567890", "345678901", "456789012", "567890123",
        "678901234", "789012345", "890123456", "901234567", "012345678"]


# --- Identity gaps batch ---

# IND_RATION_CARD — bare 8-12 digit (context-gated)
_RATION_CARD = ["12345678", "23456789", "34567890", "45678901", "56789012",
                "67890123", "78901234", "89012345", "90123456", "01234567"]

# IND_EPF_ACCOUNT — slash-separated form (highest-confidence)
_EPF_ACCOUNT = ["MH/BAN/0123456/789", "KA/BLR/2345678/123",
                "TN/CHE/3456789/234", "DL/NDL/4567890/345",
                "MH/MUM/5678901/456", "KA/BLR/6789012/567",
                "TN/CHE/7890123/678", "DL/NDL/8901234/789",
                "MH/MUM/9012345/890", "KA/BLR/0123456/901"]

# IND_ESIC — 17-digit (context-gated)
_ESIC = ["12345678901234567", "23456789012345678", "34567890123456789",
         "45678901234567890", "56789012345678901", "67890123456789012",
         "78901234567890123", "89012345678901234", "90123456789012345",
         "01234567890123456"]

# IND_NREGA_JOB_CARD — hyphenated form (highest-confidence)
_NREGA_JOB_CARD = ["MH-01-001-001-001/123", "KA-05-002-002-002/234",
                   "TN-09-003-003-003/345", "DL-03-004-004-004/456",
                   "UP-83-005-005-005/567", "MH-02-006-006-006/678",
                   "KA-12-007-007-007/789", "TN-15-008-008-008/890",
                   "DL-04-009-009-009/901", "UP-50-010-010-010/012"]


# --- DPDP sensitive — gazetteer batch ---

# IND_CASTE — short codes (most common in real schemas)
_CASTE = ["SC", "ST", "OBC", "EWS", "GEN",
          "OBC-A", "OBC-B", "MBC", "SBC", "UR"]

# IND_RELIGION — common religion values
_RELIGION = ["Hindu", "Muslim", "Christian", "Sikh", "Buddhist",
             "Jain", "Parsi", "Hindu", "Muslim", "Sikh"]

# IND_SEXUAL_ORIENTATION — orientation values from the allowlist
_SEXUAL_ORIENTATION = ["Heterosexual", "Homosexual", "Gay", "Lesbian",
                       "Bisexual", "Pansexual", "Asexual", "Queer",
                       "LGBT", "LGBTQ"]

# IND_POLITICAL_AFFILIATION — column-name path only.
# Values themselves never classify (placeholder value-scan pattern).
# AccCase relies on _run_all's classify_column_name fallback.
_POLITICAL_AFFILIATION = ["BJP", "INC", "AAP", "BSP", "SP",
                          "BJP", "INC", "AAP", "BJP", "INC"]

# IND_TRADE_UNION — column-name path only. Same as political affiliation.
_TRADE_UNION = ["AITUC", "INTUC", "BMS", "CITU", "HMS",
                "AITUC", "INTUC", "BMS", "CITU", "HMS"]


# --- DPDP sensitive — context-required batch ---

# IND_BIOMETRIC — column-name only; no value samples needed (recognizer
# placeholder won't match). AccCase relies on _run_all's classify_column_name
# fallback. Use any plausible-looking sample values.
_BIOMETRIC = ["abc123def456", "ffeeddccbbaa", "0123456789ab",
              "fedcba987654", "deadbeef0000", "cafebabe1111",
              "ba5eba111234", "f00d11baadf0", "1337c0debabe", "2222ee11aa00"]

# IND_GENETIC — DNA sequences, valid for context-gated detection
_GENETIC = ["ACGTACGTACGTACGTACGT", "GGCCAATTGGCCAATTGGCC",
            "TTGGAACCTTGGAACCTTGG", "CCAATTGGCCAATTGGCCAA",
            "AAGGCCTTAAGGCCTTAAGG", "TTAACCGGTTAACCGGTTAA",
            "CCGGAATTCCGGAATTCCGG", "GGAATTCCGGAATTCCGGAA",
            "AAGGCCTTAAGGCCTTAAGG", "TTGGCCAATTGGCCAATTGG"]

# IND_DOB — adult DOBs (will continue to be adult-aged for the foreseeable
# future). All ISO format for unambiguous parsing.
_DOB = ["1985-03-15", "1972-08-20", "1990-11-30", "1978-04-22",
        "1982-09-14", "1968-01-30", "1995-07-08", "1989-12-25",
        "1976-05-11", "1980-10-03"]

# IND_CHILDRENS_DATA — minor DOBs. All birth years 2014-2018, so the
# implied age vs the test-pinned reference date 2026-05-04 is 8-12.
# Even without pinning, this stays < 18 until ~2032.
_CHILDRENS_DATA = ["2018-03-15", "2015-08-20", "2014-11-30",
                   "2017-04-22", "2016-09-14", "2018-01-30",
                   "2015-07-08", "2014-12-25", "2017-05-11",
                   "2016-10-03"]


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

    # ---- Health batch ----
    AccCase("abha_number_with_col",        "abha_number",    _ABHA_NUMBERS,          "IND_ABHA_NUMBER"),
    AccCase("abha_number_no_col",          None,             _ABHA_NUMBERS,          "IND_ABHA_NUMBER"),
    AccCase("abha_address_with_col",       "abha_address",   _ABHA_ADDRESSES,        "IND_ABHA_ADDRESS"),
    AccCase("abha_address_no_col",         None,             _ABHA_ADDRESSES,        "IND_ABHA_ADDRESS"),
    AccCase("uhid_with_col",               "patient_id",     _UHID,                  "IND_UHID"),
    AccCase("hfr_id_with_col",             "facility_id",    _HFR_ID,                "IND_HFR_ID"),
    AccCase("hpr_id_with_col",             "doctor_id",      _HPR_ID,                "IND_HPR_ID"),
    AccCase("icd10_with_col",              "diagnosis",      _ICD10,                 "IND_ICD10"),
    AccCase("icd10_no_col",                None,             _ICD10,                 "IND_ICD10"),
    AccCase("prescription_rx_with_col",    "rx_no",          _PRESCRIPTION_RX,       "IND_PRESCRIPTION_RX"),
    AccCase("insurance_policy_with_col",   "policy_no",      _INSURANCE_POLICY,      "IND_INSURANCE_POLICY"),

    # ---- Finance batch A ----
    AccCase("rupay_with_col",              "card_no",        _RUPAY,                 "IND_RUPAY"),
    AccCase("rupay_no_col",                None,             _RUPAY,                 "IND_RUPAY"),
    AccCase("upi_with_col",                "upi_id",         _UPI_ID,                "IND_UPI_ID"),
    AccCase("upi_no_col",                  None,             _UPI_ID,                "IND_UPI_ID"),
    AccCase("uan_with_col",                "uan_no",         _UAN,                   "IND_UAN"),
    # No-col UAN is genuinely ambiguous with IND_HFR_ID (same 12-digit
    # shape, HFR scored 0.9 vs UAN's invalidate_result-only 0.65). UAN
    # detection requires column-name context. Documented limitation.
    AccCase("demat_nsdl_with_col",         "demat_no",       _DEMAT,                 "IND_DEMAT"),
    AccCase("demat_nsdl_no_col",           None,             _DEMAT,                 "IND_DEMAT"),
    AccCase("cvv_with_col",                "cvv",            _CVV,                   "IND_CVV"),

    # ---- Finance batch B ----
    AccCase("cin_with_col",                "cin",            _CIN,                   "IND_CIN"),
    AccCase("cin_no_col",                  None,             _CIN,                   "IND_CIN"),
    AccCase("din_with_col",                "din",            _DIN,                   "IND_DIN"),
    AccCase("tan_with_col",                "tan_no",         _TAN,                   "IND_TAN"),
    AccCase("tan_no_col",                  None,             _TAN,                   "IND_TAN"),
    AccCase("mf_folio_with_col",           "folio_no",       _FOLIO,                 "IND_MUTUAL_FUND_FOLIO"),
    AccCase("mf_folio_no_col",             None,             _FOLIO,                 "IND_MUTUAL_FUND_FOLIO"),
    AccCase("lic_with_col",                "lic_no",         _LIC,                   "IND_LIC_POLICY"),

    # ---- Identity gaps ----
    AccCase("ration_card_with_col",        "ration_card",    _RATION_CARD,           "IND_RATION_CARD"),
    AccCase("epf_account_with_col",        "epf_no",         _EPF_ACCOUNT,           "IND_EPF_ACCOUNT"),
    AccCase("epf_account_no_col",          None,             _EPF_ACCOUNT,           "IND_EPF_ACCOUNT"),
    AccCase("esic_17digit_with_col",       "esic_no",        _ESIC,                  "IND_ESIC"),
    AccCase("nrega_with_col",              "nrega_card",     _NREGA_JOB_CARD,        "IND_NREGA_JOB_CARD"),
    AccCase("nrega_no_col",                None,             _NREGA_JOB_CARD,        "IND_NREGA_JOB_CARD"),

    # ---- DPDP sensitive — gazetteer ----
    AccCase("caste_with_col",              "caste",                _CASTE,               "IND_CASTE"),
    AccCase("religion_with_col",           "religion",             _RELIGION,            "IND_RELIGION"),
    AccCase("sexual_orientation_with_col", "sexual_orientation",   _SEXUAL_ORIENTATION,  "IND_SEXUAL_ORIENTATION"),
    AccCase("political_with_col",          "political_party",      _POLITICAL_AFFILIATION, "IND_POLITICAL_AFFILIATION"),
    AccCase("trade_union_with_col",        "trade_union",          _TRADE_UNION,         "IND_TRADE_UNION"),

    # ---- DPDP sensitive — context-required ----
    AccCase("biometric_with_col",          "biometric_template",   _BIOMETRIC,           "IND_BIOMETRIC"),
    AccCase("genetic_with_col",            "dna_sequence",         _GENETIC,             "IND_GENETIC"),
    AccCase("dob_adult_with_col",          "dob",                  _DOB,                 "IND_DOB"),
    AccCase("childrens_data_with_col",     "dob",                  _CHILDRENS_DATA,      "IND_CHILDRENS_DATA"),
]


# ---------------------------------------------------------------------------
# Helper: run all cases and return detailed results.
#
# Mirrors the orchestrator's two-step resolution:
#   1. classify_sample (value scan + column-as-context boost)
#   2. classify_column_name fallback when classify_sample returns nothing
#      or non-PII. This is how POLITICAL_AFFILIATION / TRADE_UNION are
#      detected at all (they have placeholder value-scan patterns).
# ---------------------------------------------------------------------------
def _run_all(classifier: PIIClassifier) -> List[dict]:
    results = []
    for case in ACCURACY_CASES:
        result = classifier.classify_sample(case.samples, column_name=case.column)
        actual = "None"
        rate = 0.0
        passed = False

        if result is not None and result.is_likely_pii:
            actual = result.entity_type
            rate = result.match_rate
            passed = (
                actual == case.expected_entity and rate >= case.min_match_rate
            )
        elif case.column:
            # Fall back to column-name hint (orchestrator does the same).
            name_hint = classifier.classify_column_name(case.column)
            if name_hint:
                actual = name_hint
                rate = 1.0  # name-hint resolution is binary; record as 1.0
                passed = (name_hint == case.expected_entity)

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
