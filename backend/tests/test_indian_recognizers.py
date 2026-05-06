"""
Tests for Indian PII recognizers.

These demonstrate that the core engine catches Indian PII patterns
that generic Presidio (out of the box) misses. Run with:
    pytest backend/tests/ -v

Aadhaar / GSTIN test vectors are SYNTHETIC and CHECKSUM-VALID — we compute
the check digit from a fixed prefix using our own validator. Never commit
real Aadhaar or GSTIN numbers.

The `analyzer_engine` fixture lives in conftest.py.
"""
import pytest

from app.classifiers.validators import gstin_check_digit, verhoeff_check_digit


# ---------------------------------------------------------------------------
# Synthetic, checksum-valid test identifiers
# ---------------------------------------------------------------------------
def _aadhaar(prefix11: str) -> str:
    """Synthesize a Verhoeff-valid 12-digit Aadhaar from an 11-digit prefix."""
    return prefix11 + str(verhoeff_check_digit(prefix11))


def _gstin(prefix14: str) -> str:
    """Synthesize a checksum-valid 15-char GSTIN from a 14-char prefix."""
    return prefix14 + gstin_check_digit(prefix14)


# Pre-computed at import; cheap (pure Python).
AADHAAR_VALID = _aadhaar("23456789012")           # → "234567890124"
AADHAAR_VALID_2 = _aadhaar("34567890123")
AADHAAR_INVALID_CHECKSUM = "234567890125"          # last digit off by 1 vs AADHAAR_VALID
GSTIN_VALID = _gstin("27ABCPE1234F1Z")             # → "27ABCPE1234F1ZB"


def _spaced(a: str) -> str:
    return f"{a[:4]} {a[4:8]} {a[8:]}"


def _hyphenated(a: str) -> str:
    return f"{a[:4]}-{a[4:8]}-{a[8:]}"


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
class TestAadhaar:
    def test_formatted_aadhaar(self, analyzer_engine):
        text = f"My Aadhaar number is {_spaced(AADHAAR_VALID)}"
        results = analyzer_engine.analyze(text=text, language="en")
        aadhaar = [r for r in results if r.entity_type == "IND_AADHAAR"]
        assert len(aadhaar) == 1
        assert aadhaar[0].score >= 0.85

    def test_hyphenated_aadhaar(self, analyzer_engine):
        text = f"Aadhaar: {_hyphenated(AADHAAR_VALID_2)}"
        results = analyzer_engine.analyze(text=text, language="en")
        aadhaar = [r for r in results if r.entity_type == "IND_AADHAAR"]
        assert len(aadhaar) == 1

    def test_invalid_first_digit_rejected(self, analyzer_engine):
        # Aadhaar never starts with 0 or 1
        text = "1234 5678 9012"
        results = analyzer_engine.analyze(text=text, language="en")
        aadhaar = [r for r in results if r.entity_type == "IND_AADHAAR"]
        assert len(aadhaar) == 0

    def test_invalid_verhoeff_checksum_rejected(self, analyzer_engine):
        """A 12-digit string that fits the Aadhaar regex but fails Verhoeff
        must be dropped by validate_result()."""
        # AADHAAR_INVALID_CHECKSUM matches the regex (starts with 2, 12 digits)
        # but its Verhoeff check digit doesn't match.
        text = f"Aadhaar: {_spaced(AADHAAR_INVALID_CHECKSUM)}"
        results = analyzer_engine.analyze(text=text, language="en")
        aadhaar = [r for r in results if r.entity_type == "IND_AADHAAR"]
        assert len(aadhaar) == 0, (
            f"Expected validate_result() to drop {AADHAAR_INVALID_CHECKSUM}, "
            f"got {[(r.entity_type, r.score) for r in aadhaar]}"
        )


class TestPAN:
    def test_valid_pan(self, analyzer_engine):
        text = "PAN: ABCPE1234F"
        results = analyzer_engine.analyze(text=text, language="en")
        pan = [r for r in results if r.entity_type == "IND_PAN"]
        assert len(pan) == 1
        assert pan[0].score >= 0.75


class TestGSTIN:
    def test_valid_gstin(self, analyzer_engine):
        text = f"Our GSTIN is {GSTIN_VALID}"
        results = analyzer_engine.analyze(text=text, language="en")
        gstin = [r for r in results if r.entity_type == "IND_GSTIN"]
        assert len(gstin) == 1

    def test_invalid_gstin_checksum_rejected(self, analyzer_engine):
        """A 15-char string matching the GSTIN regex but with a wrong check
        digit must be dropped by validate_result()."""
        # Take a valid GSTIN and bump the check char to a deliberately wrong
        # alphanumeric value. Two attempts to ensure neither happens to be
        # the real check char.
        prefix = GSTIN_VALID[:14]
        real_cd = GSTIN_VALID[14]
        bad_cd = "0" if real_cd != "0" else "1"
        bad_gstin = prefix + bad_cd
        text = f"Our GSTIN is {bad_gstin}"
        results = analyzer_engine.analyze(text=text, language="en")
        gstin = [r for r in results if r.entity_type == "IND_GSTIN"]
        assert len(gstin) == 0, (
            f"Expected validate_result() to drop {bad_gstin}, "
            f"got {[(r.entity_type, r.score) for r in gstin]}"
        )


class TestIndianPhone:
    def test_mobile_with_country_code(self, analyzer_engine):
        text = "Call me at +91 9876543210"
        results = analyzer_engine.analyze(text=text, language="en")
        phone = [r for r in results if r.entity_type == "IND_PHONE"]
        assert len(phone) >= 1

    def test_mobile_without_country_code(self, analyzer_engine):
        text = "mobile: 9876543210"
        results = analyzer_engine.analyze(text=text, language="en")
        phone = [r for r in results if r.entity_type == "IND_PHONE"]
        assert len(phone) >= 1


class TestIFSC:
    def test_valid_ifsc(self, analyzer_engine):
        text = "IFSC: HDFC0001234"
        results = analyzer_engine.analyze(text=text, language="en")
        ifsc = [r for r in results if r.entity_type == "IND_IFSC"]
        assert len(ifsc) == 1


class TestComplianceScenario:
    """End-to-end scenario that mimics a real customer support log."""

    def test_support_ticket_exposes_multiple_pii(self, analyzer_engine):
        text = (
            f"Customer ticket #1234: User Rahul Sharma called from +91 9876543210 "
            f"asking about refund. His PAN is ABCPE1234F and Aadhaar {_spaced(AADHAAR_VALID)}. "
            "Bank transfer to HDFC0001234."
        )
        results = analyzer_engine.analyze(text=text, language="en")
        entity_types = {r.entity_type for r in results}
        assert "IND_AADHAAR" in entity_types
        assert "IND_PAN" in entity_types
        assert "IND_PHONE" in entity_types
        assert "IND_IFSC" in entity_types
        # This is gold for a DPDP violation demo: 4 types of PII in one log line


# ===========================================================================
# Health batch — 8 new recognizers covering ABDM, hospital records,
# medical codes, prescriptions, and insurance.
# ===========================================================================

# ---------------------------------------------------------------------------
# Synthetic, checksum-valid health identifiers
# ---------------------------------------------------------------------------
def _abha_number(prefix13: str) -> str:
    """Synthesize a Verhoeff-valid 14-digit ABHA Number from a 13-digit prefix."""
    return prefix13 + str(verhoeff_check_digit(prefix13))


ABHA_NUMBER_VALID = _abha_number("1234567890101")     # 14 digits, Verhoeff-valid
ABHA_NUMBER_VALID_2 = _abha_number("2345678901202")
ABHA_NUMBER_BAD_CHECKSUM = ABHA_NUMBER_VALID[:-1] + (
    "0" if ABHA_NUMBER_VALID[-1] != "0" else "1"
)


def _abha_spaced(n: str) -> str:
    """Format a 14-digit ABHA Number as XX-XXXX-XXXX-XXXX."""
    return f"{n[:2]}-{n[2:6]}-{n[6:10]}-{n[10:]}"


class TestABHANumber:
    def test_valid_abha_number_with_separator(self, analyzer_engine):
        text = f"ABHA number: {_abha_spaced(ABHA_NUMBER_VALID)}"
        results = analyzer_engine.analyze(text=text, language="en")
        abha = [r for r in results if r.entity_type == "IND_ABHA_NUMBER"]
        assert len(abha) == 1
        assert abha[0].score >= 0.85

    def test_valid_abha_number_no_separator(self, analyzer_engine):
        text = f"abha {ABHA_NUMBER_VALID_2} for patient"
        results = analyzer_engine.analyze(text=text, language="en")
        abha = [r for r in results if r.entity_type == "IND_ABHA_NUMBER"]
        assert len(abha) == 1

    def test_invalid_verhoeff_checksum_rejected(self, analyzer_engine):
        text = f"abha number {ABHA_NUMBER_BAD_CHECKSUM}"
        results = analyzer_engine.analyze(text=text, language="en")
        abha = [r for r in results if r.entity_type == "IND_ABHA_NUMBER"]
        assert len(abha) == 0, (
            f"Expected validate_result() to drop {ABHA_NUMBER_BAD_CHECKSUM}; "
            f"got {[(r.entity_type, r.score) for r in abha]}"
        )

    def test_aadhaar_length_is_not_picked_up(self, analyzer_engine):
        """A Verhoeff-valid 12-digit Aadhaar must not match IND_ABHA_NUMBER
        (length 14 required)."""
        from tests.test_indian_recognizers import AADHAAR_VALID
        text = f"Aadhaar {AADHAAR_VALID}"
        results = analyzer_engine.analyze(text=text, language="en")
        abha = [r for r in results if r.entity_type == "IND_ABHA_NUMBER"]
        assert len(abha) == 0


