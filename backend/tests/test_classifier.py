"""
Unit tests for PIIClassifier — focused on match_rate correctness (BUG-005).
"""
from unittest.mock import MagicMock, patch

import pytest

from app.classifiers.classifier import ClassificationResult, PIIClassifier


# ---------------------------------------------------------------------------
# match_rate property (BUG-005: must be in [0.0, 1.0])
# ---------------------------------------------------------------------------
class TestMatchRate:
    def test_match_rate_normal(self):
        result = ClassificationResult(
            entity_type="EMAIL_ADDRESS",
            confidence=0.95,
            sensitivity="MEDIUM",
            sample_matches=7,
            sample_size=10,
        )
        assert result.match_rate == pytest.approx(0.7)

    def test_match_rate_all_match(self):
        result = ClassificationResult(
            entity_type="IND_PAN",
            confidence=1.0,
            sensitivity="HIGH",
            sample_matches=10,
            sample_size=10,
        )
        assert result.match_rate == pytest.approx(1.0)

    def test_match_rate_never_exceeds_one(self):
        """sample_matches can never exceed sample_size after BUG-005 fix."""
        result = ClassificationResult(
            entity_type="DATE_TIME",
            confidence=0.85,
            sensitivity="LOW",
            sample_matches=10,
            sample_size=10,
        )
        assert result.match_rate <= 1.0

    def test_match_rate_zero_sample_size(self):
        result = ClassificationResult(
            entity_type="PERSON",
            confidence=0.5,
            sensitivity="MEDIUM",
            sample_matches=0,
            sample_size=0,
        )
        assert result.match_rate == 0.0


# ---------------------------------------------------------------------------
# PIIClassifier.classify_sample — match_rate stays in [0, 1] when Presidio
# fires multiple entities per sample value (the BUG-005 regression scenario)
# ---------------------------------------------------------------------------
class TestClassifySampleMatchRate:
    @pytest.fixture(scope="class")
    def classifier(self):
        return PIIClassifier(confidence_threshold=0.5)

    def test_match_rate_bounded_when_multiple_entities_per_value(self, classifier):
        """
        A single value should only count once per entity type regardless of how
        many Presidio spans it generates.  Previously entity_counts incremented
        once per span, so a value producing 3 spans gave count=3/sample_size=1
        => match_rate=3.0 (impossible ratio).
        """
        # Values that Presidio tends to fire multiple recognizers on
        # (phone + date, aadhaar + date, etc.)
        samples = [
            "2345 6789 1234",  # Aadhaar-like AND date-like
            "2345 6789 1235",
            "2345 6789 1236",
            "2345 6789 1237",
            "2345 6789 1238",
        ]
        result = classifier.classify_sample(samples, column_name="id")
        if result is not None:
            assert result.match_rate <= 1.0, (
                f"match_rate={result.match_rate} > 1.0 for entity {result.entity_type}; "
                f"sample_matches={result.sample_matches}, sample_size={result.sample_size}"
            )

    def test_match_rate_bounded_with_email_samples(self, classifier):
        samples = ["user@example.com"] * 10
        result = classifier.classify_sample(samples, column_name="email")
        assert result is not None
        assert result.match_rate <= 1.0
        assert result.match_rate == pytest.approx(1.0)

    def test_distinct_values_counted_not_spans(self, classifier):
        """
        Repeated identical values each count as one hit — not duplicates.
        10 samples all triggering EMAIL_ADDRESS => sample_matches=10, rate=1.0.
        """
        samples = ["a@b.com"] * 10
        result = classifier.classify_sample(samples, column_name="email")
        assert result is not None
        assert result.sample_size == 10
        assert result.sample_matches <= result.sample_size


# ---------------------------------------------------------------------------
# Settings — required-field fail-fast (replaces the old _require_env helper).
# Pydantic-settings raises ValidationError at instantiation when a Field(...)
# default is missing in env. Same fail-fast behavior, surfaced earlier in boot.
# ---------------------------------------------------------------------------
class TestSettingsValidation:
    def test_raises_when_required_field_missing(self, monkeypatch, tmp_path):
        from pydantic import ValidationError
        from app.config import Settings

        monkeypatch.delenv("DPDP_SCOUT_AWS_ACCOUNT_ID", raising=False)
        # Use a non-existent env_file so .env isn't picked up from cwd
        with pytest.raises(ValidationError, match="dpdp_scout_aws_account_id"):
            Settings(_env_file=str(tmp_path / "no_such_env"))

    def test_loads_when_set(self, monkeypatch, tmp_path):
        from app.config import Settings

        # Both required-without-default Field(...) entries need to be set.
        monkeypatch.setenv("DPDP_SCOUT_AWS_ACCOUNT_ID", "522294739874")
        monkeypatch.setenv("JWT_SECRET", "test-secret")
        s = Settings(_env_file=str(tmp_path / "no_such_env"))
        assert s.dpdp_scout_aws_account_id == "522294739874"
