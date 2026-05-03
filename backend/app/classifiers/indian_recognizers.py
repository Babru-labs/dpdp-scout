"""
Indian PII Recognizers for DPDP Act compliance.

Extends Microsoft Presidio with India-specific personal data patterns.
These are the "sensitive personal data" categories relevant under the
DPDP Act 2023 and DPDP Rules 2025.

Key insight: global tools (Presidio defaults, AWS Comprehend, Nightfall)
catch US/EU patterns well but miss Aadhaar, PAN, GSTIN, VoterID, Driving
License, Indian phone formats, and IFSC codes. This is the wedge.
"""
# Presidio predefined entity names (audited 2026-05-04) — do not collide:
#   AGE, AU_ABN, AU_ACN, AU_MEDICARE, AU_TFN, CREDIT_CARD, CRYPTO,
#   DATE_TIME, EMAIL, EMAIL_ADDRESS, IBAN_CODE, ID, IN_AADHAAR, IN_PAN,
#   IN_PASSPORT, IN_VEHICLE_REGISTRATION, IN_VOTER, IP_ADDRESS, LOCATION,
#   MEDICAL_LICENSE, NRP, ORGANIZATION, PERSON, PHONE_NUMBER, SG_NRIC_FIN,
#   UK_NHS, URL, US_BANK_NUMBER, US_DRIVER_LICENSE, US_ITIN, US_PASSPORT,
#   US_SSN
# Our convention is IND_* (three letters), NOT IN_* (Presidio's two-letter
# India prefix). The IN_* recognizers are stripped in classifier.py — see
# PIIClassifier._strip_presidio_indian_recognizers.
import re
from datetime import date, datetime
from typing import Optional

from presidio_analyzer import Pattern, PatternRecognizer

from app.classifiers.validators import gstin_check, verhoeff_check


# Ordered tiers for sensitivity classification, highest first. Other modules
# (rules engine, PDF template, frontend) import this to stay in sync.
# SENSITIVE_PERSONAL is reserved for DPDP-Act sensitive categories (health,
# biometric/genetic, children's data, financial-account-with-credentials,
# caste/religion/sexual-orientation). HIGH/MEDIUM/LOW are general PII tiers.
SENSITIVITY_TIERS = ("SENSITIVE_PERSONAL", "HIGH", "MEDIUM", "LOW")


# ---------------------------------------------------------------------------
# Aadhaar: 12 digits, often formatted as XXXX XXXX XXXX or XXXX-XXXX-XXXX
# Under DPDP Act + UIDAI Regulations, Aadhaar is especially sensitive.
# ---------------------------------------------------------------------------
AADHAAR_PATTERNS = [
    Pattern(
        # Negative lookbehind prevents a false match on Indian phone numbers
        # in +91XXXXXXXXXX format: `+919XXXXXXXXX` = 12 digits starting with 9,
        # which satisfies the Aadhaar digit constraints.
        name="aadhaar_with_separator",
        regex=r"(?<!\+)\b[2-9]\d{3}[\s\-]?\d{4}[\s\-]?\d{4}\b",
        score=0.95,  # raised from 0.85 so context boost reaches 1.0 reliably
    ),
    Pattern(
        name="aadhaar_no_separator",
        regex=r"(?<!\+)\b[2-9]\d{11}\b",
        score=0.75,
    ),
]

AADHAAR_CONTEXT = [
    "aadhaar", "aadhar", "uid", "uidai", "आधार",
    "enrolment", "enrollment",
]


class AadhaarRecognizer(PatternRecognizer):
    """Recognizes Indian Aadhaar numbers.

    First digit cannot be 0 or 1 per UIDAI spec, hence [2-9] in the regex.
    Final filter: Verhoeff checksum via validate_result() — drops any
    12-digit candidate whose check digit doesn't pass.
    """
    def __init__(self):
        super().__init__(
            supported_entity="IND_AADHAAR",
            patterns=AADHAAR_PATTERNS,
            context=AADHAAR_CONTEXT,
            supported_language="en",
        )

    def validate_result(self, pattern_text: str) -> bool | None:
        digits = re.sub(r"[\s\-]", "", pattern_text)
        if len(digits) != 12 or not digits.isdigit():
            return None  # leave non-12-digit matches to the regex's own constraint
        return verhoeff_check(digits)


# ---------------------------------------------------------------------------
# PAN: ABCDE1234F — 5 letters, 4 digits, 1 letter
# 4th letter encodes entity type (P=individual, C=company, H=HUF, etc.)
# ---------------------------------------------------------------------------
PAN_PATTERNS = [
    Pattern(
        name="pan_standard",
        regex=r"\b[A-Z]{3}[PCHFATBLJG][A-Z]\d{4}[A-Z]\b",
        score=0.9,
    ),
    Pattern(
        name="pan_lenient",
        regex=r"\b[A-Z]{5}\d{4}[A-Z]\b",
        score=0.75,
    ),
]

PAN_CONTEXT = ["pan", "permanent account number", "income tax", "pan card"]


class PANRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_PAN",
            patterns=PAN_PATTERNS,
            context=PAN_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# GSTIN: 15 chars — state code (2) + PAN (10) + entity (1) + Z + checksum
# ---------------------------------------------------------------------------
GSTIN_PATTERNS = [
    Pattern(
        name="gstin",
        regex=r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b",
        score=0.95,
    ),
]

GSTIN_CONTEXT = ["gstin", "gst", "goods and services tax"]


class GSTINRecognizer(PatternRecognizer):
    """Recognizes Indian GSTIN. Final filter is the GSTN base-36 checksum
    via validate_result() — drops candidates that look like GSTINs but
    don't pass the published check-digit algorithm."""
    def __init__(self):
        super().__init__(
            supported_entity="IND_GSTIN",
            patterns=GSTIN_PATTERNS,
            context=GSTIN_CONTEXT,
            supported_language="en",
        )

    def validate_result(self, pattern_text: str) -> bool | None:
        cleaned = re.sub(r"[\s\-]", "", pattern_text).upper()
        if len(cleaned) != 15 or not cleaned.isalnum():
            return None
        return gstin_check(cleaned)


# ---------------------------------------------------------------------------
# Voter ID (EPIC): 3 letters + 7 digits
# ---------------------------------------------------------------------------
VOTER_ID_PATTERNS = [
    Pattern(
        name="voter_id",
        regex=r"\b[A-Z]{3}\d{7}\b",
        score=0.75,
    ),
]

VOTER_ID_CONTEXT = ["voter", "epic", "election", "voter id", "electoral"]


class VoterIDRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_VOTER_ID",
            patterns=VOTER_ID_PATTERNS,
            context=VOTER_ID_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# Driving License: state code (2) + RTO (2) + year (4) + number (7)
# Format varies by state; common patterns below.
# ---------------------------------------------------------------------------
DL_PATTERNS = [
    Pattern(
        name="dl_with_separator",
        regex=r"\b[A-Z]{2}[\s\-]?\d{2}[\s\-]?\d{4}[\s\-]?\d{7}\b",
        score=0.8,
    ),
    Pattern(
        name="dl_compact",
        regex=r"\b[A-Z]{2}\d{13}\b",
        score=0.7,
    ),
]

DL_CONTEXT = ["driving license", "driving licence", "dl", "rto"]


class DrivingLicenseRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_DRIVING_LICENSE",
            patterns=DL_PATTERNS,
            context=DL_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# Indian mobile: +91 followed by 10 digits starting with 6-9
# ---------------------------------------------------------------------------
IND_PHONE_PATTERNS = [
    Pattern(
        # Matches +91/0091/91 followed by 10-digit Indian mobile.
        # Allows one optional space or hyphen inside the 10-digit number
        # (e.g. "+91 9876 543210", "+91 987 6543210") as well as no separator.
        name="ind_mobile_with_country_code",
        regex=r"(?:\+91|0091|91)[\s\-]?[6-9]\d{2,4}[\s\-]?\d{5,7}\b",
        score=0.9,
    ),
    Pattern(
        name="ind_mobile_bare",
        regex=r"\b[6-9]\d{9}\b",
        score=0.65,
    ),
]

IND_PHONE_CONTEXT = ["mobile", "phone", "contact", "whatsapp", "tel", "cell"]


class IndianPhoneRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_PHONE",
            patterns=IND_PHONE_PATTERNS,
            context=IND_PHONE_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IFSC: AAAA0XXXXXX — 4 letters + 0 + 6 alphanumeric