class TestABHAAddress:
    def test_valid_abha_address(self, analyzer_engine):
        text = "ABHA address: rahul.sharma@abdm"
        results = analyzer_engine.analyze(text=text, language="en")
        abha = [r for r in results if r.entity_type == "IND_ABHA_ADDRESS"]
        assert len(abha) == 1

    def test_sandbox_suffix_matches(self, analyzer_engine):
        text = "PHR address: priya.patel@sbx"
        results = analyzer_engine.analyze(text=text, language="en")
        abha = [r for r in results if r.entity_type == "IND_ABHA_ADDRESS"]
        assert len(abha) == 1

    def test_abha_address_wins_over_email(self, analyzer_engine):
        """ABHA Address pattern (0.95) plus context boost should beat
        EMAIL_ADDRESS for @abdm and @sbx suffixes specifically.

        Documents: both recognizers fire. classify_sample's per-value voting
        picks the higher-scoring entity. We assert IND_ABHA_ADDRESS wins;
        EMAIL_ADDRESS may or may not also be in the result list (both is
        acceptable), but the dominant per-value vote must be IND_ABHA_ADDRESS.
        """
        text = "abha address: rahul.sharma@abdm"
        results = analyzer_engine.analyze(text=text, language="en")
        # Entities found at the @abdm position
        at_abha = [r for r in results if r.start <= text.index("rahul") and r.end >= text.index("@abdm") + 5]
        assert any(r.entity_type == "IND_ABHA_ADDRESS" for r in at_abha)
        # The IND_ABHA_ADDRESS score must beat any competing EMAIL/EMAIL_ADDRESS
        abha_score = max(r.score for r in at_abha if r.entity_type == "IND_ABHA_ADDRESS")
        email_scores = [r.score for r in at_abha if r.entity_type in ("EMAIL_ADDRESS", "EMAIL")]
        if email_scores:
            assert abha_score >= max(email_scores), (
                f"ABHA Address score {abha_score} did not beat email "
                f"recognizer score {max(email_scores)}"
            )


class TestUHID:
    def test_uhid_prefixed(self, analyzer_engine):
        text = "Patient UHID: A12345678 admitted on Monday"
        results = analyzer_engine.analyze(text=text, language="en")
        uhid = [r for r in results if r.entity_type == "IND_UHID"]
        assert len(uhid) >= 1

    def test_mrn_prefixed(self, analyzer_engine):
        text = "MRN-A98765432 was discharged"
        results = analyzer_engine.analyze(text=text, language="en")
        uhid = [r for r in results if r.entity_type == "IND_UHID"]
        assert len(uhid) >= 1

    def test_aadhaar_wins_over_uhid_for_12digit_verhoeff(self, analyzer_engine):
        """Regression guard: a Verhoeff-valid 12-digit string must classify
        as IND_AADHAAR (score 1.0 after checksum), not IND_UHID (0.3). This
        protects against the bare-numeric UHID pattern stealing matches."""
        from tests.test_indian_recognizers import AADHAAR_VALID
        text = f"id is {AADHAAR_VALID}"
        results = analyzer_engine.analyze(text=text, language="en")
        # Both may fire on the same span; Aadhaar should outrank UHID per-span
        aadhaar = [r for r in results if r.entity_type == "IND_AADHAAR"]
        uhid = [r for r in results if r.entity_type == "IND_UHID"]
        assert aadhaar, "Expected IND_AADHAAR for Verhoeff-valid 12-digit"
        if uhid:
            assert max(r.score for r in aadhaar) > max(r.score for r in uhid)


class TestHFRID:
    def test_hfr_id_with_context(self, analyzer_engine):
        text = "HFR ID: 1234-5678-9012 for the facility"
        results = analyzer_engine.analyze(text=text, language="en")
        hfr = [r for r in results if r.entity_type == "IND_HFR_ID"]
        assert len(hfr) >= 1

    def test_aadhaar_wins_over_hfr_for_12digit_verhoeff(self, analyzer_engine):
        """Regression guard: 12-digit Verhoeff-valid strings classify as
        Aadhaar, not HFR (Aadhaar 1.0 > HFR 0.6)."""
        from tests.test_indian_recognizers import AADHAAR_VALID
        text = f"facility id {AADHAAR_VALID}"
        results = analyzer_engine.analyze(text=text, language="en")
        aadhaar = [r for r in results if r.entity_type == "IND_AADHAAR"]
        hfr = [r for r in results if r.entity_type == "IND_HFR_ID"]
        assert aadhaar
        if hfr:
            assert max(r.score for r in aadhaar) > max(r.score for r in hfr)


class TestHPRID:
    def test_hpr_id_with_context(self, analyzer_engine):
        text = "HPR ID: 1234-5678-9012-34 for Dr Sharma"
        results = analyzer_engine.analyze(text=text, language="en")
        hpr = [r for r in results if r.entity_type == "IND_HPR_ID"]
        assert len(hpr) >= 1

    def test_abha_number_wins_over_hpr_for_14digit_verhoeff(self, analyzer_engine):
        """Regression guard: 14-digit Verhoeff-valid strings classify as
        ABHA Number (1.0 after checksum), not HPR (0.55 no checksum)."""
        text = f"id {ABHA_NUMBER_VALID}"
        results = analyzer_engine.analyze(text=text, language="en")
        abha = [r for r in results if r.entity_type == "IND_ABHA_NUMBER"]
        hpr = [r for r in results if r.entity_type == "IND_HPR_ID"]
        assert abha
        if hpr:
            assert max(r.score for r in abha) > max(r.score for r in hpr)


