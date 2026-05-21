"""Locale packs + context-anchored US_ZIP_CODE.

Contract coverage:
  - a bare 5-digit token is not unconditionally a US ZIP (the reported bug);
  - ZIP+4 and context-anchored ZIPs are still caught (no false negative);
  - US identifiers are off when the ``us`` pack is not selected;
  - the Polish pack detects PESEL / NIP / postal with checksum validation
    and rejects bad checksums (the false-positive guard for national IDs);
  - pack selection is validated.
"""

from __future__ import annotations

import pytest

from livekit.plugins.piiguard import RegexPIIDetector

# Synthetic, checksum-valid national IDs (canonical documentation values).
VALID_PESEL = "44051401359"
INVALID_PESEL = "44051401358"  # last digit broken
VALID_NIP = "1234563218"
INVALID_NIP = "1234563217"  # check digit broken


async def _types(detector: RegexPIIDetector, text: str) -> set[str]:
    return {e.entity_type for e in await detector.detect(text)}


# --- US_ZIP_CODE context anchoring ------------------------------------------


@pytest.mark.asyncio
async def test_bare_5_digit_is_not_a_zip_without_context() -> None:
    det = RegexPIIDetector()  # default packs = core + us
    assert "US_ZIP_CODE" not in await _types(det, "the order number is 90210 here")
    assert "US_ZIP_CODE" not in await _types(det, "reference 48200 logged")


@pytest.mark.asyncio
async def test_zip_keyword_anchors_a_bare_5_digit() -> None:
    det = RegexPIIDetector()
    assert "US_ZIP_CODE" in await _types(det, "billing zip 90210 on file")
    assert "US_ZIP_CODE" in await _types(det, "postal code 94105 please")


@pytest.mark.asyncio
async def test_us_state_token_anchors_a_bare_5_digit() -> None:
    det = RegexPIIDetector()
    assert "US_ZIP_CODE" in await _types(det, "ships to CA 94105 tomorrow")


@pytest.mark.asyncio
async def test_zip_plus_four_is_self_anchoring() -> None:
    det = RegexPIIDetector()
    assert "US_ZIP_CODE" in await _types(det, "the label reads 12345-6789 exactly")


# --- pack scoping -----------------------------------------------------------


@pytest.mark.asyncio
async def test_default_packs_exclude_polish_identifiers() -> None:
    det = RegexPIIDetector()  # core + us
    out = await _types(det, f"PESEL {VALID_PESEL} i NIP {VALID_NIP}, kod 00-950")
    assert "PL_PESEL" not in out
    assert "PL_NIP" not in out
    assert "PL_POSTAL_CODE" not in out


@pytest.mark.asyncio
async def test_polish_pack_detects_national_ids() -> None:
    det = RegexPIIDetector(packs=("core", "pl"))
    out = await _types(det, f"PESEL {VALID_PESEL}, NIP {VALID_NIP}, kod pocztowy 00-950")
    assert {"PL_PESEL", "PL_NIP", "PL_POSTAL_CODE"} <= out


@pytest.mark.asyncio
async def test_polish_pack_drops_us_identifiers() -> None:
    det = RegexPIIDetector(packs=("core", "pl"))
    out = await _types(det, "ssn 123-45-6789 and billing zip 90210")
    assert "US_SSN" not in out
    assert "US_ZIP_CODE" not in out


@pytest.mark.asyncio
async def test_pesel_checksum_rejects_bad_value() -> None:
    det = RegexPIIDetector(packs=("pl",))
    assert "PL_PESEL" in await _types(det, f"PESEL {VALID_PESEL}")
    assert "PL_PESEL" not in await _types(det, f"PESEL {INVALID_PESEL}")


@pytest.mark.asyncio
async def test_nip_checksum_rejects_bad_value() -> None:
    det = RegexPIIDetector(packs=("pl",))
    assert "PL_NIP" in await _types(det, f"NIP {VALID_NIP}")
    assert "PL_NIP" not in await _types(det, f"NIP {INVALID_NIP}")


@pytest.mark.asyncio
async def test_all_pack_activates_everything() -> None:
    det = RegexPIIDetector(packs=("all",))
    out = await _types(det, f"ssn 123-45-6789, PESEL {VALID_PESEL}, email a@b.com, zip 90210")
    assert {"US_SSN", "PL_PESEL", "EMAIL_ADDRESS", "US_ZIP_CODE"} <= out


@pytest.mark.asyncio
async def test_unknown_pack_raises() -> None:
    with pytest.raises(ValueError, match="Unknown regex pack"):
        RegexPIIDetector(packs=("core", "klingon"))


@pytest.mark.asyncio
async def test_entity_type_filter_still_composes_with_packs() -> None:
    det = RegexPIIDetector(entity_types=["PL_PESEL"], packs=("core", "pl"))
    out = await _types(det, f"PESEL {VALID_PESEL}, email a@b.com")
    assert out == {"PL_PESEL"}