# Used for bank transfers; sensitive when linked to account holder.
# ---------------------------------------------------------------------------
IFSC_PATTERNS = [
    Pattern(
        name="ifsc",
        regex=r"\b[A-Z]{4}0[A-Z0-9]{6}\b",
        score=0.9,
    ),
]


class IFSCRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_IFSC",
            patterns=IFSC_PATTERNS,
            context=["ifsc", "bank", "branch"],
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# Indian bank account numbers — variable length (9-18 digits)
# High false positive rate; rely heavily on context.
# ---------------------------------------------------------------------------
class IndianBankAccountRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_BANK_ACCOUNT",
            patterns=[
                Pattern(
                    name="bank_account",
                    regex=r"\b\d{9,18}\b",
                    score=0.3,  # low base; context boosts
                )
            ],
            context=["account", "a/c", "bank account", "account number", "savings"],
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# Passport: 1 letter + 7 digits (Indian passport)
# ---------------------------------------------------------------------------
class IndianPassportRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_PASSPORT",
            patterns=[
                Pattern(
                    name="passport",
                    regex=r"\b[A-PR-WY][1-9]\d{6}\b",
                    score=0.75,
                )
            ],
            context=["passport", "passport number", "passport no"],
            supported_language="en",
        )


# ===========================================================================
# Health batch — DPDP Section 8 sensitive personal data.
# ABDM (Ayushman Bharat Digital Mission) identifiers, hospital records,
# medical codes, prescriptions, and insurance policy numbers.
# All entities below are SENSITIVE_PERSONAL.
# ===========================================================================

# ---------------------------------------------------------------------------
# IND_ABHA_NUMBER — Ayushman Bharat Health Account (NHA / ABDM, 14 digits)
# Verhoeff-validated, same as Aadhaar but length 14, not 12.
# ---------------------------------------------------------------------------
ABHA_NUMBER_PATTERNS = [
    Pattern(
        name="abha_number_with_separator",
        regex=r"\b\d{2}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b",
        score=0.85,
    ),
    Pattern(
        name="abha_number_no_separator",
        regex=r"\b\d{14}\b",
        score=0.55,  # high-FP without context; Verhoeff weeds out
    ),
]

ABHA_NUMBER_CONTEXT = [
    "abha", "abha number", "abha id", "ayushman bharat",
    "health id", "healthid", "abdm", "ndhm",
]


class ABHANumberRecognizer(PatternRecognizer):
    """ABHA Number — 14-digit Verhoeff-validated identifier from NHA/ABDM.

    Length distinguishes from Aadhaar (12 digits): a Verhoeff-valid 12-digit
    string can never satisfy this recognizer's length check.
    """
    def __init__(self):
        super().__init__(
            supported_entity="IND_ABHA_NUMBER",
            patterns=ABHA_NUMBER_PATTERNS,
            context=ABHA_NUMBER_CONTEXT,
            supported_language="en",
        )

    def validate_result(self, pattern_text: str) -> bool | None:
        digits = re.sub(r"[\s\-]", "", pattern_text)
        if len(digits) != 14 or not digits.isdigit():
            return None
        return verhoeff_check(digits)


# ---------------------------------------------------------------------------
# IND_ABHA_ADDRESS — username@{abdm,sbx} (PHR address)
# Username: 8-18 chars, lowercase letters/digits/dots/underscores, must
# start with a letter, must not end with a dot. (We don't enforce the
# "no consecutive dots" rule — it requires a more complex regex and the
# false-positive cost is low.)
# ---------------------------------------------------------------------------
ABHA_ADDRESS_PATTERNS = [
    Pattern(
        name="abha_address",
        # Score rationale: must beat Presidio's EMAIL_ADDRESS (~0.95). The
        # @abdm / @sbx suffix anchor is structurally diagnostic — no real
        # email lives there — so 0.95 is justified. See test
        # test_abha_address_wins_over_email for the head-to-head.
        regex=r"\b[a-z][a-z0-9._]{6,16}[a-z0-9]@(?:abdm|sbx)\b",
        score=0.95,
    ),
]

ABHA_ADDRESS_CONTEXT = ["abha address", "phr address", "abha_address", "phr"]


class ABHAAddressRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_ABHA_ADDRESS",
            patterns=ABHA_ADDRESS_PATTERNS,
            context=ABHA_ADDRESS_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_UHID — Hospital Unique Health Identification number (no national spec)
# Format varies wildly by hospital; rely on context + low-score numeric.
# ---------------------------------------------------------------------------
UHID_PATTERNS = [
    Pattern(
        # UHID/MRN/MR prefixed, e.g. "MRN-A12345678", "UHID 123456",
        # "UHID: A12345678" (colon AND space). Use * not ? on the separator
        # class so multi-char separators (": ", " - ") work.
        name="uhid_prefixed",
        regex=r"\b(?:UHID|MRN|MR)[-:\s]*[A-Z0-9]{6,12}\b",
        score=0.85,
    ),
    Pattern(
        # Bare numeric — only useful with column-name boost. Will collide
        # with Aadhaar (12-digit Verhoeff wins at 1.0) and bank accounts.
        # Score 0.3 keeps it intentionally weak.
        name="uhid_numeric",
        regex=r"\b\d{6,12}\b",
        score=0.3,
    ),
]

UHID_CONTEXT = [
    "uhid", "mrn", "medical record", "patient id", "hospital id",
    "med rec", "patient_id",
]


class UHIDRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_UHID",
            patterns=UHID_PATTERNS,
            context=UHID_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_HFR_ID — Health Facility Registry ID (NHA, 12 digits, no public checksum)
# Same digit count as Aadhaar — Aadhaar's checksum-validated 1.0 wins by
# default; HFR only wins via column-name / context disambiguation.
# ---------------------------------------------------------------------------
HFR_ID_PATTERNS = [
    Pattern(
        # Spec asked for 0.6, but at that score spaCy NER tags either the
        # column name ("facility_id" → PERSON 0.85) or the digit string
        # itself, and wins. 0.9 reliably beats spaCy NER while still losing
        # to Aadhaar's Verhoeff-validated 1.0 — so the "Aadhaar wins by
        # default" guarantee from the spec still holds for ambiguous
        # 12-digit input.
        name="hfr_id",
        regex=r"\b\d{4}[-\s]?\d{4}[-\s]?\d{4}\b",
        score=0.9,
    ),
]

HFR_ID_CONTEXT = [
    "hfr", "hfr id", "health facility", "facility id", "facility registry",
]


class HFRIDRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_HFR_ID",
            patterns=HFR_ID_PATTERNS,
            context=HFR_ID_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_HPR_ID — Healthcare Professional Registry ID (NHA, 14 digits)
# No published checksum; same length as ABHA Number — distinguished by
# context. ABHA Number's Verhoeff at 1.0 wins for ambiguous strings.
# ---------------------------------------------------------------------------
HPR_ID_PATTERNS = [
    Pattern(
        # 0.95 — must beat HFR (0.9), since HFR's regex matches the first
        # 12 digits of a 14-digit HPR-shape string. Both still lose to ABHA
        # Number's Verhoeff-validated 1.0 for ambiguous 14-digit input.
        name="hpr_id",
        regex=r"\b\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{2}\b",
        score=0.95,
    ),
]

HPR_ID_CONTEXT = [
    "hpr", "hpr id", "healthcare professional",
    "doctor id", "practitioner id",
]


class HPRIDRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_HPR_ID",
            patterns=HPR_ID_PATTERNS,
            context=HPR_ID_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_ICD10 — WHO ICD-10 diagnosis codes
# Letter (A-Z, excluding U which is reserved) + 2 alphanumerics + optional
# .{1-4 alphanumerics}. PII when paired with patient context — leakable on
# their own ("patient X has F33.1" reveals depression).
# ---------------------------------------------------------------------------
ICD10_PATTERNS = [
    # Spec asked for one pattern at 0.65, but at that score bare 3-char codes
    # like "E11" pass classify_sample's 0.5 threshold without context — and
    # the spec also asked that "model E11" should NOT match. Split into two
    # patterns: 4-char-with-period is structurally distinctive (high score),
    # 3-char-only is ambiguous (sub-threshold without context boost).
    Pattern(
        # E11.9, F33.1, K35.80 — period + sub-code is structurally diagnostic.
        name="icd10_with_subcode",
        regex=r"\b[A-TV-Z][0-9][0-9AB]\.[0-9A-Z]{1,4}\b",
        score=0.85,
    ),
    Pattern(
        # I10, E11, F33 — common short ICD-10 codes. Score below the 0.5
        # detection threshold so they fire only when boosted by context word
        # ("diagnosis", "icd") or column name. Otherwise indistinguishable
        # from "E11" the model name, "I10" the highway, etc.
        name="icd10_three_char",
        regex=r"\b[A-TV-Z][0-9][0-9AB]\b",
        score=0.4,
    ),
]

