"""
Pure checksum / structural validators for Indian PII recognizers.

Dependency-free on purpose — no Presidio, no spaCy, no project imports.
This makes every function trivially unit-testable and importable from
PatternRecognizer.validate_result() hooks without circular-import risk.

Each public function:
  - Strips spaces and hyphens before validation.
  - Returns False (not raises) on wrong length, illegal characters, or
    failed checksum. Raising would propagate into Presidio's analyzer
    loop and is not the contract validate_result() expects.

The check-digit *generators* (verhoeff_check_digit, gstin_check_digit)
are exposed for synthesizing test vectors without leaking real PII.
They DO raise on bad input — they are not part of the validate_result
hot path.
"""
from __future__ import annotations

import re

__all__ = [
    "verhoeff_check",
    "verhoeff_check_digit",
    "generate_valid_aadhaar",
    "generate_valid_gstin",
    "luhn_check",
    "mod97_check",
    "gstin_check",
    "gstin_check_digit",
    "pan_format_check",
]


# ---------------------------------------------------------------------------
# Verhoeff (UIDAI Aadhaar, EPFO UAN)
# ---------------------------------------------------------------------------
# Tables per Verhoeff (1969) and the ISO 7064 reference. d = dihedral group D5
# multiplication table, p = permutation table, inv = inverses for D5.
_V_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_V_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)
_V_INV = (0, 4, 3, 2, 1, 5, 6, 7, 8, 9)

_SEPARATORS_RE = re.compile(r"[\s\-]")


def verhoeff_check(digits: str) -> bool:
    """Verhoeff (ISO 7064 MOD 11,2 alternative) check; used by UIDAI Aadhaar.

    The last digit is the check digit. Returns True iff the full string
    (including the trailing check digit) passes Verhoeff.
    """
    cleaned = _SEPARATORS_RE.sub("", digits)
    if not cleaned or not cleaned.isdigit():
        return False
    c = 0
    for i, ch in enumerate(reversed(cleaned)):
        c = _V_D[c][_V_P[i % 8][int(ch)]]
    return c == 0


def verhoeff_check_digit(prefix: str) -> int:
    """Compute the Verhoeff check digit for a prefix (without check digit).

    Used to synthesize valid test identifiers. Raises ValueError on non-digit
    input — callers building test vectors should know what they're feeding in.
    """
    cleaned = _SEPARATORS_RE.sub("", prefix)
    if not cleaned or not cleaned.isdigit():
        raise ValueError("verhoeff_check_digit requires non-empty digit string")
    c = 0
    for i, ch in enumerate(reversed(cleaned)):
        c = _V_D[c][_V_P[(i + 1) % 8][int(ch)]]
    return _V_INV[c]


def generate_valid_aadhaar(prefix11: str) -> str:
    """Synthesize a Verhoeff-valid 12-digit Aadhaar from an 11-digit prefix.

    The Aadhaar recognizer requires:
      - 12 digits total
      - first digit in [2-9] (UIDAI never issues Aadhaars starting with 0/1)
      - Verhoeff check digit at position 12

    Used by the test suite and by e2e_seed.py to generate fixture data that
    the recognizer will actually accept. Raises ValueError on bad prefix.
    """
    cleaned = _SEPARATORS_RE.sub("", prefix11)
    if len(cleaned) != 11 or not cleaned.isdigit():
        raise ValueError("generate_valid_aadhaar requires 11 digits")
    if cleaned[0] in ("0", "1"):
        raise ValueError("Aadhaar first digit must be in 2-9")
    return cleaned + str(verhoeff_check_digit(cleaned))


# ---------------------------------------------------------------------------
# Luhn (ISO/IEC 7812-1) — credit/debit cards, IMEI
# ---------------------------------------------------------------------------
_NON_DIGIT_RE = re.compile(r"\D")


def luhn_check(digits: str) -> bool:
    """Luhn mod-10 check (ISO/IEC 7812-1). Strips non-digits before checking."""
    cleaned = _NON_DIGIT_RE.sub("", digits)
    if not cleaned:
        return False
    total = 0
    parity = len(cleaned) % 2
    for i, ch in enumerate(cleaned):
        d = int(ch)
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


