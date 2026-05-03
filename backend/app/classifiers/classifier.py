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

    @staticmethod
    def _strip_date_time_from_spacy_recognizer(registry: RecognizerRegistry) -> None:
        """Replace SpacyRecognizer with one that doesn't report DATE_TIME."""
        from presidio_analyzer.predefined_recognizers import SpacyRecognizer
        for rec in list(registry.recognizers):
            if isinstance(rec, SpacyRecognizer):
                registry.recognizers.remove(rec)
                safe_entities = [e for e in rec.supported_entities if e != "DATE_TIME"]
                registry.add_recognizer(SpacyRecognizer(supported_entities=safe_entities))
                break

    # Presidio ships its own Indian recognizers (InAadhaarRecognizer ->
    # IN_AADHAAR, InPanRecognizer -> IN_PAN, etc.) that COLLIDE on entity
    # name with ours (IND_AADHAAR, IND_PAN, ...). Both recognizers fire on
    # the same input and the per-value voter sees two competing entity types
    # for the same column. InAadhaarRecognizer also does Verhoeff and bumps
    # to score 1.0, tying with ours non-deterministically.
    #
    # Resolution: ours wins. Our recognizers have checksums (for the entities
    # that have them), broader patterns, and richer context lists — they are
    # strictly better than the Presidio defaults for the Indian market.
    _PRESIDIO_INDIAN_RECOGNIZERS_TO_REMOVE = (
        "InAadhaarRecognizer",
        "InPanRecognizer",
        "InPassportRecognizer",
        "InVoterRecognizer",
    )

    @classmethod
    def _strip_presidio_indian_recognizers(cls, registry: RecognizerRegistry) -> None:
        for rec in list(registry.recognizers):
            if rec.name in cls._PRESIDIO_INDIAN_RECOGNIZERS_TO_REMOVE:
                registry.recognizers.remove(rec)

    def _build_analyzer(self) -> AnalyzerEngine:
        # Use the small spaCy model for speed on structured data.
        # For production, upgrade to en_core_web_lg for better NER accuracy.
        #
        config = {
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}],
        }
        nlp_engine = NlpEngineProvider(nlp_configuration=config).create_engine()

        registry = RecognizerRegistry()
        registry.load_predefined_recognizers(nlp_engine=nlp_engine)

        # Remove DATE_TIME from every source that could report it:
        #
        # 1. DateRecognizer (regex-based) — directly removed.
        # 2. SpacyRecognizer — rebuilt without DATE_TIME in supported_entities.
        #
        # Rationale: DATE_TIME is not a DPDP-relevant PII category. Indian DL
        # numbers ("MH 01 2019 1234567"), Aadhaar ("2345 6789 1234"), and phone
        # numbers ("+91 9876 543210") all trigger spaCy's date NER. DOB fields
        # are handled by classify_column_name() heuristics, not sample analysis.
        registry.remove_recognizer("DateRecognizer")
        self._strip_date_time_from_spacy_recognizer(registry)
        self._strip_presidio_indian_recognizers(registry)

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

        # Winner-per-value counting: each sample casts exactly one vote for
        # whichever entity scored highest on that value.  This eliminates ties
        # and makes results deterministic regardless of recognizer registration order.
        vote_counts: Counter = Counter()
        entity_confidences: dict[str, float] = {}
        voted_indices: dict[str, set] = {}  # entity -> set of sample indices that voted for it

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

            if not results:
                continue

            # Pick the single highest-scoring entity for this value
            best = max(results, key=lambda r: r.score)
            vote_counts[best.entity_type] += 1
            voted_indices.setdefault(best.entity_type, set()).add(idx)
            entity_confidences[best.entity_type] = max(
                entity_confidences.get(best.entity_type, 0.0),
                best.score,
            )

        if not vote_counts:
            return None

        # Dominant entity = most votes across the sample
        dominant_entity, matches = vote_counts.most_common(1)[0]

        return ClassificationResult(
            entity_type=dominant_entity,
            confidence=entity_confidences[dominant_entity],
            sensitivity=DPDP_ENTITY_SENSITIVITY.get(dominant_entity, "LOW"),
            sample_matches=matches,       # number of values that voted for dominant_entity
            sample_size=len(valid_samples),
        )

    def classify_column_name(self, column_name: str) -> Optional[str]:
        """
        Heuristic: classify based on column name alone, when no sample
        is available. Useful for schema-only scans.
        
        Returns the likely entity type or None.
        """
        name = column_name.lower().replace("_", "").replace("-", "")
        
        # Note on collisions: column-name hints are matched substring-wise on
        # a normalised (lowercased, separator-stripped) name. First match wins
        # — order matters when prefixes overlap. ABHA number hints come before
        # generic "id" hints; UHID's "patient_id" is intentionally narrow so
        # it doesn't swallow generic "patientid"-style fields that aren't
        # specifically health.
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
            # Avoid bare "card" — collides with "card_verification" (CVV),
            # "loyalty_card", etc. Use the specific card-number variants.
            "CREDIT_CARD": ["cardno", "cardnumber", "ccnum", "creditcard"],
            # Health batch — declared after identity entries above so that the
            # generic IND_AADHAAR "uid" hint fires for "uid_number" before
            # ABHA's "healthid" hint can swallow anything ending in "id".
            "IND_ABHA_NUMBER": ["abhanumber", "abhano", "abdmid", "healthid"],
            "IND_ABHA_ADDRESS": ["abhaaddress", "phraddress", "phrid"],
            "IND_UHID": ["uhid", "mrn", "patientid", "patientno", "medicalrecord", "medrecno", "hospitalid"],
            "IND_HFR_ID": ["hfrid", "facilityid", "hfr"],
            "IND_HPR_ID": ["hprid", "doctorid", "practitionerid", "hpr"],
            "IND_ICD10": ["icd", "icd10", "diagnosis", "diagnosiscode", "dxcode"],
            "IND_PRESCRIPTION_RX": ["rxno", "rxnumber", "prescriptionid", "prescriptionno"],
            "IND_INSURANCE_POLICY": ["policyno", "policynumber", "insurancepolicy", "mediclaimno"],
            # Finance batch A — declared after identity + health entries.
            # Avoid bare "card" (too broad — would swallow gift_card, etc.).
            # CVV hints are critical: the recognizer's base score is 0.2 by
            # design, so detection of CVV fields hinges on classify_column_name.
            "IND_RUPAY": ["rupay", "cardno", "cardnumber"],
            "IND_UPI_ID": ["upiid", "upi", "vpa", "upihandle", "paymentaddress"],
            "IND_UAN": ["uan", "uanno", "uannumber", "epfuan", "epfoid"],
            "IND_DEMAT": ["demat", "dematno", "dematac", "dematacc", "dpid", "boid"],
            "IND_CVV": ["cvv", "cvc", "csc", "cv2", "cardverification", "securitycode"],
            # Finance batch B — corporate / tax / investment identifiers.
            # Audited 2026-05-04 against all earlier hints — no shadowing.
            # Bare 3-char hints "cin", "din", "tan" are kept (each is unique
            # vs other hints) but accept FP risk for unusual columns like
            # "important" (contains "tan"), "trading" (contains "din"),
            # "racing" (contains "cin"). These are not realistic PII column
            # names. "companycin" was dropped (contains earlier "pan");
            # "licpolicyno" was dropped (contains earlier "policyno").
            "IND_CIN": ["cin", "cinno", "corporateid", "mcaid"],
            "IND_DIN": ["din", "dinno", "directorid", "directordin", "dpin"],
            "IND_TAN": ["tan", "tanno", "tannumber", "taxdeductionno"],
            "IND_MUTUAL_FUND_FOLIO": ["foliono", "folionumber", "mffolio", "mutualfundfolio", "investorfolio"],
            "IND_LIC_POLICY": ["licpolicy", "licno", "licnumber", "lifeinsurance"],
        }

        for entity, hints in name_hints.items():
            for hint in hints:
                if hint in name:
                    return entity
        return None