ICD10_CONTEXT = [
    "icd", "icd-10", "icd10", "diagnosis", "diagnosis code",
    "dx", "primary diagnosis", "condition",
]


class ICD10Recognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_ICD10",
            patterns=ICD10_PATTERNS,
            context=ICD10_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_PRESCRIPTION_RX — pharmacy/prescription reference number
# "Rx" prefix + alphanumeric. Pharmacy ID formats vary widely.
# ---------------------------------------------------------------------------
PRESCRIPTION_RX_PATTERNS = [
    Pattern(
        # Match "Rx-...", "Rx#...", "Rx: ..." (colon + space), "Rx ..." etc.
        name="rx_prefixed",
        regex=r"\b(?:Rx|RX|rx)[-#:\s]*[A-Z0-9]{6,14}\b",
        score=0.75,
    ),
]

PRESCRIPTION_RX_CONTEXT = [
    "prescription", "rx number", "rx no", "prescription id", "pharmacy ref",
]


class PrescriptionRxRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_PRESCRIPTION_RX",
            patterns=PRESCRIPTION_RX_PATTERNS,
            context=PRESCRIPTION_RX_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_INSURANCE_POLICY — health-insurance policy numbers
# Insurer-specific formats. Default to SENSITIVE_PERSONAL because column
# hints favor health (mediclaim_no, etc.); life/motor/property policies
# would arguably be HIGH, but we cannot disambiguate from the number alone.
# ---------------------------------------------------------------------------
INSURANCE_POLICY_PATTERNS = [
    Pattern(
        # Star Health: P/123456/12/2024/123456 — distinctive shape.
        name="insurance_star_health",
        regex=r"\bP/\d{6}/\d{2}/\d{4}/\d{6}\b",
        score=0.9,
    ),
    Pattern(
        # Generic POL/POLICY prefix used by many insurers; allow any number
        # of separator chars between the prefix and the alphanumeric id.
        name="insurance_policy_prefixed",
        regex=r"\b(?:POL|POLICY)[-#:\s]*[A-Z0-9]{8,16}\b",
        score=0.8,
    ),
    Pattern(
        # HDFC ERGO and similar 14-digit numeric policies. Context-dependent.
        name="insurance_policy_14digit",
        regex=r"\b\d{14}\b",
        score=0.4,
    ),
]

INSURANCE_POLICY_CONTEXT = [
    "policy number", "policy no", "insurance policy", "policy id",
    "mediclaim", "health insurance", "policy_no", "claim_no",
]


class InsurancePolicyRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_INSURANCE_POLICY",
            patterns=INSURANCE_POLICY_PATTERNS,
            context=INSURANCE_POLICY_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# Set of all health-batch entity types — imported by the DPDP rules engine.
# Keep in sync with the recognizers above and the DPDP_ENTITY_SENSITIVITY
# entries below.
# ---------------------------------------------------------------------------
HEALTH_ENTITIES = frozenset({
    "IND_ABHA_NUMBER",
    "IND_ABHA_ADDRESS",
    "IND_UHID",
    "IND_HFR_ID",
    "IND_HPR_ID",
    "IND_ICD10",
    "IND_PRESCRIPTION_RX",
    "IND_INSURANCE_POLICY",
})


# ===========================================================================
# Finance batch A — payment instruments, UPI, EPFO UAN, demat, CVV.
# All HIGH sensitivity. CREDIT_CARD itself is covered by Presidio's
# predefined recognizer (Luhn-validated to 1.0); we add IND_RUPAY only for
# the BIN ranges Presidio's regex misses.
# ===========================================================================

# ---------------------------------------------------------------------------
# IND_RUPAY — only for BIN prefixes Presidio's CREDIT_CARD regex does not
# cover. Audited 2026-05-04 against
#   r"\b((4\d{3})|(5[0-5]\d{2})|(6\d{3})|(1\d{3})|(3\d{3}))..."
# Presidio matches RuPay 60xx, 65xx, and 508x (covered by 5[0-5]\d{2}).
# Presidio MISSES 81xx and 82xx — those are exclusive RuPay BINs.
# Adding all RuPay prefixes here would cause double-firing on 60/65/508
# (both CREDIT_CARD and IND_RUPAY at 1.0 → non-deterministic vote winner).
# ---------------------------------------------------------------------------
RUPAY_PATTERNS = [
    Pattern(
        name="rupay_with_separator",
        regex=r"\b8[12]\d{2}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b",
        score=0.85,
    ),
    Pattern(
        name="rupay_no_separator",
        regex=r"\b8[12]\d{14}\b",
        score=0.7,
    ),
]

RUPAY_CONTEXT = [
    "rupay", "card number", "card no", "credit card", "debit card",
    "card_number",
]


class RuPayRecognizer(PatternRecognizer):
    """RuPay cards, BIN prefixes 81/82 only — those Presidio's predefined
    CREDIT_CARD recognizer does not match. Final filter is Luhn."""
    def __init__(self):
        super().__init__(
            supported_entity="IND_RUPAY",
            patterns=RUPAY_PATTERNS,
            context=RUPAY_CONTEXT,
            supported_language="en",
        )

    def validate_result(self, pattern_text: str) -> bool | None:
        from app.classifiers.validators import luhn_check
        digits = re.sub(r"[\s\-]", "", pattern_text)
        if len(digits) != 16 or not digits.isdigit():
            return None
        return luhn_check(digits)


# ---------------------------------------------------------------------------
# IND_UPI_ID — Virtual Payment Address (NPCI UPI)
# Curated PSP suffix list. Source: NPCI's published handle directory plus
# the major fintech / neobank handles seen in production traffic. List is
# explicitly extensible — append-only as new PSPs are onboarded.
# ---------------------------------------------------------------------------
IND_UPI_PSPS = (
    # Big payments apps
    "paytm", "phonepe", "ybl", "ibl", "axl",
    # Google Pay (handles map to bank PSPs)
    "okhdfcbank", "oksbi", "okaxis", "okicici",
    # Generic NPCI handle
    "upi",
    # Bank PSPs
    "hdfcbank", "sbi", "icici", "axisbank", "kotak", "federalbank",
    "idfcfirst", "indianbank", "rbl", "yesbank", "aubank", "kvb",
    "indus", "cnrb", "allbank", "barodampay", "idbi", "bandhan", "dbs",
    "ucobank",
    # Wallets / fintechs / neobanks
    "amazonpay", "fbpe", "airtel", "freecharge", "mobikwik", "jio",
    "niyoicici", "slice", "fam", "jupiteraxis", "tapipay", "payzapp",
    "slc", "uniti", "dlb",
)

# Compose the alternation block once at import time — keeps the regex
# string readable in error traces and makes the PSP list trivially
# inspectable.
_UPI_PSP_ALTERNATION = "|".join(re.escape(p) for p in IND_UPI_PSPS)

UPI_ID_PATTERNS = [
    Pattern(
        # Score 0.95 — same rationale as IND_ABHA_ADDRESS: the @<psp>
        # suffix anchor is structurally diagnostic (no real email lives
        # at @paytm or @ybl), so we beat Presidio's EMAIL_ADDRESS (~0.95)
        # cleanly with context boost. See test_upi_wins_over_email.
        name="upi_vpa_with_known_psp",
        regex=rf"\b[a-zA-Z0-9.\-_]{{2,30}}@(?:{_UPI_PSP_ALTERNATION})\b",
        score=0.95,
    ),
]

UPI_ID_CONTEXT = [
    "upi", "vpa", "virtual payment", "upi id", "upi_id",
    "upi handle", "pay to",
]


class UPIIDRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_UPI_ID",
            patterns=UPI_ID_PATTERNS,
            context=UPI_ID_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_UAN — Universal Account Number (EPFO), 12 digits, Verhoeff-validated.