# ---------------------------------------------------------------------------
# ISO 7064 MOD-97-10 — IBAN-style identifiers
# ---------------------------------------------------------------------------
def mod97_check(value: str) -> bool:
    """ISO 7064 MOD-97-10 check. Returns True iff numeric expansion mod 97 == 1.

    Letters expand to two-digit values (A=10..Z=35), digits stay. Caller is
    responsible for any IBAN-style rearrangement (move first 4 chars to end)
    before calling. Provided generically so it's reusable for non-IBAN MOD-97
    schemes.
    """
    cleaned = _SEPARATORS_RE.sub("", value).upper()
    if not cleaned or not cleaned.isalnum():
        return False
    parts: list[str] = []
    for ch in cleaned:
        if ch.isdigit():
            parts.append(ch)
        elif "A" <= ch <= "Z":
            parts.append(str(ord(ch) - ord("A") + 10))
        else:
            return False
    expanded = "".join(parts)
    if not expanded:
        return False
    return int(expanded) % 97 == 1


# ---------------------------------------------------------------------------
# GSTIN — GSTN-spec base-36 checksum
# ---------------------------------------------------------------------------
# 15 chars: state(2) + PAN(10) + entity(1) + 'Z' + check(1).
# Algorithm per GSTN documentation: each char's base-36 value times an
# alternating factor (1,2,1,2,... starting at 1 for position 0); for each
# product, sum (quotient // 36) + (product % 36); check = (36 - sum % 36) % 36.

def _b36_value(ch: str) -> int:
    if ch.isdigit():
        return int(ch)
    if "A" <= ch <= "Z":
        return ord(ch) - ord("A") + 10
    raise ValueError(f"non-base36 character: {ch!r}")


def _b36_char(v: int) -> str:
    if 0 <= v < 10:
        return str(v)
    if 10 <= v < 36:
        return chr(ord("A") + v - 10)
    raise ValueError(f"value out of base36 range: {v}")


def gstin_check_digit(prefix14: str) -> str:
    """Compute the GSTN check character for the first 14 chars of a GSTIN.

    Raises ValueError on bad input — for synthesizing test vectors only.
    """
    cleaned = _SEPARATORS_RE.sub("", prefix14).upper()
    if len(cleaned) != 14 or not cleaned.isalnum():
        raise ValueError("gstin_check_digit requires 14 alphanumeric chars")
    factor = 1
    total = 0
    for ch in cleaned:
        product = _b36_value(ch) * factor
        total += (product // 36) + (product % 36)
        factor = 2 if factor == 1 else 1
    return _b36_char((36 - total % 36) % 36)


def generate_valid_gstin(prefix14: str) -> str:
    """Synthesize a checksum-valid 15-char GSTIN from a 14-char prefix.

    Used by the test suite and by e2e_seed.py to generate fixture data the
    GSTIN recognizer will accept. Raises ValueError on bad prefix.
    """
    cleaned = _SEPARATORS_RE.sub("", prefix14).upper()
    if len(cleaned) != 14 or not cleaned.isalnum():
        raise ValueError("generate_valid_gstin requires 14 alphanumeric chars")
    return cleaned + gstin_check_digit(cleaned)


def gstin_check(gstin: str) -> bool:
    """GSTN-spec base-36 checksum on a 15-char GSTIN."""
    cleaned = _SEPARATORS_RE.sub("", gstin).upper()
    if len(cleaned) != 15 or not cleaned.isalnum():
        return False
    try:
        expected = gstin_check_digit(cleaned[:14])
    except ValueError:
        return False
    return expected == cleaned[14]


# ---------------------------------------------------------------------------
# PAN — structural validator (no checksum exists in the spec)
# ---------------------------------------------------------------------------
# 10 chars: AAAAA0000A. Position 3 is the entity-type code:
#   P=Person, F=Firm, C=Company, H=HUF, A=AOP, T=Trust, B=BOI,
#   L=Local Authority, J=Artificial Juridical Person, G=Government.
_PAN_ENTITY_CODES = "PFCHATBLJG"


def pan_format_check(pan: str) -> bool:
    """PAN structural check: 5 letters + 4 digits + 1 letter, with the 4th
    letter restricted to a known entity-type code. PAN has no published
    checksum, so structural validation is the strongest available check."""
    cleaned = _SEPARATORS_RE.sub("", pan).upper()
    if len(cleaned) != 10:
        return False
    if not (cleaned[:5].isalpha() and cleaned[5:9].isdigit() and cleaned[9].isalpha()):
        return False
    return cleaned[3] in _PAN_ENTITY_CODES