class TestICD10:
    def test_with_period_and_context(self, analyzer_engine):
        text = "Diagnosis code E11.9 (Type 2 diabetes)"
        results = analyzer_engine.analyze(text=text, language="en")
        icd = [r for r in results if r.entity_type == "IND_ICD10"]
        assert len(icd) >= 1
        assert max(r.score for r in icd) >= 0.85

    def test_3char_form_with_context(self, analyzer_engine):
        text = "Primary diagnosis: I10 (essential hypertension)"
        results = analyzer_engine.analyze(text=text, language="en")
        icd = [r for r in results if r.entity_type == "IND_ICD10"]
        assert len(icd) >= 1

    def test_bare_3char_without_context_does_not_classify(self, analyzer_engine):
        """A bare 'E11' with no diagnosis context should NOT clear the
        classifier's threshold. Recognizer fires at 0.4, below the 0.5
        confidence threshold in classify_sample."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        # No column, no context — pure noise.
        result = clf.classify_sample(["E11", "I10", "F33", "J44", "K35"] * 2, column_name=None)
        # Either no result, or not classified as ICD-10
        assert result is None or result.entity_type != "IND_ICD10", (
            f"Expected bare 3-char codes to fail without context; got {result}"
        )


class TestPrescriptionRx:
    def test_rx_prefixed(self, analyzer_engine):
        text = "Prescription Rx-A123456789 dispensed"
        results = analyzer_engine.analyze(text=text, language="en")
        rx = [r for r in results if r.entity_type == "IND_PRESCRIPTION_RX"]
        assert len(rx) >= 1

    def test_lowercase_rx(self, analyzer_engine):
        text = "rx number rx#9876543210AB"
        results = analyzer_engine.analyze(text=text, language="en")
        rx = [r for r in results if r.entity_type == "IND_PRESCRIPTION_RX"]
        assert len(rx) >= 1


class TestInsurancePolicy:
    def test_star_health_format(self, analyzer_engine):
        text = "Policy P/123456/12/2024/123456 for Smt. Kumari"
        results = analyzer_engine.analyze(text=text, language="en")
        policy = [r for r in results if r.entity_type == "IND_INSURANCE_POLICY"]
        assert len(policy) >= 1
        assert max(r.score for r in policy) >= 0.9

    def test_generic_policy_prefix(self, analyzer_engine):
        text = "Mediclaim POLICY-A123456789BCD"
        results = analyzer_engine.analyze(text=text, language="en")
        policy = [r for r in results if r.entity_type == "IND_INSURANCE_POLICY"]
        assert len(policy) >= 1


class TestHealthEndToEndScenario:
    """End-to-end: a hospital discharge note triggers multiple health
    entities + the DPDP-HEALTH-01 rule."""

    def test_discharge_note_triggers_health_rule(self):
        """Mini-integration: synthesize ScanFindings and run them through
        DPDPRulesEngine to confirm the new health rule fires and produces
        a HIGH-severity gap with the right rule_id and citation."""
        from app.compliance.dpdp_rules import DPDPRulesEngine, Severity
        from app.scanners.base import DataStore, DataStoreType, ScanFinding

        store = DataStore(
            store_type=DataStoreType.RDS_TABLE,
            identifier="arn:aws:rds:ap-south-1:111122223333:db:patient_records",
            display_name="patient_records",
            region="ap-south-1",
            is_encrypted=True,
            is_publicly_accessible=False,
        )
        findings = [
            ScanFinding(
                data_store=store, field_name="abha_number",
                entity_type="IND_ABHA_NUMBER", confidence=1.0,
                sensitivity="SENSITIVE_PERSONAL",
            ),
            ScanFinding(
                data_store=store, field_name="primary_diagnosis",
                entity_type="IND_ICD10", confidence=0.85,
                sensitivity="SENSITIVE_PERSONAL",
            ),
            ScanFinding(
                data_store=store, field_name="mediclaim_no",
                entity_type="IND_INSURANCE_POLICY", confidence=0.9,
                sensitivity="SENSITIVE_PERSONAL",
            ),
        ]
        gaps = DPDPRulesEngine().evaluate(findings, [store])
        health_gaps = [g for g in gaps if g.rule_id == "DPDP-HEALTH-01"]
        assert len(health_gaps) == 1
        gap = health_gaps[0]
        assert gap.severity == Severity.HIGH
        # Citation lists multiple sections plurally ("Sections 4 ..., 8 ...").
        # Assert on substrings that survive that wording.
        assert "DPDP Act 2023" in gap.dpdp_citation
        assert "8" in gap.dpdp_citation and "4" in gap.dpdp_citation
        assert "patient_records" in gap.affected_resources
        # Evidence should list every distinct entity type
        assert set(gap.evidence["entity_types"]) == {
            "IND_ABHA_NUMBER", "IND_ICD10", "IND_INSURANCE_POLICY",
        }

    def test_payment_card_end_to_end(self):
        """Mini-integration: a customer_payments table with CREDIT_CARD +
        IND_CVV findings triggers DPDP-PAYMENT-01 at HIGH severity (CVV
        present), and unencrypted storage bumps the unencrypted-data rule
        to CRITICAL because card data is HIGH-sensitivity (not
        SENSITIVE_PERSONAL — finance is HIGH; CRITICAL bump is gated on
        SENSITIVE_PERSONAL only)."""
        from app.compliance.dpdp_rules import DPDPRulesEngine, Severity
        from app.scanners.base import DataStore, DataStoreType, ScanFinding

        encrypted_store = DataStore(
            store_type=DataStoreType.RDS_TABLE,
            identifier="arn:aws:rds:ap-south-1:111122223333:db:customer_payments",
            display_name="customer_payments",
            region="ap-south-1",
            is_encrypted=True,
            is_publicly_accessible=False,
        )
        findings = [
            ScanFinding(
                data_store=encrypted_store, field_name="card_number",
                entity_type="CREDIT_CARD", confidence=1.0, sensitivity="HIGH",
            ),
            ScanFinding(
                data_store=encrypted_store, field_name="cvv",
                entity_type="IND_CVV", confidence=0.55, sensitivity="HIGH",
            ),
        ]
        gaps = DPDPRulesEngine().evaluate(findings, [encrypted_store])
        payment_gaps = [g for g in gaps if g.rule_id == "DPDP-PAYMENT-01"]
        assert len(payment_gaps) == 1
        assert payment_gaps[0].severity == Severity.HIGH
        assert payment_gaps[0].evidence["cvv_present"] is True
        assert "PCI-DSS" in payment_gaps[0].dpdp_citation
        assert "RBI" in payment_gaps[0].dpdp_citation

    def test_payment_card_without_cvv_is_medium(self):
        """Card numbers alone (no CVV) → MEDIUM severity payment-card gap."""
        from app.compliance.dpdp_rules import DPDPRulesEngine, Severity
        from app.scanners.base import DataStore, DataStoreType, ScanFinding

        store = DataStore(
            store_type=DataStoreType.S3_BUCKET,
            identifier="arn:aws:s3:::tokenized-pans",
            display_name="tokenized-pans",
            region="ap-south-1",
            is_encrypted=True,
            is_publicly_accessible=False,
        )
        findings = [
            ScanFinding(
                data_store=store, field_name="card_number",
                entity_type="CREDIT_CARD", confidence=1.0, sensitivity="HIGH",
            ),
        ]
        gaps = DPDPRulesEngine().evaluate(findings, [store])
        payment_gaps = [g for g in gaps if g.rule_id == "DPDP-PAYMENT-01"]
        assert len(payment_gaps) == 1
        assert payment_gaps[0].severity == Severity.MEDIUM

    def test_health_data_in_unencrypted_store_is_critical(self):
        """When health data is in an unencrypted store, the unencrypted-data
        rule should bump from HIGH to CRITICAL because the finding's
        sensitivity is SENSITIVE_PERSONAL. And the health-specific rule
        should also fire alongside."""
        from app.compliance.dpdp_rules import DPDPRulesEngine, Severity
        from app.scanners.base import DataStore, DataStoreType, ScanFinding

        store = DataStore(
            store_type=DataStoreType.S3_BUCKET,
            identifier="arn:aws:s3:::leaky-health-bucket",
            display_name="leaky-health-bucket",
            region="ap-south-1",
            is_encrypted=False,           # the kicker
            is_publicly_accessible=False,
        )
        findings = [
            ScanFinding(
                data_store=store, field_name="abha_number",
                entity_type="IND_ABHA_NUMBER", confidence=1.0,
                sensitivity="SENSITIVE_PERSONAL",
            ),
        ]
        gaps = DPDPRulesEngine().evaluate(findings, [store])
        unencrypted = [g for g in gaps if g.rule_id == "DPDP-008-4-A"]
        assert len(unencrypted) == 1
        assert unencrypted[0].severity == Severity.CRITICAL
        # And the health rule still fires too
        assert any(g.rule_id == "DPDP-HEALTH-01" for g in gaps)


# ===========================================================================
# Finance batch A — payment instruments, UPI, EPFO UAN, demat, CVV.
# ===========================================================================

# Industry test card numbers — safe to commit (every payments SDK ships them).
_VISA_VALID = "4111111111111111"
_MC_VALID = "5500000000000004"
_AMEX_VALID = "340000000000009"
_VISA_INVALID_LUHN = "4111111111111112"

# RuPay 81/82 — Luhn-valid. Computed from prefixes via Luhn check digit.
_RUPAY_81_VALID = "8100000000000002"   # luhn(81000000000000) = 2
_RUPAY_82_VALID = "8245678901234568"   # luhn(8245678901234560 prefix) = 8
_RUPAY_82_BAD_LUHN = "8200000000000000"

# UAN: 12-digit Verhoeff-valid. Use a prefix that does NOT collide with
# Aadhaar (Aadhaar requires first digit [2-9]; we use prefix starting with
# 1 to ensure ONLY UAN fires).
_UAN_PREFIX_NO_AADHAAR_COLLISION = "12345678901"
_UAN_VALID_NO_COLLISION = (
    _UAN_PREFIX_NO_AADHAAR_COLLISION + str(verhoeff_check_digit(_UAN_PREFIX_NO_AADHAAR_COLLISION))
)
# UAN-shaped string that ALSO satisfies Aadhaar's [2-9] constraint
_UAN_PREFIX_AADHAAR_COLLISION = "23456789012"
_UAN_VALID_COLLIDES_WITH_AADHAAR = (
    _UAN_PREFIX_AADHAAR_COLLISION + str(verhoeff_check_digit(_UAN_PREFIX_AADHAAR_COLLISION))
)


class TestCreditCard:
    """Confirms Presidio's predefined CREDIT_CARD recognizer is loaded and
    handles Visa / Mastercard / Amex. RuPay 60/65/508 are also covered by
    Presidio; 81/82 are covered by our IND_RUPAY (see TestRuPay)."""

    def test_visa_test_card_matches(self, analyzer_engine):
        text = f"card {_VISA_VALID}"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "CREDIT_CARD"]
        assert len(results) == 1
        assert results[0].score == 1.0

    def test_mastercard_test_card_matches(self, analyzer_engine):
        text = f"card {_MC_VALID}"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "CREDIT_CARD"]
        assert len(results) == 1

    def test_amex_test_card_matches(self, analyzer_engine):
        text = f"card {_AMEX_VALID}"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "CREDIT_CARD"]
        assert len(results) == 1

    def test_invalid_luhn_rejected(self, analyzer_engine):
        text = f"card {_VISA_INVALID_LUHN}"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "CREDIT_CARD"]
        assert len(results) == 0

    def test_rupay_60_covered_by_presidio(self, analyzer_engine):
        """RuPay BIN 60 is handled by Presidio's CREDIT_CARD regex
        (overlaps the 6\\d{3} clause). Documents the partial coverage that
        justifies our narrow IND_RUPAY recognizer for 81/82 only."""
        rupay_60 = "6073849700004947"  # publicly published Luhn-valid test
        text = f"card {rupay_60}"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "CREDIT_CARD"]
        assert len(results) == 1


class TestRuPay:
    def test_rupay_81_luhn_valid(self, analyzer_engine):
        text = f"card {_RUPAY_81_VALID}"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_RUPAY"]
        assert len(results) == 1
        assert results[0].score == 1.0

    def test_rupay_82_luhn_valid(self, analyzer_engine):
        text = f"card {_RUPAY_82_VALID}"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_RUPAY"]
        assert len(results) == 1

    def test_rupay_82_luhn_invalid_rejected(self, analyzer_engine):
        text = f"card {_RUPAY_82_BAD_LUHN}"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_RUPAY"]
        assert len(results) == 0

    def test_rupay_does_not_double_fire_on_60_prefix(self, analyzer_engine):
        """IND_RUPAY's regex is scoped to 81/82 specifically so it does not
        collide with Presidio's CREDIT_CARD on 60/65/508 ranges."""
        text = "card 6073849700004947"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_RUPAY"]
        assert len(results) == 0