#
# Collision with IND_AADHAAR: identical shape (12 digits, Verhoeff). When
# both recognizers fire and validate_result returns True for both, both
# clamp to score 1.0 — a tie. Presidio returns recognizer results in
# registration order, and classify_sample's `max(results, key=score)` is
# stable, so the FIRST-registered recognizer wins ties.
#
# AadhaarRecognizer is registered first in get_indian_recognizers(). That
# is intentional: misclassifying a UAN as Aadhaar triggers UIDAI-specific
# rules with stronger duties (the safer compliance posture). The reverse
# (Aadhaar leaking through as UAN) would be the actual hazard.
#
# Practical consequence: UAN findings are reachable via two paths only —
# (a) when Verhoeff fails for Aadhaar but the value still looks UAN-shaped
# (rare, unstable), or (b) the column-name fallback (classify_column_name)
# when classify_sample returns nothing. This is an acknowledged trade-off,
# not a bug.
# ---------------------------------------------------------------------------
UAN_PATTERNS = [
    Pattern(
        name="uan_with_separator",
        regex=r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b",
        score=0.65,
    ),
    Pattern(
        name="uan_no_separator",
        regex=r"\b\d{12}\b",
        score=0.45,  # context-gated; Aadhaar's [2-9]\d{11} is more specific
    ),
]

UAN_CONTEXT = [
    "uan", "epf", "epfo", "provident fund", "pf account", "uan no",
    "universal account",
]


class UANRecognizer(PatternRecognizer):
    """EPFO Universal Account Number. 12 digits, Verhoeff-validated.

    Uses `invalidate_result` (not `validate_result`) for Verhoeff. Why:
    `validate_result` returning True clamps the score to 1.0, which would
    tie with AadhaarRecognizer (also clamping). Empirically, Presidio's
    analyze() does NOT preserve recognizer registration order in the
    results list, so `max()` tie-breaking became non-deterministic and UAN
    began winning Aadhaar's accuracy test. Using `invalidate_result` keeps
    UAN at its pattern's base score (0.65/0.45 + context boost), which
    cleanly loses to Aadhaar's clamped 1.0. Aadhaar still wins ambiguous
    12-digit input — the safer compliance posture per the spec.
    """
    def __init__(self):
        super().__init__(
            supported_entity="IND_UAN",
            patterns=UAN_PATTERNS,
            context=UAN_CONTEXT,
            supported_language="en",
        )

    def invalidate_result(self, pattern_text: str) -> bool | None:
        """Return True (invalidate) when Verhoeff fails. Returning False or
        None means "don't invalidate" — the pattern's base score is kept."""
        digits = re.sub(r"[\s\-]", "", pattern_text)
        if len(digits) != 12 or not digits.isdigit():
            return None
        return not verhoeff_check(digits)


# ---------------------------------------------------------------------------
# IND_DEMAT — depository account number (NSDL "IN" + 14 digits OR CDSL
# bare 16 digits). No checksum.
# ---------------------------------------------------------------------------
DEMAT_PATTERNS = [
    Pattern(
        # NSDL: "IN" prefix is structurally diagnostic.
        name="demat_nsdl",
        regex=r"\bIN\d{14}\b",
        score=0.95,
    ),
    Pattern(
        # CDSL: bare 16 digits. Collides with credit cards. Score 0.4
        # keeps it below CREDIT_CARD's Luhn-validated 1.0 — so a Luhn-
        # valid 16-digit string in a "card_number" column classifies as
        # CREDIT_CARD; only a Luhn-INVALID 16-digit string in a "demat_no"
        # column reaches IND_DEMAT (via classify_column_name fallback).
        name="demat_cdsl",
        regex=r"\b\d{16}\b",
        score=0.4,
    ),
]

DEMAT_CONTEXT = [
    "demat", "demat account", "dp id", "dp_id", "client id",
    "depository", "nsdl", "cdsl", "boid", "beneficiary owner",
]


class DematRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_DEMAT",
            patterns=DEMAT_PATTERNS,
            context=DEMAT_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_CVV — card verification value (3 or 4 digits).
#
# Bare 3- or 4-digit numbers are meaningless without context. Base score
# 0.2 is intentionally below classify_sample's 0.5 detection threshold:
# the value-path recognizer NEVER fires on its own. Detection is via
# classify_column_name's name_hints (column literally named "cvv", "cvc",
# etc.) OR via context boost when "cvv"/"cvc" appears nearby in text.
#
# This is the entity most likely to drive demo reactions ("you have CVVs
# in your S3 buckets") and a per-se PCI-DSS / RBI Card Storage Framework
# violation. Gap rule below cites both.
# ---------------------------------------------------------------------------
CVV_PATTERNS = [
    Pattern(
        name="cvv_3digit",
        regex=r"\b\d{3}\b",
        score=0.2,
    ),
    Pattern(
        name="cvv_4digit_amex",
        regex=r"\b\d{4}\b",
        score=0.2,
    ),
]

CVV_CONTEXT = [
    "cvv", "cvc", "cv2", "csc", "card verification", "security code",
]


class CVVRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_CVV",
            patterns=CVV_PATTERNS,
            context=CVV_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# Set of all payment-card entity types — imported by the DPDP rules engine.
# CREDIT_CARD is Presidio's; IND_RUPAY and IND_CVV are ours. Demat is
# financial but not a payment card, so it's NOT in this set.
# ---------------------------------------------------------------------------
PAYMENT_CARD_ENTITIES = frozenset({
    "CREDIT_CARD",
    "IND_RUPAY",
    "IND_CVV",
})


# ===========================================================================
# Finance batch B — corporate / tax / investment identifiers.
# All HIGH sensitivity. No new DPDP rule — these flow into the existing
# unencrypted/cross-border/public-exposure rules via the HIGH tier.
# ===========================================================================

# ---------------------------------------------------------------------------
# IND_CIN — Company Identification Number (MCA, 21 chars).
#
# Structure: [LU] + 5-digit industry + 2-letter state + 4-digit year +
# 3-letter type + 6-digit serial. The combined structural constraint is
# extremely tight — the probability of a 21-char random string matching
# this is vanishingly small. Skipping the optional state-code / year-range
# structural validator for that reason. Add it later if a real customer
# reports a false positive.
# ---------------------------------------------------------------------------
CIN_PATTERNS = [
    Pattern(
        name="cin",
        regex=r"\b[LU]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6}\b",
        score=0.95,
    ),
]

CIN_CONTEXT = [
    "cin", "company id", "corporate id", "company number", "mca",
    "ministry of corporate affairs", "incorporation",
]


class CINRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_CIN",
            patterns=CIN_PATTERNS,
            context=CIN_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_DIN — Director Identification Number (MCA, 8 digits).
# Context-gated. 8-digit numbers are extremely common in unrelated fields
# (employee IDs, order numbers, etc.); 0.4 is intentionally below the 0.5
# detection threshold so we only fire with column-name or context boost.
# ---------------------------------------------------------------------------
DIN_PATTERNS = [
    Pattern(
        name="din",
        regex=r"\b\d{8}\b",
        score=0.4,
    ),
]

DIN_CONTEXT = [
    "din", "director id", "director identification", "dpin",
]


class DINRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_DIN",
            patterns=DIN_PATTERNS,
            context=DIN_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_TAN — Tax Deduction and Collection Account Number (10 chars).
# Shape: 4 letters + 5 digits + 1 letter. Distinct from PAN (5+4+1) and
# from CIN (21 chars). No checksum. Score 0.95 because the shape is
# diagnostic.
# ---------------------------------------------------------------------------
TAN_PATTERNS = [
    Pattern(
        name="tan",
        regex=r"\b[A-Z]{4}\d{5}[A-Z]\b",
        score=0.95,
    ),
]

TAN_CONTEXT = [
    "tan", "tan no", "tan number", "tax deduction",
    "tax collection account", "tds",
]


class TANRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_TAN",
            patterns=TAN_PATTERNS,
            context=TAN_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_MUTUAL_FUND_FOLIO — AMC folio numbers (formats vary widely).
# Three patterns at descending specificity:
#   - slash-separated (NNNNNNNN/NN) — distinctive shape, score above
#     classify_sample threshold so it fires WITHOUT context (verified
#     empirically; 0.7 > 0.5 → above threshold)
#   - bare 8-12 digit — context-gated (collides with too much else)
#   - generic alphanumeric — context-gated, intentionally below threshold
# ---------------------------------------------------------------------------
MUTUAL_FUND_FOLIO_PATTERNS = [
    Pattern(
        name="folio_slash_separated",
        regex=r"\b\d{6,10}/\d{1,3}\b",
        score=0.7,
    ),
    Pattern(
        name="folio_bare_numeric",
        regex=r"\b\d{8,12}\b",
        score=0.35,
    ),
    Pattern(
        name="folio_generic_alphanumeric",
        regex=r"\b[A-Z0-9]{8,15}\b",
        score=0.3,
    ),
]

