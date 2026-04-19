"""
Tests for Indian PII recognizers.

These demonstrate that the core engine catches Indian PII patterns
that generic Presidio (out of the box) misses. Run with:
    pytest backend/tests/ -v
"""
import pytest
from presidio_analyzer import AnalyzerEngine, RecognizerRegistry
from presidio_analyzer.nlp_engine import NlpEngineProvider

from app.classifiers.indian_recognizers import get_indian_recognizers


@pytest.fixture(scope="module")
def analyzer() -> AnalyzerEngine:
    config = {
        "nlp_engine_name": "spacy",
        "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}],
    }
    nlp_engine = NlpEngineProvider(nlp_configuration=config).create_engine()
    registry = RecognizerRegistry()
    registry.load_predefined_recognizers(nlp_engine=nlp_engine)
    for r in get_indian_recognizers():
        registry.add_recognizer(r)
    return AnalyzerEngine(registry=registry, nlp_engine=nlp_engine)


class TestAadhaar:
    def test_formatted_aadhaar(self, analyzer):
        text = "My Aadhaar number is 2345 6789 1234"
        results = analyzer.analyze(text=text, language="en")
        aadhaar = [r for r in results if r.entity_type == "IND_AADHAAR"]
        assert len(aadhaar) == 1
        assert aadhaar[0].score >= 0.85

    def test_hyphenated_aadhaar(self, analyzer):
        text = "Aadhaar: 2345-6789-1234"
        results = analyzer.analyze(text=text, language="en")
        aadhaar = [r for r in results if r.entity_type == "IND_AADHAAR"]
        assert len(aadhaar) == 1

    def test_invalid_first_digit_rejected(self, analyzer):
        # Aadhaar never starts with 0 or 1
        text = "1234 5678 9012"
        results = analyzer.analyze(text=text, language="en")
        aadhaar = [r for r in results if r.entity_type == "IND_AADHAAR"]
        assert len(aadhaar) == 0


class TestPAN:
    def test_valid_pan(self, analyzer):
        text = "PAN: ABCPE1234F"
        results = analyzer.analyze(text=text, language="en")
        pan = [r for r in results if r.entity_type == "IND_PAN"]
        assert len(pan) == 1
        assert pan[0].score >= 0.75


class TestGSTIN:
    def test_valid_gstin(self, analyzer):
        text = "Our GSTIN is 27ABCPE1234F1Z5"
        results = analyzer.analyze(text=text, language="en")
        gstin = [r for r in results if r.entity_type == "IND_GSTIN"]
        assert len(gstin) == 1


class TestIndianPhone:
    def test_mobile_with_country_code(self, analyzer):
        text = "Call me at +91 9876543210"
        results = analyzer.analyze(text=text, language="en")
        phone = [r for r in results if r.entity_type == "IND_PHONE"]
        assert len(phone) >= 1

    def test_mobile_without_country_code(self, analyzer):
        text = "mobile: 9876543210"
        results = analyzer.analyze(text=text, language="en")
        phone = [r for r in results if r.entity_type == "IND_PHONE"]
        assert len(phone) >= 1


class TestIFSC:
    def test_valid_ifsc(self, analyzer):
        text = "IFSC: HDFC0001234"
        results = analyzer.analyze(text=text, language="en")
        ifsc = [r for r in results if r.entity_type == "IND_IFSC"]
        assert len(ifsc) == 1


class TestComplianceScenario:
    """End-to-end scenario that mimics a real customer support log."""

    def test_support_ticket_exposes_multiple_pii(self, analyzer):
        text = (
            "Customer ticket #1234: User Rahul Sharma called from +91 9876543210 "
            "asking about refund. His PAN is ABCPE1234F and Aadhaar 2345 6789 1234. "
            "Bank transfer to HDFC0001234."
        )
        results = analyzer.analyze(text=text, language="en")
        entity_types = {r.entity_type for r in results}
        assert "IND_AADHAAR" in entity_types
        assert "IND_PAN" in entity_types
        assert "IND_PHONE" in entity_types
        assert "IND_IFSC" in entity_types
        # This is gold for a DPDP violation demo: 4 types of PII in one log line