class TestUPI:
    def test_phonepe_handle(self, analyzer_engine):
        text = "Pay to rahul.sharma@phonepe for the bill"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_UPI_ID"]
        assert len(results) == 1

    def test_paytm_handle(self, analyzer_engine):
        text = "amit@paytm is my upi id"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_UPI_ID"]
        assert len(results) == 1

    def test_googlepay_oksbi_handle(self, analyzer_engine):
        text = "priya.patel@oksbi"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_UPI_ID"]
        assert len(results) == 1

    def test_upi_does_not_get_overshadowed_by_email(self, analyzer_engine):
        """EMAIL_ADDRESS doesn't fire on @<psp> handles in practice (Presidio's
        regex requires a TLD-like suffix). If it ever does, our 0.95 score
        ties or beats. Document the dominant winner per-span."""
        text = "vpa: rahul@phonepe"
        results = analyzer_engine.analyze(text=text, language="en")
        upi = [r for r in results if r.entity_type == "IND_UPI_ID"]
        assert upi
        emails = [r for r in results if r.entity_type in ("EMAIL_ADDRESS", "EMAIL")]
        if emails:
            assert max(r.score for r in upi) >= max(r.score for r in emails)

    def test_unknown_psp_does_not_match(self, analyzer_engine):
        """Random @suffix that's not in IND_UPI_PSPS should not fire UPI."""
        text = "rahul@somerandombank"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_UPI_ID"]
        assert len(results) == 0


class TestUAN:
    def test_uan_no_aadhaar_collision_classifies_as_uan(self, analyzer_engine):
        """Verhoeff-valid 12-digit string starting with 1 cannot match
        Aadhaar (regex requires [2-9] first digit). UAN wins outright."""
        text = f"uan {_UAN_VALID_NO_COLLISION}"
        results = analyzer_engine.analyze(text=text, language="en")
        uan = [r for r in results if r.entity_type == "IND_UAN"]
        aadhaar = [r for r in results if r.entity_type == "IND_AADHAAR"]
        assert uan
        assert not aadhaar, "Aadhaar regex must require first digit [2-9]"

    def test_uan_invalid_verhoeff_rejected(self, analyzer_engine):
        bad = _UAN_VALID_NO_COLLISION[:-1] + (
            "0" if _UAN_VALID_NO_COLLISION[-1] != "0" else "1"
        )
        text = f"uan {bad}"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_UAN"]
        assert len(results) == 0

    def test_aadhaar_wins_tie_for_ambiguous_12digit_verhoeff(self, analyzer_engine):
        """When BOTH IND_AADHAAR and IND_UAN match (12-digit Verhoeff-valid
        starting with [2-9]), both clamp to 1.0 via validate_result. Per
        registration order in get_indian_recognizers(), Aadhaar is first
        — so classify_sample's max() picks Aadhaar.

        Rationale (see UANRecognizer comment): misclassifying UAN as Aadhaar
        is the safer compliance posture; Aadhaar triggers UIDAI-specific
        rules with stronger duties."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        # 5 distinct Verhoeff-valid samples that match BOTH regexes.
        prefixes = ["23456789012", "34567890123", "45678901234",
                    "56789012345", "67890123456"]
        ambiguous = [p + str(verhoeff_check_digit(p)) for p in prefixes]
        # No column name → no context — pure tie scenario.
        result = clf.classify_sample(ambiguous, column_name=None)
        assert result is not None
        assert result.entity_type == "IND_AADHAAR", (
            f"Expected Aadhaar to win tie; got {result.entity_type}"
        )

    def test_uan_reachable_via_column_fallback_on_non_verhoeff_data(self):
        """If a value isn't Verhoeff-valid (Aadhaar AND UAN both drop),
        classify_sample returns None. The orchestrator's classify_column_name
        fallback then routes a "uan_no" column to IND_UAN."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        # 12-digit but Verhoeff-invalid
        result = clf.classify_sample(["123456789012"] * 5, column_name="uan_no")
        # classify_sample may return None (both validates failed) or some
        # other low-confidence non-PII result. Either way, the column-name
        # fallback should resolve to IND_UAN:
        assert clf.classify_column_name("uan_no") == "IND_UAN"


