"""
PII Classification Engine.

Wraps Microsoft Presidio with Indian recognizers to classify
text samples from databases and files. Designed to run on small
samples (e.g., 100 rows from a table) rather than full datasets.
"""
from dataclasses import dataclass
from typing import List, Optional
from collections import Counter

from presidio_analyzer import AnalyzerEngine, RecognizerRegistry
from presidio_analyzer.nlp_engine import NlpEngineProvider

from app.classifiers.indian_recognizers import (
    get_indian_recognizers,
    DPDP_ENTITY_SENSITIVITY,
)


@dataclass
class ClassificationResult:
    """Result of scanning a single field or column sample."""
    entity_type: str
    confidence: float
    sensitivity: str  # HIGH / MEDIUM / LOW
    sample_matches: int
    sample_size: int

    @property
    def match_rate(self) -> float:
        # sample_matches counts distinct values that triggered this entity (never > sample_size)
        return self.sample_matches / self.sample_size if self.sample_size else 0.0

    @property
    def is_likely_pii(self) -> bool:
        """Match rate threshold for labeling a column as PII."""
        return self.match_rate >= 0.3 and self.confidence >= 0.5


class PIIClassifier:
    """
    Classifies column samples into PII entity types.
    
    Strategy: run every sample through Presidio, aggregate entity frequencies,
    pick the dominant entity type as the column's classification.
    """

    def __init__(self, confidence_threshold: float = 0.5):
        self.confidence_threshold = confidence_threshold
        self._analyzer = self._build_analyzer()

    def _build_analyzer(self) -> AnalyzerEngine:
        # Use the small spaCy model for speed on structured data.
        # For production, upgrade to en_core_web_lg for better NER accuracy.
        config = {
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}],
        }
        nlp_engine = NlpEngineProvider(nlp_configuration=config).create_engine()

        registry = RecognizerRegistry()
        registry.load_predefined_recognizers(nlp_engine=nlp_engine)

        # Add Indian recognizers on top of defaults
        for recognizer in get_indian_recognizers():
            registry.add_recognizer(recognizer)

        return AnalyzerEngine(registry=registry, nlp_engine=nlp_engine)

    def classify_sample(
        self,
        samples: List[str],
        column_name: Optional[str] = None,
    ) -> Optional[ClassificationResult]:
        """
        Classify a sample of values (e.g., 100 rows from a column).
        
        Returns the dominant PII entity if found, else None.
        
        Args:
            samples: list of string values from the column
            column_name: name of the column (used as context hint)
        """
        if not samples:
            return None

        # Track which sample indices matched each entity type.
        # Using sets ensures one value can only increment the count once per entity,
        # so sample_matches <= sample_size and match_rate stays in [0, 1].
        entity_matched: dict[str, set] = {}
        entity_confidences: dict[str, float] = {}

        valid_samples = [s for s in samples if s and isinstance(s, str)]

        for idx, value in enumerate(valid_samples):
            # Inject column name as context — massively improves accuracy.
            # e.g., values "1234-5678-9123" in column "aadhaar_num" are more
            # confidently Aadhaar than the same values in column "random_id".
            text_to_analyze = f"{column_name}: {value}" if column_name else value

            results = self._analyzer.analyze(
                text=text_to_analyze,
                language="en",
                score_threshold=self.confidence_threshold,
            )

            for r in results:
                entity_matched.setdefault(r.entity_type, set()).add(idx)
                entity_confidences[r.entity_type] = max(
                    entity_confidences.get(r.entity_type, 0.0),
                    r.score,
                )

        if not entity_matched:
            return None

        entity_counts = Counter({k: len(v) for k, v in entity_matched.items()})

        # Dominant entity = most values in the sample that triggered it
        dominant_entity, matches = entity_counts.most_common(1)[0]

        return ClassificationResult(
            entity_type=dominant_entity,
            confidence=entity_confidences[dominant_entity],
            sensitivity=DPDP_ENTITY_SENSITIVITY.get(dominant_entity, "LOW"),
            sample_matches=matches,
            sample_size=len(valid_samples),
        )

    def classify_column_name(self, column_name: str) -> Optional[str]:
        """
        Heuristic: classify based on column name alone, when no sample
        is available. Useful for schema-only scans.
        
        Returns the likely entity type or None.
        """
        name = column_name.lower().replace("_", "").replace("-", "")
        
        name_hints = {
            "IND_AADHAAR": ["aadhaar", "aadhar", "uid"],
            "IND_PAN": ["pan", "pancard", "panno"],
            "IND_PHONE": ["mobile", "phone", "contact", "whatsapp"],
            "EMAIL_ADDRESS": ["email", "mail"],
            "PERSON": ["name", "fullname", "firstname", "lastname"],
            "IND_BANK_ACCOUNT": ["account", "acctno", "accountnumber"],
            "IND_IFSC": ["ifsc"],
            "IND_GSTIN": ["gst", "gstin"],
            "IND_DRIVING_LICENSE": ["drivinglicense", "dlno", "drivingnumber"],
            "IND_VOTER_ID": ["voter", "epic"],
            "IND_PASSPORT": ["passport"],
            "LOCATION": ["address", "city", "state", "pincode", "zipcode"],
            "DATE_TIME": ["dob", "dateofbirth", "birthdate"],
            "CREDIT_CARD": ["card", "cardnumber", "ccnum"],
        }

        for entity, hints in name_hints.items():
            for hint in hints:
                if hint in name:
                    return entity
        return None