MUTUAL_FUND_FOLIO_CONTEXT = [
    "folio", "folio no", "folio number", "mutual fund", "mf folio",
    "amc", "investor id", "scheme",
]


class MutualFundFolioRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_MUTUAL_FUND_FOLIO",
            patterns=MUTUAL_FUND_FOLIO_PATTERNS,
            context=MUTUAL_FUND_FOLIO_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_LIC_POLICY — Life Insurance Corporation of India policy numbers.
# 9 or 8 digits; no checksum. Both patterns are context-gated below the
# 0.5 detection threshold. The 8-digit form would collide with DIN at the
# value level, but both are context-gated — different context words trigger
# each, so they cleanly separate by context (not by value).
#
# Coexists with the broader IND_INSURANCE_POLICY (health batch). LIC's
# tighter shape catches LIC-specific values; generic POLICY-prefixed and
# Star Health formats stay with IND_INSURANCE_POLICY.
# ---------------------------------------------------------------------------
LIC_POLICY_PATTERNS = [
    Pattern(
        name="lic_9digit",
        regex=r"\b\d{9}\b",
        score=0.4,
    ),
    Pattern(
        name="lic_8digit_legacy",
        regex=r"\b\d{8}\b",
        score=0.3,
    ),
]

LIC_POLICY_CONTEXT = [
    "lic", "life insurance", "lic policy", "lic no", "policy number",
    "premium", "sum assured",
]


class LICPolicyRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_LIC_POLICY",
            patterns=LIC_POLICY_PATTERNS,
            context=LIC_POLICY_CONTEXT,
            supported_language="en",
        )


# ===========================================================================
# Identity gaps batch — 4 government-issued identifiers we hadn't covered:
# ration card (PDS/NFSA), EPF account number, ESIC, NREGA job card.
# All HIGH sensitivity. No new DPDP rule — flow into existing HIGH-tier rules.
# ===========================================================================

# ---------------------------------------------------------------------------
# IND_RATION_CARD — PDS / NFSA ration card numbers.
# State-specific formats with no national standard. Pure-numeric form is
# heavily context-gated; alphanumeric-with-state-prefix gets a higher score
# because the prefix is structurally diagnostic.
# ---------------------------------------------------------------------------
RATION_CARD_PATTERNS = [
    Pattern(
        # Pure numeric — collides with everything (Aadhaar, UAN, ABHA, UHID,
        # bank account). Score 0.3 keeps it intentionally below the 0.5
        # detection threshold so it only wins via column-name boost.
        name="ration_card_numeric",
        regex=r"\b\d{8,12}\b",
        score=0.3,
    ),
    Pattern(
        name="ration_card_state_prefixed",
        regex=r"\b[A-Z]{2,3}\d{8,11}\b",
        score=0.6,
    ),
]

RATION_CARD_CONTEXT = [
    "ration card", "ration", "rc no", "pds", "nfsa", "fps",
    "fair price shop", "antyodaya", "apl", "bpl", "bpl card",
]


class RationCardRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_RATION_CARD",
            patterns=RATION_CARD_PATTERNS,
            context=RATION_CARD_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_EPF_ACCOUNT — Employees' PF account number (employer-specific format).
# DISTINCT from IND_UAN (which is the lifetime universal number, 12 pure
# digits with Verhoeff). EPF account format has letters at the start, so
# the regexes don't overlap with UAN's pure-numeric pattern.
# ---------------------------------------------------------------------------
EPF_ACCOUNT_PATTERNS = [
    Pattern(
        # Slash-separated: MH/BAN/0123456/789 — most distinctive shape.
        name="epf_slash_separated",
        regex=r"\b[A-Z]{2}/[A-Z]{2,3}/\d{6,7}/\d{3,4}\b",
        score=0.95,
    ),
    Pattern(
        # Compact: MHBAN0123456789 — 4-5 letters then 10-11 digits. The
        # leading letter run distinguishes from UAN (pure numeric).
        name="epf_compact_letters_then_digits",
        regex=r"\b[A-Z]{2}[A-Z]{2,3}\d{10,11}\b",
        score=0.85,
    ),
    Pattern(
        # Variant with 4-5 letter prefix (broader match for the same shape).
        name="epf_compact_4or5_letters",
        regex=r"\b[A-Z]{4,5}\d{10,11}\b",
        score=0.85,
    ),
]

EPF_ACCOUNT_CONTEXT = [
    "epf", "epf account", "pf account", "pf number", "provident fund",
    "epfo", "member id",
]