class TestDemat:
    def test_nsdl_in_prefix_matches(self, analyzer_engine):
        text = "Demat IN30012345678901"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_DEMAT"]
        assert len(results) == 1
        assert results[0].score >= 0.9  # NSDL pattern is structurally diagnostic

    def test_cdsl_bare16_loses_to_credit_card_when_luhn_valid(self, analyzer_engine):
        """A Luhn-valid 16-digit number in a "card_number" context should
        classify as CREDIT_CARD (1.0), not IND_DEMAT (0.4)."""
        text = f"card_number {_VISA_VALID}"
        results = analyzer_engine.analyze(text=text, language="en")
        cc = [r for r in results if r.entity_type == "CREDIT_CARD"]
        demat = [r for r in results if r.entity_type == "IND_DEMAT"]
        assert cc
        if demat:
            assert max(r.score for r in cc) > max(r.score for r in demat)

    def test_cdsl_bare16_classify_column_name_routes_to_demat(self):
        """A "demat_no" column with bare-16 values should at minimum be
        catchable via classify_column_name's "demat" hint. Note: spaCy NER
        often tags bare 16-digit strings as PERSON in classify_sample (0.85),
        beating IND_DEMAT's 0.4 base + context boost. The orchestrator
        currently records the classify_sample winner, which is a known
        limitation for non-checksummed numeric IDs in non-card columns.
        Documenting the column-name fallback path here."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        assert clf.classify_column_name("demat_no") == "IND_DEMAT"
        assert clf.classify_column_name("dp_id") == "IND_DEMAT"
        assert clf.classify_column_name("boid") == "IND_DEMAT"
        # Note: "demat_account" classifies as IND_BANK_ACCOUNT because
        # IND_BANK_ACCOUNT's "account" hint is declared earlier in
        # name_hints. Genuine ambiguity — leaving as-is.


class TestCVV:
    def test_cvv_in_text_with_card_context(self, analyzer_engine):
        text = f"Card {_VISA_VALID} CVV 123 expires 12/27"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_CVV"]
        assert len(results) >= 1

    def test_cvv_column_classify_sample(self):
        """A column literally named "cvv" with 3-digit values: the 0.2 base
        score plus context boost should clear classify_sample's 0.5 threshold.
        This exercises the column-name-as-context path."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        result = clf.classify_sample(
            ["123", "456", "789", "234", "567"], column_name="cvv"
        )
        assert result is not None
        assert result.entity_type == "IND_CVV", (
            f"Expected IND_CVV via classify_sample, got {result.entity_type}"
        )

    def test_cvv_column_classify_column_name(self):
        """The name_hints fallback also routes "cvv" to IND_CVV — useful
        when classify_sample returns nothing (e.g., schema-only scan)."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        assert clf.classify_column_name("cvv") == "IND_CVV"
        assert clf.classify_column_name("cvc") == "IND_CVV"
        assert clf.classify_column_name("card_verification") == "IND_CVV"

    def test_generic_numeric_column_does_not_classify_as_cvv(self):
        """A column called "code" or "phone_last3" with 3-digit values must
        NOT classify as IND_CVV — neither column name nor context hints CVV."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        for col in ("code", "rank", "score"):
            result = clf.classify_sample(["123", "456", "789", "234", "567"], column_name=col)
            if result is not None:
                assert result.entity_type != "IND_CVV", (
                    f"Generic numeric column '{col}' must not classify as CVV; "
                    f"got {result.entity_type}"
                )

    def test_phone_last3_does_not_classify_as_cvv(self):
        """phone_last3 → IND_PHONE via name_hint (because "phone" is in
        name_hints['IND_PHONE']), NOT IND_CVV."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        # The name_hint result for "phone_last3"
        assert clf.classify_column_name("phone_last3") == "IND_PHONE"


# ===========================================================================
# Finance batch B — corporate / tax / investment identifiers.
# ===========================================================================

# Public-record CINs from MCA filings (safe to commit — not personal data).
_CIN_RELIANCE = "L17110MH1973PLC019786"   # Reliance Industries
_CIN_TCS = "L22210MH1995PLC084781"        # TCS
_CIN_INFOSYS = "L85110KA1981PLC013115"    # Infosys

_TAN_VALID = "BLRA12345C"                 # Bangalore-issued, structurally valid


class TestCIN:
    def test_reliance_cin_matches(self, analyzer_engine):
        text = f"Company CIN: {_CIN_RELIANCE}"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_CIN"]
        assert len(results) == 1
        assert results[0].score >= 0.95

    def test_multiple_public_cins(self, analyzer_engine):
        text = f"CINs: {_CIN_TCS}, {_CIN_INFOSYS}"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_CIN"]
        assert len(results) == 2

    def test_lowercase_cin_matches(self, analyzer_engine):
        """Presidio applies re.IGNORECASE to PatternRecognizer regexes by
        default — same as Aadhaar/PAN/GSTIN. Lowercase CINs in user-typed
        text (support tickets, internal docs) are matched. Documenting the
        actual behavior; this is a feature, not a bug."""
        text = "company cin: l17110mh1973plc019786"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_CIN"]
        assert len(results) == 1

    def test_cin_does_not_trigger_din_substring_match(self, analyzer_engine):
        """A 21-char CIN must NOT cause IND_DIN to fire on any 8-digit
        substring — \\b boundaries combined with letters in the CIN
        prevent partial extraction."""
        text = f"CIN {_CIN_RELIANCE}"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_DIN"]
        assert len(results) == 0


class TestDIN:
    def test_din_with_context_classifies(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        result = clf.classify_sample(
            ["12345678", "23456789", "34567890", "45678901", "56789012"],
            column_name="din",
        )
        assert result is not None
        assert result.entity_type == "IND_DIN"

    def test_bare_8digit_does_not_classify(self):
        """8-digit numbers without DIN context should NOT classify as DIN.
        Score 0.4 is below the 0.5 detection threshold; only context boost
        elevates it. May classify as something else (UHID etc.) or None."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        result = clf.classify_sample(
            ["12345678", "23456789", "34567890", "45678901", "56789012"],
            column_name=None,
        )
        if result is not None:
            assert result.entity_type != "IND_DIN", (
                f"Bare 8-digit must not classify as DIN; got {result.entity_type}"
            )

    def test_din_via_column_name_fallback(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        assert clf.classify_column_name("din") == "IND_DIN"
        assert clf.classify_column_name("din_no") == "IND_DIN"
        assert clf.classify_column_name("director_din") == "IND_DIN"


class TestTAN:
    def test_tan_matches(self, analyzer_engine):
        text = f"TAN: {_TAN_VALID}"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_TAN"]
        assert len(results) == 1
        assert results[0].score >= 0.95

    def test_tan_does_not_match_pan_shape(self, analyzer_engine):
        """PAN (5 letters + 4 digits + 1 letter) must NOT match TAN regex
        (4 letters + 5 digits + 1 letter). Different shapes."""
        text = "PAN: ABCPE1234F"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_TAN"]
        assert len(results) == 0

    def test_pan_does_not_match_tan_shape(self, analyzer_engine):
        """Reverse: TAN value must not be picked up by PAN recognizer."""
        text = f"TAN: {_TAN_VALID}"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_PAN"]
        assert len(results) == 0

    def test_tan_and_pan_in_same_text_each_route_correctly(self, analyzer_engine):
        text = f"TAN: {_TAN_VALID} and PAN: ABCPE1234F"
        results = analyzer_engine.analyze(text=text, language="en")
        tans = [(text[r.start:r.end]) for r in results if r.entity_type == "IND_TAN"]
        pans = [(text[r.start:r.end]) for r in results if r.entity_type == "IND_PAN"]
        assert tans == [_TAN_VALID]
        assert pans == ["ABCPE1234F"]


class TestMutualFundFolio:
    def test_slash_separated_with_context(self, analyzer_engine):
        text = "Folio number 12345678/01 in HDFC scheme"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_MUTUAL_FUND_FOLIO"]
        assert len(results) >= 1

    def test_slash_separated_without_context_still_fires(self, analyzer_engine):
        """Documented behavior: slash-separated pattern at 0.7 fires WITHOUT
        context because 0.7 > classify_sample's 0.5 threshold. This is
        intended — the slash + 8-10 digit shape is distinctive enough."""
        text = "12345678/01"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_MUTUAL_FUND_FOLIO"]
        assert len(results) == 1

    def test_pan_shape_not_misclassified_as_folio(self):
        """PAN's 0.95 score wins over folio's generic alphanumeric 0.3."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        # Pure PAN samples — should classify as IND_PAN, not folio
        pan_samples = ["ABCPE1234F", "PQRSE5678G", "XYZCE9012K"]
        result = clf.classify_sample(pan_samples * 4, column_name=None)
        assert result is not None
        assert result.entity_type == "IND_PAN", (
            f"PAN must beat folio; got {result.entity_type}"
        )

    def test_folio_via_column_name_fallback(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        assert clf.classify_column_name("folio_no") == "IND_MUTUAL_FUND_FOLIO"
        assert clf.classify_column_name("mf_folio") == "IND_MUTUAL_FUND_FOLIO"
        assert clf.classify_column_name("mutual_fund_folio") == "IND_MUTUAL_FUND_FOLIO"


class TestLICPolicy:
    def test_lic_9digit_with_lic_context(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        result = clf.classify_sample(
            ["123456789", "234567890", "345678901", "456789012", "567890123"],
            column_name="lic_no",
        )
        assert result is not None
        assert result.entity_type == "IND_LIC_POLICY"

    def test_lic_8digit_with_lic_context(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        result = clf.classify_sample(
            ["12345678", "23456789", "34567890", "45678901", "56789012"],
            column_name="lic_no",
        )
        assert result is not None
        assert result.entity_type == "IND_LIC_POLICY"

    def test_bare_8digit_no_context_not_lic(self):
        """8-digit without context: LIC's 8-digit pattern is at 0.3 — far
        below 0.5 threshold. Doesn't fire."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        result = clf.classify_sample(
            ["12345678", "23456789", "34567890", "45678901", "56789012"],
            column_name=None,
        )
        if result is not None:
            assert result.entity_type != "IND_LIC_POLICY"

    def test_din_vs_lic_disambiguated_by_context(self):
        """8-digit value: DIN context routes to DIN; LIC context routes to LIC."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        samples = ["12345678", "23456789", "34567890", "45678901", "56789012"]
        din_result = clf.classify_sample(samples, column_name="din")
        lic_result = clf.classify_sample(samples, column_name="lic_no")
        assert din_result and din_result.entity_type == "IND_DIN"
        assert lic_result and lic_result.entity_type == "IND_LIC_POLICY"

    def test_lic_via_column_name_fallback(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        assert clf.classify_column_name("lic_policy") == "IND_LIC_POLICY"
        assert clf.classify_column_name("lic_no") == "IND_LIC_POLICY"
        assert clf.classify_column_name("life_insurance") == "IND_LIC_POLICY"


class TestCorporateFilingsEndToEnd:
    """corporate_filings table with CIN + DIN + TAN findings → unencrypted-
    data rule fires automatically (no new rule needed for this batch)."""

    def test_unencrypted_corporate_filings_triggers_high_severity(self):
        from app.compliance.dpdp_rules import DPDPRulesEngine, Severity
        from app.scanners.base import DataStore, DataStoreType, ScanFinding

        store = DataStore(
            store_type=DataStoreType.RDS_TABLE,
            identifier="arn:aws:rds:ap-south-1:111122223333:db:corporate_filings",
            display_name="corporate_filings",
            region="ap-south-1",
            is_encrypted=False,
            is_publicly_accessible=False,
        )
        findings = [
            ScanFinding(
                data_store=store, field_name="cin",
                entity_type="IND_CIN", confidence=1.0, sensitivity="HIGH",
            ),
            ScanFinding(
                data_store=store, field_name="director_din",
                entity_type="IND_DIN", confidence=0.75, sensitivity="HIGH",
            ),
            ScanFinding(
                data_store=store, field_name="tan",
                entity_type="IND_TAN", confidence=1.0, sensitivity="HIGH",
            ),
        ]
        gaps = DPDPRulesEngine().evaluate(findings, [store])
        unenc = [g for g in gaps if g.rule_id == "DPDP-008-4-A"]
        assert len(unenc) == 1
        # HIGH (not CRITICAL) — none of the findings are SENSITIVE_PERSONAL
        assert unenc[0].severity == Severity.HIGH
        # All three stores listed as affected
        assert "corporate_filings" in unenc[0].affected_resources


# ===========================================================================
# Identity gaps batch — ration card, EPF account, ESIC, NREGA job card.
# Plus AU_* recognizer strip verification.
# ===========================================================================

class TestAustralianRecognizerStrip:
    """Confirms the production analyzer drops AU_ACN / AU_TFN / AU_MEDICARE
    (which collide with Indian-shape numerics) but keeps AU_ABN (no real
    collision risk). Uses pii_classifier (production analyzer) — not
    analyzer_engine (which is the unstripped reference)."""

    def test_au_acn_stripped(self, pii_classifier):
        names = [r.name for r in pii_classifier._analyzer.registry.recognizers]
        assert "AuAcnRecognizer" not in names

    def test_au_tfn_stripped(self, pii_classifier):
        names = [r.name for r in pii_classifier._analyzer.registry.recognizers]
        assert "AuTfnRecognizer" not in names

    def test_au_medicare_stripped(self, pii_classifier):
        names = [r.name for r in pii_classifier._analyzer.registry.recognizers]
        assert "AuMedicareRecognizer" not in names

    def test_au_abn_kept(self, pii_classifier):
        """ABN's Mod-89 checksum is tight enough that random 11-digit Indian
        data doesn't collide. Keep."""
        names = [r.name for r in pii_classifier._analyzer.registry.recognizers]
        assert "AuAbnRecognizer" in names


