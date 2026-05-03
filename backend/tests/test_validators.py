"""
Unit tests for app.classifiers.validators.

Pure-Python tests, no Presidio. Fast (< 100ms full suite expected).

Test-vector policy:
  - Aadhaar-shaped digit strings are SYNTHETIC. Never commit a real Aadhaar.
    For positive cases we generate the check digit from a fixed prefix using
    our own verhoeff_check_digit(); the round trip exercises both functions
    against each other.
  - Luhn vectors are public test card numbers (Visa 4111-...-1111 etc.) that
    every payments SDK ships in fixtures — safe to commit.
"""
from __future__ import annotations

import pytest

from app.classifiers.validators import (
    gstin_check,
    gstin_check_digit,
    luhn_check,
    mod97_check,
    pan_format_check,
    verhoeff_check,
    verhoeff_check_digit,
)


# ---------------------------------------------------------------------------
# Verhoeff
# ---------------------------------------------------------------------------
class TestVerhoeff:
    # Known vector from the Verhoeff (1969) reference: "2363" passes.
    KNOWN_VALID = (
        "2363",            # original Verhoeff paper / Wikipedia example
        "234567890124",    # 12-digit synthetic — verified by computation
    )

    @pytest.mark.parametrize("number", KNOWN_VALID)
    def test_known_valid_vectors(self, number):
        assert verhoeff_check(number) is True

    @pytest.mark.parametrize("number", [
        "234567890125",    # last digit off-by-one
        "234567890123",    # last digit off-by-one (other direction)
        "987654321098",    # synthetic, deliberately invalid
        "000000000001",    # near-edge invalid
    ])
    def test_known_invalid_vectors(self, number):
        assert verhoeff_check(number) is False

    def test_separators_are_stripped(self):
        # Synthesize a valid 12-digit number, then re-format it.
        cd = verhoeff_check_digit("23456789012")
        n = "23456789012" + str(cd)
        assert verhoeff_check(n) is True
        assert verhoeff_check(f"{n[:4]} {n[4:8]} {n[8:]}") is True
        assert verhoeff_check(f"{n[:4]}-{n[4:8]}-{n[8:]}") is True

    def test_empty_string_is_invalid(self):
        assert verhoeff_check("") is False

    def test_non_digit_is_invalid(self):
        assert verhoeff_check("23456789012A") is False

    def test_all_zeros_is_invalid(self):
        # Common assumption is that all-zeros passes Verhoeff trivially. It
        # doesn't — the P table rotates 0 onto non-zero values for positions
        # > 0, so the accumulator drifts away from 0. Pin the actual behavior.
        assert verhoeff_check("000000000000") is False

    def test_check_digit_round_trip(self):
        for prefix in ("23456789012", "98765432109", "11111111111", "67890123456"):
            cd = verhoeff_check_digit(prefix)
            assert 0 <= cd <= 9
            assert verhoeff_check(prefix + str(cd)) is True

    def test_check_digit_rejects_non_digits(self):
        with pytest.raises(ValueError):
            verhoeff_check_digit("23456789ABC")


# ---------------------------------------------------------------------------
# Luhn
# ---------------------------------------------------------------------------
class TestLuhn:
    @pytest.mark.parametrize("card", [
        "4111111111111111",  # Visa test
        "5500000000000004",  # Mastercard test
        "340000000000009",   # Amex test (15 digits)
        "6011000000000004",  # Discover test
    ])
    def test_industry_test_cards_pass(self, card):
        assert luhn_check(card) is True

    @pytest.mark.parametrize("card", [
        "4111111111111112",  # last digit changed
        "5500000000000005",  # last digit changed
        "1234567890123456",  # arbitrary failure
    ])
    def test_invalid_cards_fail(self, card):
        assert luhn_check(card) is False

    def test_strips_spaces_and_hyphens(self):
        assert luhn_check("4111 1111 1111 1111") is True
        assert luhn_check("4111-1111-1111-1111") is True

    def test_empty_string_is_invalid(self):
        assert luhn_check("") is False

    def test_only_separators_is_invalid(self):
        assert luhn_check("   ---   ") is False