class EPFAccountRecognizer(PatternRecognizer):
    """EPF account number (employer-specific structured format).

    NOT to be confused with IND_UAN (12-digit Verhoeff lifetime ID). Both
    are EPFO concepts but have different shapes; the regexes don't overlap.
    """
    def __init__(self):
        super().__init__(
            supported_entity="IND_EPF_ACCOUNT",
            patterns=EPF_ACCOUNT_PATTERNS,
            context=EPF_ACCOUNT_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_ESIC — Employees' State Insurance Corporation number.
# 17-digit insurance number OR 10-digit insured-person number. Both
# context-gated. The 10-digit form would collide with phone numbers if it
# weren't gated — phones win at score 0.65+ via IND_PHONE.
# ---------------------------------------------------------------------------
ESIC_PATTERNS = [
    Pattern(
        name="esic_17digit",
        regex=r"\b\d{17}\b",
        score=0.4,
    ),
    Pattern(
        # Spec asked for 0.3, but at that score "esi_no" context boost lifts
        # to 0.65 — exactly tying IND_PHONE's bare 10-digit (0.65). 0.35 base
        # → 0.7 with context boost beats phone 0.65 cleanly. Without context,
        # 0.35 stays below the 0.5 detection threshold so it doesn't fire on
        # arbitrary 10-digit values.
        name="esic_10digit",
        regex=r"\b\d{10}\b",
        score=0.35,
    ),
]

ESIC_CONTEXT = [
    "esic", "esi", "esic number", "esi number",
    "employee state insurance", "ip number", "insured person",
]


class ESICRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_ESIC",
            patterns=ESIC_PATTERNS,
            context=ESIC_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_NREGA_JOB_CARD — MGNREGA job card numbers (rural employment).
# State-specific structured format. Hyphenated form is the cleanest signal.
# ---------------------------------------------------------------------------
NREGA_JOB_CARD_PATTERNS = [
    Pattern(
        # State-block-panchayat-village/serial — distinctive shape.
        name="nrega_hyphenated",
        regex=r"\b[A-Z]{2}-\d{2}-\d{3}-\d{3}-\d{3}/\d{3,4}\b",
        score=0.9,
    ),
    Pattern(
        # Compact alphanumeric form: 2-letter state + 11-14 digits. Above
        # spaCy NER floor (0.85) so it can win on its own shape.
        name="nrega_compact_alphanumeric",
        regex=r"\b[A-Z]{2}\d{11,14}\b",
        score=0.55,
    ),
    Pattern(
        # Pure numeric fallback — heavy context-gate. Collides with ESIC's
        # 17-digit, ABHA's 14-digit, etc.
        name="nrega_pure_numeric",
        regex=r"\b\d{12,17}\b",
        score=0.35,
    ),
]

NREGA_JOB_CARD_CONTEXT = [
    "nrega", "mgnrega", "job card", "job_card", "rural employment",
    "wage employment", "rojgar",
]


class NREGAJobCardRecognizer(PatternRecognizer):
    def __init__(self):
        super().__init__(
            supported_entity="IND_NREGA_JOB_CARD",
            patterns=NREGA_JOB_CARD_PATTERNS,
            context=NREGA_JOB_CARD_CONTEXT,
            supported_language="en",
        )


# ===========================================================================
# DPDP sensitive — gazetteer batch.
#
# Detects the PRESENCE of protected-characteristic data in a column for
# governance purposes — NOT to categorize people. The recognizer's job is
# to flag "this column appears to hold caste/religion/orientation data" so
# the customer can govern it under DPDP. We do not, and must not, make any
# judgment about the values themselves.
#
# Strategy B (column-name + gated value scan):
#   - Pattern scores are below classify_sample's 0.5 detection threshold,
#     so bare values in random columns do NOT classify ("Christian" in a
#     name column won't fire IND_RELIGION; "Brahmin" in a fish-species
#     column won't fire IND_CASTE).
#   - Detection lifts above threshold via (a) column-name-as-context
#     injection in classify_sample, OR (b) a context word in surrounding
#     prose. Both routes route through the same Presidio context-boost
#     mechanism (~0.35).
#   - Falls back to classify_column_name's name_hints when classify_sample
#     returns nothing — this is how POLITICAL_AFFILIATION / TRADE_UNION
#     (which have no value-scan patterns) are detected at all.
# ===========================================================================


def _alternation(values: tuple[str, ...]) -> str:
    """Build a regex alternation string from a tuple of literal values.

    Sorted longest-first so that multi-character alternatives match before
    their substrings (e.g., "OBC-A" matches before "OBC" on input "OBC-A").
    """
    sorted_vals = sorted(set(values), key=len, reverse=True)
    return "|".join(re.escape(v) for v in sorted_vals)


# ---------------------------------------------------------------------------
# IND_CASTE — caste / community category indicator
# ---------------------------------------------------------------------------
CASTE_VALUES = (
    "SC", "ST", "OBC", "OBC-A", "OBC-B", "MBC", "SBC", "EWS", "GEN",
    "General", "UR", "Unreserved",
    "Scheduled Caste", "Scheduled Tribe",
    "Other Backward Class", "Other Backward Classes",
    "Most Backward Class", "Most Backward Classes",
    "Economically Weaker Section", "Economically Weaker Sections",
    "Forward Caste", "Backward Class", "Backward Classes",
)

_CASTE_PHRASES = tuple(v for v in CASTE_VALUES if " " in v)
_CASTE_CODES = tuple(v for v in CASTE_VALUES if " " not in v)

CASTE_PATTERNS = [
    Pattern(
        # Multi-word phrases ("Scheduled Caste") — distinctive, almost no FP.
        # Score 0.4 still below 0.5 threshold; needs context boost to fire.
        name="caste_phrase",
        regex=rf"\b(?:{_alternation(_CASTE_PHRASES)})\b",
        score=0.4,
    ),
    Pattern(
        # Short codes (SC, ST, OBC, EWS, GEN, UR) — very high FP surface
        # ("SC" = US state, "ST" = saint/street, "GEN" = general). Score
        # 0.25 well below threshold; only column-name + context lifts it.
        name="caste_code",
        regex=rf"\b(?:{_alternation(_CASTE_CODES)})\b",
        score=0.25,
    ),
]

CASTE_CONTEXT = [
    "caste", "community", "category", "reservation",
    "reservation status", "social category", "varna", "jati", "samaj",
]


class CasteRecognizer(PatternRecognizer):
    """Detects whether a column contains caste/community category data —
    the recognition target is the COLUMN, not the individual.
    """
    def __init__(self):
        super().__init__(
            supported_entity="IND_CASTE",
            patterns=CASTE_PATTERNS,
            context=CASTE_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_RELIGION — religious affiliation indicator
# ---------------------------------------------------------------------------
RELIGION_VALUES = (
    "Hindu", "Hinduism", "Muslim", "Islam", "Christian", "Christianity",
    "Sikh", "Sikhism", "Buddhist", "Buddhism", "Jain", "Jainism",
    "Parsi", "Zoroastrian", "Zoroastrianism", "Jew", "Jewish", "Judaism",
    "Bahai", "Baha'i", "Atheist", "Agnostic",
)

# Note: "Other" and "None" are common religion-column values but too generic
# to allowlist — they classify only via the column-name path, not by value.

RELIGION_PATTERNS = [
    Pattern(
        # Score 0.3 below threshold. "Christian" as a name, "Jain" as a
        # surname, "Muslim" in news prose — all would FP at higher scores.
        name="religion_value",
        regex=rf"\b(?:{_alternation(RELIGION_VALUES)})\b",
        score=0.3,
    ),
]

RELIGION_CONTEXT = [
    "religion", "religious", "faith", "dharma",
    "religious affiliation", "religious belief",
]


class ReligionRecognizer(PatternRecognizer):
    """Detects whether a column contains religious-affiliation data."""
    def __init__(self):
        super().__init__(
            supported_entity="IND_RELIGION",
            patterns=RELIGION_PATTERNS,
            context=RELIGION_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_SEXUAL_ORIENTATION — sexual orientation indicator
# ---------------------------------------------------------------------------
SEXUAL_ORIENTATION_VALUES = (
    "Heterosexual", "Homosexual", "Gay", "Lesbian", "Bisexual",
    "Pansexual", "Asexual", "Queer", "LGBT", "LGBTQ", "LGBTQ+",
    "LGBTQIA+", "LGBTQIA",
)

# Deliberately omitted from value allowlist:
#   "Straight"  — overwhelmingly non-orientation use ("straight line",
#                  "straight hair", "straight up")
#   "Bi"        — bigram fragment of countless words
#   "Prefer not to say" — generic privacy answer, not orientation-specific
# These cases reach the entity only via the column-name path.

SEXUAL_ORIENTATION_PATTERNS = [
    Pattern(
        name="sexual_orientation_value",
        regex=rf"\b(?:{_alternation(SEXUAL_ORIENTATION_VALUES)})\b",
        score=0.25,
    ),
]

SEXUAL_ORIENTATION_CONTEXT = [
    "sexual orientation", "orientation", "lgbt", "lgbtq",
    "sexuality", "queer identity",
]


class SexualOrientationRecognizer(PatternRecognizer):
    """Detects whether a column contains sexual-orientation data."""
    def __init__(self):
        super().__init__(
            supported_entity="IND_SEXUAL_ORIENTATION",
            patterns=SEXUAL_ORIENTATION_PATTERNS,
            context=SEXUAL_ORIENTATION_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_POLITICAL_AFFILIATION — column-name only. No value scan.
#
# Party abbreviations (BJP, INC, AAP, BSP, SP) collide with too many other
# contexts to value-scan safely:
#   - "INC" = "Inc." in company names
#   - "SP" = "service provider", "scoring profile", many initialisms
#   - "AAP" = "as a percentage", "Always-on availability", etc.
# The recognizer class exists for registry consistency; detection happens
# entirely via name_hints in classifier.py.
# ---------------------------------------------------------------------------
POLITICAL_AFFILIATION_PATTERNS = [
    Pattern(
        # Intentionally non-matching placeholder so the registry has a
        # consistent entry. Real detection is via classify_column_name.
        name="political_affiliation_placeholder",
        regex=r"__political_affiliation_value_scan_intentionally_disabled__",
        score=0.1,
    ),
]

POLITICAL_AFFILIATION_CONTEXT = [
    "political affiliation", "political party", "party affiliation",
]


class PoliticalAffiliationRecognizer(PatternRecognizer):
    """Detects whether a column contains political-affiliation data.
    Column-name only — see module-level comment for rationale."""
    def __init__(self):
        super().__init__(
            supported_entity="IND_POLITICAL_AFFILIATION",
            patterns=POLITICAL_AFFILIATION_PATTERNS,
            context=POLITICAL_AFFILIATION_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_TRADE_UNION — column-name only. Same approach as political affiliation.
# Union name strings ("AITUC", "INTUC", "BMS", "CITU", "HMS") collide with
# countless initialisms. Detection via name_hints only.
# ---------------------------------------------------------------------------
TRADE_UNION_PATTERNS = [
    Pattern(
        name="trade_union_placeholder",
        regex=r"__trade_union_value_scan_intentionally_disabled__",
        score=0.1,
    ),
]

TRADE_UNION_CONTEXT = [
    "trade union", "union member", "labour union", "labor union",
]


class TradeUnionRecognizer(PatternRecognizer):
    """Detects whether a column contains trade-union-membership data.
    Column-name only — see module-level comment for rationale."""
    def __init__(self):
        super().__init__(
            supported_entity="IND_TRADE_UNION",
            patterns=TRADE_UNION_PATTERNS,
            context=TRADE_UNION_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# Set of all protected-characteristic entity types — imported by the rules
# engine. DPDP Section 8(4) heightened safeguards apply; Article 15 of the
# Constitution prohibits discrimination on these grounds.
# ---------------------------------------------------------------------------
PROTECTED_CHARACTERISTIC_ENTITIES = frozenset({
    "IND_CASTE",
    "IND_RELIGION",
    "IND_SEXUAL_ORIENTATION",
    "IND_POLITICAL_AFFILIATION",
    "IND_TRADE_UNION",
})


# ===========================================================================
# DPDP sensitive — context-required batch.
# Biometric (column-name only), genetic (column + DNA), DOB (column +
# value), children's data (column + age-validated DOB). All but IND_DOB
# tier as SENSITIVE_PERSONAL; IND_DOB is HIGH (regular adult DOB is
# personal data but not Section 9 children's data).
# ===========================================================================


# ---------------------------------------------------------------------------
# IND_BIOMETRIC — biometric data references.
# Column-name only (same model as IND_POLITICAL_AFFILIATION /
# IND_TRADE_UNION). Biometric "values" are binary blobs, base64 templates,
# hex hashes, or file paths — none have a regex shape that would fire
# safely without massive false positives across hash columns and image-
# storage columns.
#
# Note on "fingerprint": browser_fingerprint and device_fingerprint are
# tracking concepts derived from user devices. We treat them as biometric
# for DPDP purposes — they are identifying signals derived from a person
# and trigger the same heightened safeguards. If a customer disagrees on
# a specific column, they can ignore the finding.
# ---------------------------------------------------------------------------
BIOMETRIC_PATTERNS = [
    Pattern(
        name="biometric_placeholder",
        regex=r"__biometric_value_scan_intentionally_disabled__",
        score=0.1,
    ),
]

BIOMETRIC_CONTEXT = [
    "biometric", "fingerprint", "iris", "face encoding",
    "facial recognition", "biometric template", "biometric hash",
]


class BiometricRecognizer(PatternRecognizer):
    """Detects whether a column contains biometric data references.
    Column-name only — see module-level comment for rationale."""
    def __init__(self):
        super().__init__(
            supported_entity="IND_BIOMETRIC",
            patterns=BIOMETRIC_PATTERNS,
            context=BIOMETRIC_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_GENETIC — genetic data references.
# Column-name primary + three value patterns:
#   - DNA sequence (20+ contiguous A/C/G/T): score 0.4 context-gated. Random
#     English text rarely produces 20-char ACGT-only words.
#   - rs-prefix SNP IDs (dbSNP database): score 0.85, structurally diagnostic.
#   - Genomic position references (chr1:12345-67890): score 0.85.
# The DNA pattern at 0.4 needs context boost. Without "genetic" / "dna" /
# etc. nearby, a column called "shipping_code" with ACGT-lookalike values
# won't fire.
# ---------------------------------------------------------------------------
GENETIC_PATTERNS = [
    Pattern(
        # 20+ consecutive A/C/G/T characters. Presidio applies re.IGNORECASE
        # by default — this also catches lowercase acgt strings, which is
        # fine because sequences are sometimes lowercased.
        name="genetic_dna_sequence",
        regex=r"\b[ACGT]{20,}\b",
        score=0.4,
    ),
    Pattern(
        # dbSNP variant IDs — rs<digits>. Structurally unique to genomics.
        name="genetic_snp_id",
        regex=r"\brs\d{4,12}\b",
        score=0.85,
    ),
    Pattern(
        # Genomic position references like "chr1:12345-67890" or "chrX_5000".
        name="genetic_chromosome_position",
        regex=r"\bchr(?:[1-9]|1[0-9]|2[0-2]|X|Y|MT)[:_]\d+(?:[\-_]\d+)?\b",
        score=0.85,
    ),
]

GENETIC_CONTEXT = [
    "genetic", "genome", "genomic", "dna", "rna", "sequence", "snp",
    "variant", "allele", "chromosome", "gene",
]


class GeneticRecognizer(PatternRecognizer):
    """Detects whether a column contains genetic data references."""
    def __init__(self):
        super().__init__(
            supported_entity="IND_GENETIC",
            patterns=GENETIC_PATTERNS,
            context=GENETIC_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# Date-of-birth machinery shared by IND_DOB and IND_CHILDRENS_DATA.
# ---------------------------------------------------------------------------

# DPDP Section 9 majority age. Set as a constant for testability.
AGE_OF_MAJORITY = 18

# Used by IND_CHILDRENS_DATA's validate_result. None means "use date.today()"
# — tests override this to pin age computations to a fixed reference date,
# so the suite stays deterministic across years.
CHILDRENS_DATA_REFERENCE_DATE: Optional[date] = None

# DOB regex shapes shared by IND_DOB and IND_CHILDRENS_DATA. Two patterns:
# DD-MM-YYYY family (Indian convention) and ISO YYYY-MM-DD.
_DOB_PATTERN_DDMMYYYY = (
    r"\b(?:0?[1-9]|[12][0-9]|3[01])"
    r"[/\-.](?:0?[1-9]|1[0-2])"
    r"[/\-.](?:19|20)\d{2}\b"
)
_DOB_PATTERN_ISO = (
    r"\b(?:19|20)\d{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12][0-9]|3[01])\b"
)


def _parse_dob(dob_str: str) -> Optional[date]:
    """Parse a DOB string in any supported format. Returns None on failure."""
    cleaned = dob_str.strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def _is_minor_dob(dob_str: str) -> bool:
    """True iff dob_str parses as a date and the implied age (against the
    reference date) is in [0, AGE_OF_MAJORITY)."""
    dob = _parse_dob(dob_str)
    if dob is None:
        return False
    today = CHILDRENS_DATA_REFERENCE_DATE or date.today()
    age = today.year - dob.year - (
        (today.month, today.day) < (dob.month, dob.day)
    )
    return 0 <= age < AGE_OF_MAJORITY


# ---------------------------------------------------------------------------
# IND_DOB — date of birth (HIGH personal data, not specifically children's
# data). Same regex as IND_CHILDRENS_DATA but no age validation. When the
# value is verified-minor by IND_CHILDRENS_DATA, that recognizer's clamped
# 1.0 wins; otherwise IND_DOB at base score wins via column boost.
# ---------------------------------------------------------------------------
DOB_PATTERNS = [
    Pattern(
        name="dob_ddmmyyyy",
        regex=_DOB_PATTERN_DDMMYYYY,
        score=0.4,
    ),
    Pattern(
        name="dob_iso",
        regex=_DOB_PATTERN_ISO,
        score=0.4,
    ),
]

DOB_CONTEXT = ["dob", "date of birth", "birthdate", "birthday"]


class DOBRecognizer(PatternRecognizer):
    """Plain date-of-birth recognizer. HIGH sensitivity. No age
    validation — coexists with IND_CHILDRENS_DATA, which uses the same
    regex shape but additionally validates age."""
    def __init__(self):
        super().__init__(
            supported_entity="IND_DOB",
            patterns=DOB_PATTERNS,
            context=DOB_CONTEXT,
            supported_language="en",
        )


# ---------------------------------------------------------------------------
# IND_CHILDRENS_DATA — DPDP Section 9 children's data marker.
# Same regex as IND_DOB; validate_result returns True only when the
# computed age (vs CHILDRENS_DATA_REFERENCE_DATE / today) is < 18.
# Per standing rules: this is the dominant overlap recognizer — it uses
# validate_result (clamps to 1.0 on pass, drops on fail). IND_DOB uses
# only base scoring + context.
# ---------------------------------------------------------------------------
CHILDRENS_DATA_PATTERNS = [
    Pattern(
        name="childrens_dob_ddmmyyyy",
        regex=_DOB_PATTERN_DDMMYYYY,
        score=0.4,
    ),
    Pattern(
        name="childrens_dob_iso",
        regex=_DOB_PATTERN_ISO,
        score=0.4,
    ),
]

CHILDRENS_DATA_CONTEXT = [
    "dob", "date of birth", "birthdate", "birthday",
    "minor", "child", "children", "age", "guardian",
    "parent consent", "parental consent",
    "school", "student", "kindergarten", "ward",
]


class ChildrensDataRecognizer(PatternRecognizer):
    """DPDP Section 9 children's data — DOB shape with age verification.

    validate_result returns True only when the parsed DOB implies the
    person is currently a minor. This drops adult DOBs entirely (so
    IND_DOB wins those) while clamping minor DOBs to 1.0 (winning over
    IND_DOB's base-scored match).
    """
    def __init__(self):
        super().__init__(
            supported_entity="IND_CHILDRENS_DATA",
            patterns=CHILDRENS_DATA_PATTERNS,
            context=CHILDRENS_DATA_CONTEXT,
            supported_language="en",
        )

    def validate_result(self, pattern_text: str) -> bool | None:
        return _is_minor_dob(pattern_text)


# ---------------------------------------------------------------------------
# DPDP Section 9 children's-data trigger set. Note that IND_DOB is NOT
# in this set — only verified minor data triggers the children's rule.
# ---------------------------------------------------------------------------
CHILDRENS_DATA_ENTITIES = frozenset({"IND_CHILDRENS_DATA"})


# ---------------------------------------------------------------------------
# Registry of all Indian recognizers.
# Usage:
#   analyzer = AnalyzerEngine()
#   for r in get_indian_recognizers():
#       analyzer.registry.add_recognizer(r)
# ---------------------------------------------------------------------------
def get_indian_recognizers():
    """Returns all India-specific PII recognizers for DPDP compliance.

    Order matters for tie-breaking. Presidio returns results in registration
    order; classify_sample's per-value voter uses max(key=score) which is
    stable, so the FIRST-registered recognizer wins ties at the same score.
    AadhaarRecognizer is first because Aadhaar collisions (UAN, HFR) should
    resolve to the more conservative classification (see UANRecognizer).
    """
    return [
        # Identity (Aadhaar first — wins ties with UAN, HFR on ambiguous shapes)
        AadhaarRecognizer(),
        PANRecognizer(),
        GSTINRecognizer(),
        VoterIDRecognizer(),
        DrivingLicenseRecognizer(),
        IndianPhoneRecognizer(),
        IFSCRecognizer(),
        IndianBankAccountRecognizer(),
        IndianPassportRecognizer(),
        # Health (DPDP Section 8 sensitive personal data)
        ABHANumberRecognizer(),
        ABHAAddressRecognizer(),
        UHIDRecognizer(),
        HFRIDRecognizer(),
        HPRIDRecognizer(),
        ICD10Recognizer(),
        PrescriptionRxRecognizer(),
        InsurancePolicyRecognizer(),
        # Finance batch A (HIGH; payment card data also via Presidio CREDIT_CARD)
        RuPayRecognizer(),
        UPIIDRecognizer(),
        UANRecognizer(),
        DematRecognizer(),
        CVVRecognizer(),
        # Finance batch B (HIGH; corporate / tax / investment identifiers)
        CINRecognizer(),
        DINRecognizer(),
        TANRecognizer(),
        MutualFundFolioRecognizer(),
        LICPolicyRecognizer(),
        # Identity gaps (HIGH; government-issued IDs)
        RationCardRecognizer(),
        EPFAccountRecognizer(),
        ESICRecognizer(),
        NREGAJobCardRecognizer(),
        # DPDP sensitive — gazetteer (SENSITIVE_PERSONAL; protected
        # characteristics under Constitution Art. 15 + DPDP Section 8(4))
        CasteRecognizer(),
        ReligionRecognizer(),
        SexualOrientationRecognizer(),
        PoliticalAffiliationRecognizer(),
        TradeUnionRecognizer(),
        # DPDP sensitive — context-required (biometric, genetic, DOB,
        # children's data). IND_CHILDRENS_DATA's validate_result clamps to
        # 1.0 on minor-aged DOBs so it wins over IND_DOB's base-scored
        # match (per the checksum-tie standing rule for overlap shapes).
        BiometricRecognizer(),
        GeneticRecognizer(),
        DOBRecognizer(),
        ChildrensDataRecognizer(),
    ]


# Entity sensitivity mapping per DPDP Act interpretation.
# SENSITIVE_PERSONAL > HIGH > MEDIUM > LOW. SENSITIVE_PERSONAL is reserved
# for DPDP Section 8 sensitive categories (health, biometric/genetic, etc).
DPDP_ENTITY_SENSITIVITY = {
    # Identity
    "IND_AADHAAR": "HIGH",       # UIDAI regulations + DPDP
    "IND_PAN": "HIGH",            # Financial identifier
    "IND_PASSPORT": "HIGH",
    "IND_DRIVING_LICENSE": "MEDIUM",
    "IND_VOTER_ID": "MEDIUM",
    "IND_BANK_ACCOUNT": "HIGH",
    "IND_IFSC": "LOW",            # Public data, not PII alone
    "IND_GSTIN": "LOW",           # Public for registered businesses
    "IND_PHONE": "MEDIUM",
    "EMAIL_ADDRESS": "MEDIUM",
    "PERSON": "MEDIUM",
    "CREDIT_CARD": "HIGH",
    "IP_ADDRESS": "LOW",
    "LOCATION": "LOW",
    "DATE_TIME": "LOW",
    # Health (DPDP Section 8 sensitive personal data — see HEALTH_ENTITIES)
    "IND_ABHA_NUMBER": "SENSITIVE_PERSONAL",
    "IND_ABHA_ADDRESS": "SENSITIVE_PERSONAL",
    "IND_UHID": "SENSITIVE_PERSONAL",
    "IND_HFR_ID": "SENSITIVE_PERSONAL",
    "IND_HPR_ID": "SENSITIVE_PERSONAL",
    "IND_ICD10": "SENSITIVE_PERSONAL",
    "IND_PRESCRIPTION_RX": "SENSITIVE_PERSONAL",
    "IND_INSURANCE_POLICY": "SENSITIVE_PERSONAL",
    # Finance batch A (HIGH — personal financial data, not DPDP "sensitive
    # personal data". See PAYMENT_CARD_ENTITIES for the rule trigger set.)
    "IND_RUPAY": "HIGH",
    "IND_UPI_ID": "HIGH",
    "IND_UAN": "HIGH",
    "IND_DEMAT": "HIGH",
    "IND_CVV": "HIGH",
    # Finance batch B (HIGH — corporate / tax / investment identifiers,
    # not DPDP "sensitive personal data" but still personal financial data).
    "IND_CIN": "HIGH",
    "IND_DIN": "HIGH",
    "IND_TAN": "HIGH",
    "IND_MUTUAL_FUND_FOLIO": "HIGH",
    "IND_LIC_POLICY": "HIGH",
    # Identity gaps (HIGH — government-issued IDs)
    "IND_RATION_CARD": "HIGH",
    "IND_EPF_ACCOUNT": "HIGH",
    "IND_ESIC": "HIGH",
    "IND_NREGA_JOB_CARD": "HIGH",
    # DPDP sensitive — gazetteer (SENSITIVE_PERSONAL; protected
    # characteristics, Constitution Art. 15 + DPDP Section 8(4)).
    "IND_CASTE": "SENSITIVE_PERSONAL",
    "IND_RELIGION": "SENSITIVE_PERSONAL",
    "IND_SEXUAL_ORIENTATION": "SENSITIVE_PERSONAL",
    "IND_POLITICAL_AFFILIATION": "SENSITIVE_PERSONAL",
    "IND_TRADE_UNION": "SENSITIVE_PERSONAL",
    # DPDP sensitive — context-required batch.
    # IND_DOB is HIGH (regular adult DOB is personal data but not Section 9).
    "IND_BIOMETRIC": "SENSITIVE_PERSONAL",
    "IND_GENETIC": "SENSITIVE_PERSONAL",
    "IND_DOB": "HIGH",
    "IND_CHILDRENS_DATA": "SENSITIVE_PERSONAL",
}


# ---------------------------------------------------------------------------
# Module-load assertion: every entity that get_indian_recognizers() returns
# must have a sensitivity tier. Missing entries silently default to LOW
# (via DPDP_ENTITY_SENSITIVITY.get(..., "LOW")), which masks bugs and lets
# SENSITIVE_PERSONAL findings get under-reported. Fail fast at import time.
# ---------------------------------------------------------------------------
def _assert_sensitivity_map_complete() -> None:
    declared = {r.supported_entities[0] for r in get_indian_recognizers()}
    missing = declared - set(DPDP_ENTITY_SENSITIVITY.keys())
    if missing:
        raise RuntimeError(
            f"DPDP_ENTITY_SENSITIVITY is missing entries for: {sorted(missing)}. "
            "Every recognizer in get_indian_recognizers() must have a "
            "sensitivity tier — missing entries silently default to LOW and "
            "mask SENSITIVE_PERSONAL findings."
        )


_assert_sensitivity_map_complete()