class TestRationCard:
    SAMPLES = ["12345678", "23456789", "34567890", "45678901", "56789012",
               "67890123", "78901234", "89012345", "90123456", "01234567"]

    def test_ration_with_column(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        r = clf.classify_sample(self.SAMPLES, column_name="ration_card")
        assert r is not None
        assert r.entity_type == "IND_RATION_CARD"

    def test_ration_bare_does_not_classify_as_ration(self):
        """Bare 8-digit values without ration context must NOT classify
        as ration card. 0.3 base score is below the 0.5 threshold."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        r = clf.classify_sample(self.SAMPLES, column_name=None)
        if r is not None:
            assert r.entity_type != "IND_RATION_CARD"

    def test_aadhaar_shape_not_misclassified_as_ration(self):
        """A Verhoeff-valid 12-digit Aadhaar must classify as IND_AADHAAR
        (1.0 after checksum), not IND_RATION_CARD (0.3 base)."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        from tests.test_indian_recognizers import AADHAAR_VALID
        r = clf.classify_sample([AADHAAR_VALID] * 5, column_name="ration_card")
        assert r is not None
        # Aadhaar's checksum-clamped 1.0 wins over ration card 0.65 even
        # when the column name says "ration_card" — the safer outcome.
        assert r.entity_type == "IND_AADHAAR"


class TestEPFAccount:
    def test_slash_separated(self, analyzer_engine):
        text = "EPF MH/BAN/0123456/789"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_EPF_ACCOUNT"]
        assert len(results) == 1
        assert results[0].score >= 0.95

    def test_compact_form(self, analyzer_engine):
        text = "epf account MHBAN0123456789"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_EPF_ACCOUNT"]
        assert len(results) >= 1

    def test_uan_shape_does_not_match_epf(self, analyzer_engine):
        """A 12-digit Verhoeff-valid Aadhaar/UAN-shape value must NOT match
        IND_EPF_ACCOUNT (which requires letters at the start)."""
        from tests.test_indian_recognizers import AADHAAR_VALID
        text = f"value {AADHAAR_VALID}"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_EPF_ACCOUNT"]
        assert len(results) == 0

    def test_epf_account_does_not_match_uan(self, analyzer_engine):
        """An EPF account string must NOT trigger IND_UAN — UAN regex is
        pure-digit 12, EPF starts with letters."""
        text = "EPF MH/BAN/0123456/789"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_UAN"]
        assert len(results) == 0


class TestESIC:
    SAMPLES_17 = ["12345678901234567", "23456789012345678", "34567890123456789",
                  "45678901234567890", "56789012345678901", "67890123456789012",
                  "78901234567890123", "89012345678901234", "90123456789012345",
                  "01234567890123456"]
    PHONE_SHAPE = ["9876543210", "8765432109", "7654321098", "6543210987",
                   "9123456789", "8234567890", "7345678901", "6456789012",
                   "9567890123", "8678901234"]

    def test_esic_17digit_with_context(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        r = clf.classify_sample(self.SAMPLES_17, column_name="esic_no")
        assert r is not None
        assert r.entity_type == "IND_ESIC"

    def test_esic_17digit_bare_does_not_fire(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        r = clf.classify_sample(self.SAMPLES_17, column_name=None)
        # 17 digits with no context — 0.4 below threshold; no IND_ESIC
        if r is not None:
            assert r.entity_type != "IND_ESIC"

    def test_phone_column_routes_to_phone(self):
        """Phone-shape value in phone column → IND_PHONE wins (1.0)."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        r = clf.classify_sample(self.PHONE_SHAPE, column_name="phone")
        assert r is not None
        assert r.entity_type == "IND_PHONE"

    def test_esi_no_column_routes_to_esic(self):
        """Same phone-shape value in esi_no column → IND_ESIC wins because
        ESIC's 0.35 base + context boost (~0.7) beats phone's 0.65."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        r = clf.classify_sample(self.PHONE_SHAPE, column_name="esi_no")
        assert r is not None
        assert r.entity_type == "IND_ESIC"


class TestNREGAJobCard:
    HYPHENATED = ["MH-01-001-001-001/123", "KA-05-002-002-002/234",
                  "TN-09-003-003-003/345", "DL-03-004-004-004/456",
                  "UP-83-005-005-005/567"]

    def test_hyphenated_form(self, analyzer_engine):
        text = "Job card MH-01-001-001-001/123 issued"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_NREGA_JOB_CARD"]
        assert len(results) >= 1

    def test_hyphenated_without_context(self, analyzer_engine):
        """The hyphenated pattern at 0.9 should fire even without context —
        the shape is structurally distinctive."""
        text = "MH-01-001-001-001/123"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_NREGA_JOB_CARD"]
        assert len(results) == 1

    def test_compact_form_with_context(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        compact = ["MH12345678901", "KA23456789012", "TN34567890123",
                   "DL45678901234", "UP56789012345"]
        r = clf.classify_sample(compact, column_name="nrega_card")
        assert r is not None
        assert r.entity_type == "IND_NREGA_JOB_CARD"

    def test_nrega_via_column_name_fallback(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        assert clf.classify_column_name("nrega_card") == "IND_NREGA_JOB_CARD"
        assert clf.classify_column_name("job_card") == "IND_NREGA_JOB_CARD"
        assert clf.classify_column_name("mgnrega_id") == "IND_NREGA_JOB_CARD"


# ===========================================================================
# DPDP sensitive — gazetteer batch.
# 3-surface pattern per entity:
#   (a) column-name path: column hint + values → classifies
#   (b) value-scan with context: values + context word in text → classifies
#       (only for caste/religion/sexual_orientation; political/trade_union
#       have no value-scan patterns)
#   (c) negative: values without column or context → does NOT classify
# ===========================================================================

class TestCaste:
    SHORT_CODES = ["SC", "ST", "OBC", "EWS", "GEN", "OBC-A", "MBC", "UR", "SBC", "ST"]
    PHRASES = ["Scheduled Caste", "Scheduled Tribe", "Other Backward Class",
               "Economically Weaker Section", "Forward Caste",
               "Scheduled Caste", "Scheduled Tribe", "Other Backward Classes",
               "Backward Class", "Most Backward Class"]

    def test_classifies_via_caste_column(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        r = clf.classify_sample(self.SHORT_CODES, column_name="caste")
        assert r is not None and r.entity_type == "IND_CASTE"

    def test_classifies_phrases_via_social_category_column(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        r = clf.classify_sample(self.PHRASES, column_name="social_category")
        assert r is not None and r.entity_type == "IND_CASTE"

    def test_classifies_with_surrounding_context_word(self, analyzer_engine):
        """Value-scan path: text containing a CASTE_CONTEXT word should
        boost the pattern's score above the 0.5 detection threshold."""
        text = "the caste category for this user is OBC"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_CASTE"]
        assert len(results) >= 1

    def test_negative_no_column_no_context(self):
        """Bare values without column or context must not classify as CASTE.
        (May classify as something else like LOCATION via spaCy NER on
        US-state-shaped 'SC'/'ST' codes — the assertion is specifically
        that IND_CASTE doesn't fire.)"""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        r = clf.classify_sample(self.SHORT_CODES, column_name="data")
        if r is not None:
            assert r.entity_type != "IND_CASTE"


class TestReligion:
    VALUES = ["Hindu", "Muslim", "Christian", "Sikh", "Buddhist", "Jain",
              "Parsi", "Hindu", "Muslim", "Sikh"]

    def test_classifies_via_religion_column(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        r = clf.classify_sample(self.VALUES, column_name="religion")
        assert r is not None and r.entity_type == "IND_RELIGION"

    def test_christian_in_name_column_does_not_fire_religion(self):
        """'Christian' as a first name in a name column must NOT classify
        as IND_RELIGION — spaCy NER tags as PERSON at higher score."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        names = ["Christian Smith", "Mark Patel", "Christian Bale",
                 "Anna Singh", "Robert Kumar"]
        r = clf.classify_sample(names, column_name="name")
        if r is not None:
            assert r.entity_type != "IND_RELIGION"

    def test_jain_surname_does_not_fire_religion(self):
        """'Jain' as a surname must NOT classify as IND_RELIGION."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        surnames = ["Jain", "Sharma", "Patel", "Verma", "Singh"]
        r = clf.classify_sample(surnames, column_name="surname")
        if r is not None:
            assert r.entity_type != "IND_RELIGION"

    def test_negative_no_column_no_context(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        r = clf.classify_sample(self.VALUES, column_name=None)
        # Either no result or a non-religion classification — but never IND_RELIGION
        if r is not None:
            assert r.entity_type != "IND_RELIGION"


class TestSexualOrientation:
    VALUES = ["Heterosexual", "Homosexual", "Gay", "Lesbian", "Bisexual",
              "Pansexual", "Asexual", "Queer", "LGBT", "LGBTQ"]

    def test_classifies_via_sexual_orientation_column(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        r = clf.classify_sample(self.VALUES, column_name="sexual_orientation")
        assert r is not None and r.entity_type == "IND_SEXUAL_ORIENTATION"

    def test_gay_in_author_column_does_not_fire(self):
        """'Roxane Gay' as an author name must NOT classify as orientation."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        authors = ["Roxane Gay", "James Baldwin", "Audre Lorde",
                   "Octavia Butler", "Salman Rushdie"]
        r = clf.classify_sample(authors, column_name="author")
        if r is not None:
            assert r.entity_type != "IND_SEXUAL_ORIENTATION"

    def test_straight_reaches_via_column_name_only(self):
        """'Straight' is intentionally NOT in the value allowlist (too many
        non-orientation uses). With column 'sexual_orientation', the
        column-name fallback (classify_column_name) still routes it."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        # classify_sample on bare "Straight" values won't fire (not in allowlist)
        r = clf.classify_sample(["Straight"] * 5, column_name="sexual_orientation")
        # Either classify_sample returns None or non-orientation, BUT the
        # name_hint fallback path covers this column:
        assert clf.classify_column_name("sexual_orientation") == "IND_SEXUAL_ORIENTATION"

    def test_negative_no_column_no_context(self):
        """Bare orientation values without column should not classify.

        Carve-out: "LGBT"/"LGBTQ" DO self-classify because the value itself
        matches a context word ("lgbt" / "lgbtq" in the recognizer's context
        list), which triggers the standard context boost. This is intended —
        bare "LGBT" in any text is virtually always orientation-related,
        unlike "Gay" (a name) or "Christian" (a name). This test uses values
        that are NOT in the context list, to verify the score-floor gating."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        # Drop LGBT/LGBTQ — they're in SEXUAL_ORIENTATION_CONTEXT and self-boost.
        non_self_boosting = [
            "Heterosexual", "Homosexual", "Bisexual", "Pansexual",
            "Asexual", "Queer",
        ]
        r = clf.classify_sample(non_self_boosting, column_name=None)
        if r is not None:
            assert r.entity_type != "IND_SEXUAL_ORIENTATION"


class TestPoliticalAffiliation:
    """Column-name only — no value-scan pattern. classify_sample never
    returns IND_POLITICAL_AFFILIATION; classify_column_name does."""

    def test_classifies_via_party_column_name_hint(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        assert clf.classify_column_name("political_party") == "IND_POLITICAL_AFFILIATION"
        assert clf.classify_column_name("political_affiliation") == "IND_POLITICAL_AFFILIATION"
        assert clf.classify_column_name("party_id") == "IND_POLITICAL_AFFILIATION"
        assert clf.classify_column_name("voted_for") == "IND_POLITICAL_AFFILIATION"

    def test_news_text_negative_no_value_scan(self, analyzer_engine):
        """'BJP won the election in Maharashtra' — political content but
        no relevant column. No value-scan pattern means no IND_POLITICAL_
        AFFILIATION match."""
        text = "BJP won the election in Maharashtra"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_POLITICAL_AFFILIATION"]
        assert len(results) == 0


class TestTradeUnion:
    """Column-name only. Same model as political affiliation."""

    def test_classifies_via_union_column_name_hint(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        assert clf.classify_column_name("trade_union") == "IND_TRADE_UNION"
        assert clf.classify_column_name("union_membership") == "IND_TRADE_UNION"
        assert clf.classify_column_name("union_member") == "IND_TRADE_UNION"
        assert clf.classify_column_name("labour_union") == "IND_TRADE_UNION"

    def test_news_text_negative_no_value_scan(self, analyzer_engine):
        """Union-mentioning text without a relevant column → no fire."""
        text = "AITUC organised a strike in protest of new labour laws"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_TRADE_UNION"]
        assert len(results) == 0


class TestProtectedCharacteristicEndToEnd:
    """hr_records table with religion + caste + sexual_orientation findings
    triggers DPDP-PROTECTED-CHAR-01 at HIGH; unencrypted bumps to CRITICAL
    via the SENSITIVE_PERSONAL tier."""

    def test_protected_characteristic_rule_fires(self):
        from app.compliance.dpdp_rules import DPDPRulesEngine, Severity
        from app.scanners.base import DataStore, DataStoreType, ScanFinding

        store = DataStore(
            store_type=DataStoreType.RDS_TABLE,
            identifier="arn:aws:rds:ap-south-1:111122223333:db:hr_records",
            display_name="hr_records",
            region="ap-south-1",
            is_encrypted=True,
            is_publicly_accessible=False,
        )
        findings = [
            ScanFinding(
                data_store=store, field_name="religion",
                entity_type="IND_RELIGION", confidence=0.65,
                sensitivity="SENSITIVE_PERSONAL",
            ),
            ScanFinding(
                data_store=store, field_name="caste",
                entity_type="IND_CASTE", confidence=0.6,
                sensitivity="SENSITIVE_PERSONAL",
            ),
            ScanFinding(
                data_store=store, field_name="sexual_orientation",
                entity_type="IND_SEXUAL_ORIENTATION", confidence=0.6,
                sensitivity="SENSITIVE_PERSONAL",
            ),
        ]
        gaps = DPDPRulesEngine().evaluate(findings, [store])
        protected = [g for g in gaps if g.rule_id == "DPDP-PROTECTED-CHAR-01"]
        assert len(protected) == 1
        gap = protected[0]
        assert gap.severity == Severity.HIGH
        # Citation must reference DPDP S.4, S.8, Rule 6, Article 15
        assert "DPDP Act 2023" in gap.dpdp_citation
        assert "Section 4" in gap.dpdp_citation
        assert "Section 8" in gap.dpdp_citation
        assert "Article 15" in gap.dpdp_citation
        assert "Transgender Persons" in gap.dpdp_citation
        # Evidence lists every distinct entity type
        assert set(gap.evidence["entity_types"]) == {
            "IND_CASTE", "IND_RELIGION", "IND_SEXUAL_ORIENTATION",
        }

    def test_unencrypted_protected_data_bumps_to_critical(self):
        """The unencrypted-data rule should bump from HIGH to CRITICAL when
        a SENSITIVE_PERSONAL finding (any of the gazetteer entities) is in
        an unencrypted store."""
        from app.compliance.dpdp_rules import DPDPRulesEngine, Severity
        from app.scanners.base import DataStore, DataStoreType, ScanFinding

        store = DataStore(
            store_type=DataStoreType.S3_BUCKET,
            identifier="arn:aws:s3:::leaky-hr-bucket",
            display_name="leaky-hr-bucket",
            region="ap-south-1",
            is_encrypted=False,
            is_publicly_accessible=False,
        )
        findings = [
            ScanFinding(
                data_store=store, field_name="caste",
                entity_type="IND_CASTE", confidence=0.6,
                sensitivity="SENSITIVE_PERSONAL",
            ),
        ]
        gaps = DPDPRulesEngine().evaluate(findings, [store])
        unenc = [g for g in gaps if g.rule_id == "DPDP-008-4-A"]
        assert len(unenc) == 1
        assert unenc[0].severity == Severity.CRITICAL
        # And the protected-characteristic rule still fires
        assert any(g.rule_id == "DPDP-PROTECTED-CHAR-01" for g in gaps)


# ===========================================================================
# DPDP sensitive — context-required batch.
# Biometric (column-name only), genetic (column + DNA), DOB (column +
# value), children's data (column + age-validated DOB).
# ===========================================================================

# Pin the reference date for deterministic age computations across years.
import pytest as _pytest
from datetime import date as _date


@_pytest.fixture(autouse=False)
def reference_date_2026():
    """Pin CHILDRENS_DATA_REFERENCE_DATE to 2026-05-04 for deterministic
    age-computation tests. Auto-restores afterward."""
    from app.classifiers import indian_recognizers as ir
    saved = ir.CHILDRENS_DATA_REFERENCE_DATE
    ir.CHILDRENS_DATA_REFERENCE_DATE = _date(2026, 5, 4)
    yield
    ir.CHILDRENS_DATA_REFERENCE_DATE = saved


class TestBiometric:
    """Column-name only — no value-scan pattern."""

    def test_biometric_template_column(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        assert clf.classify_column_name("biometric_template") == "IND_BIOMETRIC"
        assert clf.classify_column_name("biometric_hash") == "IND_BIOMETRIC"

    def test_fingerprint_columns(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        assert clf.classify_column_name("fingerprint_template") == "IND_BIOMETRIC"
        assert clf.classify_column_name("fingerprint_hash") == "IND_BIOMETRIC"

    def test_browser_fingerprint_routes_to_biometric(self):
        """Documented decision: browser/device fingerprints are treated as
        biometric for DPDP purposes (identifying signals derived from a
        person's device)."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        assert clf.classify_column_name("browser_fingerprint") == "IND_BIOMETRIC"
        assert clf.classify_column_name("device_fingerprint") == "IND_BIOMETRIC"

    def test_iris_and_voice(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        assert clf.classify_column_name("iris_scan") == "IND_BIOMETRIC"
        assert clf.classify_column_name("voiceprint") == "IND_BIOMETRIC"

    def test_unrelated_column_does_not_route(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        assert clf.classify_column_name("data") is None
        assert clf.classify_column_name("hash") is None


class TestGenetic:
    DNA_VALUES = [
        "ACGTACGTACGTACGTACGT", "GGCCAATTGGCCAATTGGCC",
        "TTGGAACCTTGGAACCTTGG", "CCAATTGGCCAATTGGCCAA",
        "AAGGCCTTAAGGCCTTAAGG",
    ]

    def test_dna_with_genetic_column(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        r = clf.classify_sample(self.DNA_VALUES, column_name="dna_sequence")
        assert r is not None and r.entity_type == "IND_GENETIC"

    def test_dna_without_context_does_not_fire(self):
        """DNA pattern at 0.4 must stay below 0.5 threshold without
        context. 'shipping_code' column with ACGT-lookalike values must
        not classify as genetic."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        r = clf.classify_sample(self.DNA_VALUES, column_name="shipping_code")
        if r is not None:
            assert r.entity_type != "IND_GENETIC"

    def test_snp_id_fires_without_context(self, analyzer_engine):
        """rs-prefixed SNP IDs at 0.85 are structurally diagnostic — fire
        without column context."""
        text = "the rs1234567 SNP is associated with type 2 diabetes"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_GENETIC"]
        assert len(results) >= 1

    def test_chromosome_position_fires(self, analyzer_engine):
        text = "variant at chr1:12345-67890 causes phenotype X"
        results = [r for r in analyzer_engine.analyze(text=text, language="en") if r.entity_type == "IND_GENETIC"]
        assert len(results) >= 1

    def test_genome_assembly_column_routes(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        # "genome" hint matches column "genome_assembly" via classify_column_name
        assert clf.classify_column_name("genome_assembly") == "IND_GENETIC"


class TestDOB:
    ADULT_DOBS = ["1985-03-15", "1972-08-20", "1990-11-30",
                  "1978-04-22", "1982-09-14"]

    def test_adult_dob_column_routes_to_dob(self, reference_date_2026):
        """Column 'dob' with all-adult values: IND_CHILDRENS_DATA's
        validate_result returns False for every value → drops → IND_DOB
        wins via base score + column boost."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        r = clf.classify_sample(self.ADULT_DOBS, column_name="dob")
        assert r is not None and r.entity_type == "IND_DOB"

    def test_dob_without_column_or_context_does_not_fire(self):
        """Bare DOB value at 0.4 below threshold without column boost."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        r = clf.classify_sample(self.ADULT_DOBS, column_name="data")
        if r is not None:
            assert r.entity_type != "IND_DOB"

    def test_dob_via_column_name_fallback(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        assert clf.classify_column_name("dob") == "IND_DOB"
        assert clf.classify_column_name("date_of_birth") == "IND_DOB"
        assert clf.classify_column_name("birth_date") == "IND_DOB"


class TestChildrensData:
    # Synthetic minor DOBs valid as long as the year is within a few of 2026.
    MINOR_DOBS = ["2012-03-15", "2015-08-20", "2018-11-30",
                  "2014-04-22", "2016-09-14"]
    ADULT_DOBS = ["1985-03-15", "1972-08-20", "1990-11-30",
                  "1978-04-22", "1982-09-14"]

    def test_tier_1_hint_routes_to_childrens_data(self):
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        assert clf.classify_column_name("guardian") == "IND_CHILDRENS_DATA"
        assert clf.classify_column_name("school_id") == "IND_CHILDRENS_DATA"
        assert clf.classify_column_name("parental_consent") == "IND_CHILDRENS_DATA"
        assert clf.classify_column_name("is_minor") == "IND_CHILDRENS_DATA"

    def test_minor_dob_column_routes_to_childrens_data(self, reference_date_2026):
        """All-minor DOBs in 'dob' column: IND_CHILDRENS_DATA's validate_
        result returns True for every value → clamps to 1.0 → wins over
        IND_DOB's 0.75."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        r = clf.classify_sample(self.MINOR_DOBS, column_name="dob")
        assert r is not None and r.entity_type == "IND_CHILDRENS_DATA"

    def test_adult_dob_column_routes_to_dob_not_childrens(self, reference_date_2026):
        """Mirror of above: adult DOBs → IND_DOB, NOT IND_CHILDRENS_DATA."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        r = clf.classify_sample(self.ADULT_DOBS, column_name="dob")
        assert r is not None and r.entity_type == "IND_DOB"

    def test_mixed_dob_majority_minors_routes_to_childrens(self, reference_date_2026):
        """3/5 minor + 2/5 adult: IND_CHILDRENS_DATA wins by majority vote."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        mixed = self.MINOR_DOBS[:3] + self.ADULT_DOBS[:2]
        r = clf.classify_sample(mixed, column_name="dob")
        assert r is not None and r.entity_type == "IND_CHILDRENS_DATA"

    def test_mixed_dob_majority_adults_routes_to_dob(self, reference_date_2026):
        """1/5 minor + 4/5 adult: IND_DOB wins (one minor vote vs four DOB)."""
        from app.classifiers.classifier import PIIClassifier
        clf = PIIClassifier(confidence_threshold=0.5)
        mixed = self.MINOR_DOBS[:1] + self.ADULT_DOBS[:4]
        r = clf.classify_sample(mixed, column_name="dob")
        assert r is not None and r.entity_type == "IND_DOB"

    def test_age_18_boundary_is_adult(self, reference_date_2026):
        """A DOB of 2008-05-04 with reference 2026-05-04 → exactly 18 →
        ADULT (age >= AGE_OF_MAJORITY)."""
        from app.classifiers.indian_recognizers import _is_minor_dob
        assert _is_minor_dob("2008-05-04") is False  # exactly 18
        assert _is_minor_dob("2008-05-05") is True   # one day shy of 18

    def test_invalid_dob_string_returns_false(self):
        """Strings that don't parse as any supported DOB format never
        trigger validate_result True — they're invalidated cleanly."""
        from app.classifiers.indian_recognizers import _is_minor_dob
        assert _is_minor_dob("not a date") is False
        assert _is_minor_dob("32/13/2010") is False
        assert _is_minor_dob("") is False


class TestSchoolRecordsEndToEnd:
    """school_records table with guardian + dob (mixed ages) + parental_consent
    columns triggers DPDP-CHILDREN-01 at HIGH; unencrypted bumps to CRITICAL
    via the SENSITIVE_PERSONAL tier."""

    def test_childrens_data_rule_fires(self):
        from app.compliance.dpdp_rules import DPDPRulesEngine, Severity
        from app.scanners.base import DataStore, DataStoreType, ScanFinding

        store = DataStore(
            store_type=DataStoreType.RDS_TABLE,
            identifier="arn:aws:rds:ap-south-1:111122223333:db:school_records",
            display_name="school_records",
            region="ap-south-1",
            is_encrypted=True,
            is_publicly_accessible=False,
        )
        findings = [
            ScanFinding(
                data_store=store, field_name="dob",
                entity_type="IND_CHILDRENS_DATA", confidence=1.0,
                sensitivity="SENSITIVE_PERSONAL",
            ),
            ScanFinding(
                data_store=store, field_name="guardian",
                entity_type="IND_CHILDRENS_DATA", confidence=0.5,
                sensitivity="SENSITIVE_PERSONAL",
            ),
        ]
        gaps = DPDPRulesEngine().evaluate(findings, [store])
        kids = [g for g in gaps if g.rule_id == "DPDP-CHILDREN-01"]
        assert len(kids) == 1
        gap = kids[0]
        assert gap.severity == Severity.HIGH
        assert "Section 9" in gap.dpdp_citation
        assert "verifiable" in gap.description.lower() or "verifiable" in gap.dpdp_citation.lower()
        assert "school_records" in gap.affected_resources

    def test_unencrypted_school_records_bumps_to_critical(self):
        from app.compliance.dpdp_rules import DPDPRulesEngine, Severity
        from app.scanners.base import DataStore, DataStoreType, ScanFinding

        store = DataStore(
            store_type=DataStoreType.S3_BUCKET,
            identifier="arn:aws:s3:::leaky-school-bucket",
            display_name="leaky-school-bucket",
            region="ap-south-1",
            is_encrypted=False,
            is_publicly_accessible=False,
        )
        findings = [
            ScanFinding(
                data_store=store, field_name="dob",
                entity_type="IND_CHILDRENS_DATA", confidence=1.0,
                sensitivity="SENSITIVE_PERSONAL",
            ),
        ]
        gaps = DPDPRulesEngine().evaluate(findings, [store])
        unenc = [g for g in gaps if g.rule_id == "DPDP-008-4-A"]
        assert len(unenc) == 1
        assert unenc[0].severity == Severity.CRITICAL
        assert any(g.rule_id == "DPDP-CHILDREN-01" for g in gaps)


class TestBeneficiaryRecordsEndToEnd:
    """beneficiary_records table with ration card + NREGA + EPF findings
    triggers the unencrypted-data rule at HIGH (these are HIGH-tier, not
    SENSITIVE_PERSONAL, so no CRITICAL bump)."""

    def test_unencrypted_beneficiary_records(self):
        from app.compliance.dpdp_rules import DPDPRulesEngine, Severity
        from app.scanners.base import DataStore, DataStoreType, ScanFinding

        store = DataStore(
            store_type=DataStoreType.S3_BUCKET,
            identifier="arn:aws:s3:::beneficiary-records-leaky",
            display_name="beneficiary-records-leaky",
            region="ap-south-1",
            is_encrypted=False,
            is_publicly_accessible=False,
        )
        findings = [
            ScanFinding(
                data_store=store, field_name="ration_card",
                entity_type="IND_RATION_CARD", confidence=0.65,
                sensitivity="HIGH",
            ),
            ScanFinding(
                data_store=store, field_name="job_card",
                entity_type="IND_NREGA_JOB_CARD", confidence=1.0,
                sensitivity="HIGH",
            ),
            ScanFinding(
                data_store=store, field_name="epf_account",
                entity_type="IND_EPF_ACCOUNT", confidence=0.95,
                sensitivity="HIGH",
            ),
        ]
        gaps = DPDPRulesEngine().evaluate(findings, [store])
        unenc = [g for g in gaps if g.rule_id == "DPDP-008-4-A"]
        assert len(unenc) == 1
        # HIGH (not CRITICAL) — none of these are SENSITIVE_PERSONAL
        assert unenc[0].severity == Severity.HIGH
        assert "beneficiary-records-leaky" in unenc[0].affected_resources