# ---------------------------------------------------------------------------
# MOD-97-10
# ---------------------------------------------------------------------------
class TestMod97:
    @pytest.mark.parametrize("iban", [
        # Public test IBANs (ISO 7064 reference set)
        "GB82WEST12345698765432",
        "DE89370400440532013000",
        "FR1420041010050500013M02606",
    ])
    def test_known_valid_ibans(self, iban):
        # IBAN MOD-97 needs the first 4 chars moved to the end before checking.
        rearranged = iban[4:] + iban[:4]
        assert mod97_check(rearranged) is True

    def test_off_by_one_fails(self):
        # Tweak last char of a known-good IBAN
        bad = "GB82WEST12345698765431"
        assert mod97_check(bad[4:] + bad[:4]) is False

    def test_empty_string_is_invalid(self):
        assert mod97_check("") is False

    def test_non_alnum_is_invalid(self):
        assert mod97_check("GB82_WEST_1234") is False


# ---------------------------------------------------------------------------
# GSTIN
# ---------------------------------------------------------------------------
class TestGSTIN:
    # Round-trip valid cases: compute the check char from a 14-char prefix,
    # then assert the 15-char GSTIN passes.
    PREFIXES = (
        "27ABCPE1234F1Z",
        "07AAGCB5575C1Z",
        "29ABCDE5678G2Z",
        "33MNOPB3456L4Z",
        "22VWXYA5678R9Z",
    )

    @pytest.mark.parametrize("prefix", PREFIXES)
    def test_round_trip(self, prefix):
        cd = gstin_check_digit(prefix)
        assert gstin_check(prefix + cd) is True

    @pytest.mark.parametrize("bad", [
        "27ABCPE1234F1Z5",   # wrong check digit (real test data found in repo)
        "29ABCDE5678G2Z4",   # wrong check digit
        "33MNOPB3456L4Z2",   # wrong check digit
    ])
    def test_known_invalid_checksums(self, bad):
        assert gstin_check(bad) is False

    def test_wrong_length(self):
        assert gstin_check("27ABCPE1234F1Z") is False     # 14 chars
        assert gstin_check("27ABCPE1234F1ZB0") is False   # 16 chars
        assert gstin_check("") is False

    def test_lowercase_normalised(self):
        cd = gstin_check_digit("27ABCPE1234F1Z")
        gstin = ("27ABCPE1234F1Z" + cd).lower()
        assert gstin_check(gstin) is True

    def test_separators_stripped(self):
        cd = gstin_check_digit("27ABCPE1234F1Z")
        full = "27ABCPE1234F1Z" + cd
        assert gstin_check(f"{full[:5]} {full[5:10]} {full[10:]}") is True

    def test_check_digit_rejects_short_prefix(self):
        with pytest.raises(ValueError):
            gstin_check_digit("27ABCPE1234F1")  # 13 chars

    def test_check_digit_rejects_non_alnum(self):
        with pytest.raises(ValueError):
            gstin_check_digit("27ABCPE_234F1Z")


# ---------------------------------------------------------------------------
# PAN structural
# ---------------------------------------------------------------------------
class TestPANFormat:
    @pytest.mark.parametrize("pan", [
        "ABCPE1234F",   # P = individual
        "ABCFE1234F",   # F = firm
        "ABCCE1234F",   # C = company
        "ABCHE1234F",   # H = HUF
        "ABCAE1234F",   # A = AOP
        "ABCTE1234F",   # T = trust
        "ABCBE1234F",   # B = BOI
        "ABCLE1234F",   # L = local authority
        "ABCJE1234F",   # J = artificial juridical
        "ABCGE1234F",   # G = government
    ])
    def test_each_entity_code_passes(self, pan):
        assert pan_format_check(pan) is True

    @pytest.mark.parametrize("bad", [
        "ABCDE1234F",   # 4th char D is not a valid entity code
        "ABCPE12345",   # last char must be a letter
        "ABCP12345F",   # 4 letters before digits, not 5
        "ABCPE123F4",   # digits and letters interleaved wrong
        "ABCPE1234",    # 9 chars
        "ABCPE1234FG",  # 11 chars
        "",
        "abcpe1234f",   # lowercase OK after upper(), but E is not in entity codes
    ])
    def test_invalid_pans_fail(self, bad):
        # Note: lowercase IS normalised, so the lowercase test only fails
        # because the 4th char (P → P after upper) is fine — wait, "abcpe"
        # uppercased is "ABCPE" which has P at index 3, which IS valid.
        # Adjust: re-evaluate that case below.
        if bad == "abcpe1234f":
            assert pan_format_check(bad) is True  # lowercase normalises fine
        else:
            assert pan_format_check(bad) is False

    def test_separators_stripped(self):
        assert pan_format_check("ABCPE 1234 F") is True
        assert pan_format_check("ABCPE-1234-F") is True
