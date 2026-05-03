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

    # Entities that spaCy's NER tags but we want our own recognizers to
    # claim instead. DATE_TIME was the original entry (Aadhaar/DL/phone
    # formats trip spaCy's date NER). NRP (Nationality, Religious or
    # Political group, mapped from spaCy NORP) was added later — it fires
    # at 0.85 on every religion / community / party value and beats our
    # context-gated IND_RELIGION / IND_CASTE / IND_POLITICAL_AFFILIATION
    # at 0.6. Our recognizers route into the right DPDP rule citations;
    # NRP is a generic label that doesn't.
    _SPACY_ENTITIES_TO_STRIP = ("DATE_TIME", "NRP")

    @classmethod
    def _strip_unwanted_spacy_entities(cls, registry: RecognizerRegistry) -> None:
        """Replace SpacyRecognizer with one that doesn't report unwanted
        entities. See _SPACY_ENTITIES_TO_STRIP for rationale per entity."""
        from presidio_analyzer.predefined_recognizers import SpacyRecognizer
        for rec in list(registry.recognizers):
            if isinstance(rec, SpacyRecognizer):
                registry.recognizers.remove(rec)
                safe_entities = [
                    e for e in rec.supported_entities
                    if e not in cls._SPACY_ENTITIES_TO_STRIP
                ]
                registry.add_recognizer(SpacyRecognizer(supported_entities=safe_entities))
                break

    # Backward-compat alias (kept so existing call sites + tests still work).
    @classmethod
    def _strip_date_time_from_spacy_recognizer(cls, registry: RecognizerRegistry) -> None:
        cls._strip_unwanted_spacy_entities(registry)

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

    # Australian recognizers that collide with Indian-shape numerics often
    # enough to cause silent misclassifications in production. We don't
    # serve Australian customers — stripping these is safe.
    #
    # Empirical hit rates measured 2026-05-04 across 50 random samples each:
    #   AU_ACN       (9 digits, Mod-11 checksum):    14% (7/50)  — strip
    #   AU_TFN       (9 digits, Mod-11 checksum):    12% (6/50)  — strip
    #   AU_MEDICARE  (10 digits start 2-6, checksum): 6% (3/50)  — strip
    #   AU_ABN       (11 digits, Mod-89 checksum):    0% (0/50)  — KEEP
    #
    # AU_MEDICARE collides with IND_ESIC's 10-digit pattern; AU_ACN/AU_TFN
    # collide with bare 9-digit values that would otherwise be classified
    # via context (LIC policies, NREGA, employee IDs).
    _PRESIDIO_AUSTRALIAN_RECOGNIZERS_TO_REMOVE = (
        "AuAcnRecognizer",
        "AuTfnRecognizer",
        "AuMedicareRecognizer",
    )

    @classmethod
    def _strip_presidio_indian_recognizers(cls, registry: RecognizerRegistry) -> None:
        for rec in list(registry.recognizers):
            if rec.name in cls._PRESIDIO_INDIAN_RECOGNIZERS_TO_REMOVE:
                registry.recognizers.remove(rec)

    @classmethod
    def _strip_presidio_australian_recognizers(cls, registry: RecognizerRegistry) -> None:
        for rec in list(registry.recognizers):
            if rec.name in cls._PRESIDIO_AUSTRALIAN_RECOGNIZERS_TO_REMOVE:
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
        self._strip_presidio_australian_recognizers(registry)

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
            # "emailaddress" / "emailid" / "mailid" added so classify_column_name's
            # longest-match resolution prefers EMAIL_ADDRESS over LOCATION's
            # bare "address" hint for columns like "email_address" / "user_email_id".
            "EMAIL_ADDRESS": ["email", "mail", "emailaddress", "emailid", "mailid"],
            "PERSON": ["name", "fullname", "firstname", "lastname"],
            "IND_BANK_ACCOUNT": ["account", "acctno", "accountnumber"],
            "IND_IFSC": ["ifsc"],
            "IND_GSTIN": ["gst", "gstin"],
            "IND_DRIVING_LICENSE": ["drivinglicense", "dlno", "drivingnumber"],
            "IND_VOTER_ID": ["voter", "epic"],
            "IND_PASSPORT": ["passport"],
            "LOCATION": ["address", "city", "state", "pincode", "zipcode"],
            # DOB hints moved to IND_DOB (added in the context-required batch).
            # DATE_TIME entity itself is stripped from SpacyRecognizer (see
            # _SPACY_ENTITIES_TO_STRIP), so leaving an empty entry would be
            # dead code.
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
            # "cardno" / "cardnumber" dropped — duplicates of CREDIT_CARD's
            # hints; CREDIT_CARD is iterated earlier and longest-match
            # resolution would tie. Card-number columns route to CREDIT_CARD
            # which covers RuPay too (via Presidio for 60/65/508 prefixes
            # and via our IND_RUPAY for 81/82).
            "IND_RUPAY": ["rupay"],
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
            # Identity gaps batch — government-issued IDs.
            # Audited 2026-05-04 — no shadowing after dropping conflicting hints:
            #   "epfaccount" / "pfaccount" → would route to IND_BANK_ACCOUNT via "account"
            #   "jobcardno" → would route to CREDIT_CARD via "cardno"
            # Practical impact: columns literally named "epf_account" route to
            # IND_BANK_ACCOUNT; "job_card_no" routes to CREDIT_CARD. Use
            # "epf_no" / "epf_member_id" / "job_card" without "_no" suffix
            # for clean routing to these new entities.
            "IND_RATION_CARD": ["rationcard", "rationno", "rcnumber", "pdsid", "nfsaid"],
            "IND_EPF_ACCOUNT": ["epfno", "pfno", "pfnumber", "epfmemberid"],
            "IND_ESIC": ["esicno", "esicnumber", "esino", "ipno", "esicid"],
            "IND_NREGA_JOB_CARD": ["nregacard", "jobcard", "mgnregaid", "nregano"],
            # DPDP sensitive — gazetteer batch.
            # NEVER use bare "category" (banned per standing rules — collides
            # with product_category, expense_category, etc.). NEVER use bare
            # "orientation" (page_orientation, device_orientation collisions).
            # "voterpreference" was dropped (shadowed by IND_VOTER_ID.voter).
            "IND_CASTE": ["caste", "socialcategory", "reservationstatus", "communitycategory", "castecategory"],
            "IND_RELIGION": ["religion", "religiousaffiliation", "faith", "dharma", "religiousbelief"],
            "IND_SEXUAL_ORIENTATION": ["sexualorientation", "lgbtstatus", "lgbtqstatus", "queeridentity", "sexuality"],
            "IND_POLITICAL_AFFILIATION": ["politicalaffiliation", "politicalparty", "partyid", "partyaffiliation", "votedfor", "politicalviews"],
            "IND_TRADE_UNION": ["tradeunion", "unionmembership", "unionmember", "unionaffiliation", "labourunion", "laborunion"],
            # DPDP sensitive — context-required batch.
            # "faceencoding" was dropped (substring "din" routed to IND_DIN);
            # use "facialtemplate" or "facialrecognition" instead. Bare
            # "guardian" catches guardian_id / guardian_relationship; columns
            # like "guardian_name" still route to PERSON via "name" (PERSON is
            # iterated earlier — accepted limitation, since guardian_name is
            # genuinely a person's name).
            "IND_BIOMETRIC": ["biometric", "fingerprint", "irisscan", "iristemplate", "facialtemplate", "biometrictemplate", "biometrichash", "fingerprinttemplate", "fingerprinthash", "voiceprint", "retinascan", "facialrecognition"],
            "IND_GENETIC": ["genetic", "genome", "genomic", "dnasequence", "geneticmarker", "snpid", "variantid", "allele", "chromosome", "geneexpression", "genetictestresult", "23andmeid", "ancestryid"],
            "IND_DOB": ["dob", "dateofbirth", "birthdate"],
            "IND_CHILDRENS_DATA": ["minorstatus", "isminor", "guardian", "parentalconsent", "parentconsent", "schoolid", "studentid", "guardianrelationship"],
        }

        # Longest-match wins, with iteration order as tiebreak. This
        # resolves shadowings cleanly: a column "abha_address" matches
        # both LOCATION's "address" (7 chars) and IND_ABHA_ADDRESS's
        # "abhaaddress" (11 chars) — the longer hint wins, surfacing the
        # more-specific (and more-sensitive) entity. Without longest-match
        # the LOW-tier LOCATION would silently mask the SENSITIVE_PERSONAL
        # IND_ABHA_ADDRESS.
        best_entity: Optional[str] = None
        best_len = 0
        for entity, hints in name_hints.items():
            for hint in hints:
                if hint in name and len(hint) > best_len:
                    best_entity = entity
                    best_len = len(hint)
        return best_entity
