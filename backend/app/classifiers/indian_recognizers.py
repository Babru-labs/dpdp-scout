"""
Indian PII Recognizers for DPDP Act compliance.

Extends Microsoft Presidio with India-specific personal data patterns.
These are the "sensitive personal data" categories relevant under the
DPDP Act 2023 and DPDP Rules 2025.

Key insight: global tools (Presidio defaults, AWS Comprehend, Nightfall)
catch US/EU patterns well but miss Aadhaar, PAN, GSTIN, VoterID, Driving
License, Indian phone formats, and IFSC codes. This is the wedge.
"""
from presidio_analyzer import PatternRecognizer, Pattern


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
    
    Note: first digit cannot be 0 or 1 per UIDAI spec, hence [2-9].
    Full validation should also use Verhoeff checksum (TODO: add validator).
    """
    def __init__(self):
        super().__init__(
            supported_entity="IND_AADHAAR",
            patterns=AADHAAR_PATTERNS,
            context=AADHAAR_CONTEXT,
            supported_language="en",
        )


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
    def __init__(self):
        super().__init__(
            supported_entity="IND_GSTIN",
            patterns=GSTIN_PATTERNS,
            context=GSTIN_CONTEXT,
            supported_language="en",
        )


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


# ---------------------------------------------------------------------------
# Registry of all Indian recognizers.
# Usage:
#   analyzer = AnalyzerEngine()
#   for r in get_indian_recognizers():
#       analyzer.registry.add_recognizer(r)
# ---------------------------------------------------------------------------
def get_indian_recognizers():
    """Returns all India-specific PII recognizers for DPDP compliance."""
    return [
        AadhaarRecognizer(),
        PANRecognizer(),
        GSTINRecognizer(),
        VoterIDRecognizer(),
        DrivingLicenseRecognizer(),
        IndianPhoneRecognizer(),
        IFSCRecognizer(),
        IndianBankAccountRecognizer(),
        IndianPassportRecognizer(),
    ]


# Entity sensitivity mapping per DPDP Act interpretation.
# "SENSITIVE" = higher regulatory consequence if leaked.
DPDP_ENTITY_SENSITIVITY = {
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
}
