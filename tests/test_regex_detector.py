"""Tests for the zero-dependency regex detector."""

from __future__ import annotations

import pytest

from livekit.plugins.piiguard import Redactor, RegexPIIDetector

# Synthetic only — canonical test vectors, documentation ranges, obviously
# fake values. One or more positive examples per built-in entity type. This
# is the false-negative guard: the worst possible regression in a PII plugin
# is silently no longer catching one of these.
_FALSE_NEGATIVES: list[tuple[str, str, str]] = [
    ("EMAIL_ADDRESS", "reach me at jane@example.com please", "EMAIL_ADDRESS"),
    ("EMAIL_ADDRESS", "a.b+tag@dept.example.org is fine too", "EMAIL_ADDRESS"),
    ("PHONE_NUMBER", "call +1 (415) 555-2671 anytime", "PHONE_NUMBER"),
    ("PHONE_NUMBER", "ring 415-555-0142 after noon", "PHONE_NUMBER"),
    ("US_SSN", "ssn 123-45-6789 on file", "US_SSN"),
    ("US_SSN", "alt ssn 456-78-9012 noted", "US_SSN"),
    ("CREDIT_CARD", "visa 4111 1111 1111 1111 charged", "CREDIT_CARD"),
    ("CREDIT_CARD", "mc 5500 0000 0000 0004 declined", "CREDIT_CARD"),
    ("IBAN", "wire to DE89370400440532013000 today", "IBAN"),
    ("IBAN", "or GB82WEST12345698765432 instead", "IBAN"),
    ("IP_ADDRESS", "host 203.0.113.42 responded", "IP_ADDRESS"),
    ("IP_ADDRESS", "peer 198.51.100.7 timed out", "IP_ADDRESS"),
    ("URL", "see https://example.com/path?q=1 for docs", "URL"),
    ("US_ZIP_CODE", "billing zip 90210 on file", "US_ZIP_CODE"),
    ("US_ZIP_CODE", "shipped to CA 94105 today", "US_ZIP_CODE"),
    ("US_ZIP_CODE", "zip 12345-6789 on the label", "US_ZIP_CODE"),
    ("DATE_OF_BIRTH", "dob 1985-07-23 recorded", "DATE_OF_BIRTH"),
    ("DATE_OF_BIRTH", "born 07/23/1985 per records", "DATE_OF_BIRTH"),
    ("DATE_OF_BIRTH", "dob 23.07.1985 (eu format)", "DATE_OF_BIRTH"),
    ("MAC_ADDRESS", "nic 00:1A:2B:3C:4D:5E up", "MAC_ADDRESS"),
    ("MAC_ADDRESS", "nic 00-1a-2b-3c-4d-5e down", "MAC_ADDRESS"),
    ("BITCOIN_ADDRESS", "send to 1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa now", "BITCOIN_ADDRESS"),
    ("BITCOIN_ADDRESS", "or 3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy works", "BITCOIN_ADDRESS"),
    ("AWS_ACCESS_KEY", "key AKIAIOSFODNN7EXAMPLE leaked", "AWS_ACCESS_KEY"),
    ("GITHUB_TOKEN", "token ghp_0123456789abcdefghijklmnopqrstuvwxyz committed", "GITHUB_TOKEN"),
    ("JWT", "bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJhYmMifQ.c2lnbmF0dXJl sent", "JWT"),
]

# Representative non-PII prose that must pass through completely untouched.
_FALSE_POSITIVES: list[str] = [
    "Let's sync tomorrow afternoon about the roadmap.",
    "We onboarded forty-two new users this quarter.",
    "The cabin temperature was set to 21 degrees.",
    "Move the widget three pixels to the left.",
    "Chapter 12 covers retry semantics in detail.",
    "Our SLA target is 99 percent uptime this year.",
    "Please restart the service and tail the logs.",
    # A bare 5-digit token with no ZIP/postal/state context must NOT be
    # redacted as [US_ZIP_CODE] — false-positive guard against order
    # numbers, foreign postal codes, etc.
    "The order number is 90210 and it ships on Friday.",
    "Internal reference 48200 was logged against the ticket.",
]


@pytest.mark.parametrize(("label", "text", "expected_type"), _FALSE_NEGATIVES, ids=lambda v: v)
async def test_false_negative_battery_detects_and_redacts(
    label: str, text: str, expected_type: str
) -> None:
    detected = await RegexPIIDetector().detect(text)
    types = {e.entity_type for e in detected}
    assert expected_type in types, f"{label}: {expected_type} not detected in {text!r}"

    # The matched raw value must be gone and a placeholder must be present.
    raw = next(e.text for e in detected if e.entity_type == expected_type)
    out = await Redactor().redact(text)
    assert raw not in out.redacted, f"{label}: raw value survived redaction"
    assert f"[{expected_type}]" in out.redacted


@pytest.mark.parametrize("text", _FALSE_POSITIVES, ids=lambda v: v)
async def test_false_positive_battery_passes_through_untouched(text: str) -> None:
    out = await Redactor().redact(text)
    assert out.redacted == text
    assert not out.has_pii


@pytest.mark.asyncio
async def test_detects_email() -> None:
    det = RegexPIIDetector()
    out = await det.detect("My email is jane.doe@example.com.")
    assert any(e.entity_type == "EMAIL_ADDRESS" and e.text == "jane.doe@example.com" for e in out)


@pytest.mark.asyncio
async def test_detects_credit_card_with_luhn_validation() -> None:
    det = RegexPIIDetector()
    # Visa test number (passes Luhn)
    out = await det.detect("My card is 4111 1111 1111 1111 please")
    types = [e.entity_type for e in out]
    assert "CREDIT_CARD" in types


@pytest.mark.asyncio
async def test_credit_card_rejects_non_luhn_numbers() -> None:
    det = RegexPIIDetector(entity_types=["CREDIT_CARD"])
    out = await det.detect("Random 16 digits: 1234567890123456 here")
    # 1234567890123456 fails Luhn → should not be flagged as CREDIT_CARD
    assert not any(e.entity_type == "CREDIT_CARD" for e in out)


@pytest.mark.asyncio
async def test_detects_ssn_with_validation() -> None:
    det = RegexPIIDetector()
    out = await det.detect("SSN: 123-45-6789")
    assert any(e.entity_type == "US_SSN" for e in out)


@pytest.mark.asyncio
async def test_ssn_rejects_invalid_area_numbers() -> None:
    det = RegexPIIDetector(entity_types=["US_SSN"])
    out = await det.detect("Invalid SSN: 000-12-3456")
    assert not any(e.entity_type == "US_SSN" for e in out)


@pytest.mark.asyncio
async def test_detects_iban_with_mod97_validation() -> None:
    det = RegexPIIDetector()
    # Valid German IBAN test value
    out = await det.detect("Send to DE89370400440532013000 please")
    assert any(e.entity_type == "IBAN" for e in out)


@pytest.mark.asyncio
async def test_iban_rejects_bad_checksum() -> None:
    det = RegexPIIDetector(entity_types=["IBAN"])
    out = await det.detect("Bad IBAN: DE00370400440532013000")
    assert not any(e.entity_type == "IBAN" for e in out)


@pytest.mark.asyncio
async def test_detects_phone_number() -> None:
    det = RegexPIIDetector()
    out = await det.detect("Call me at +1 (415) 555-2671 anytime")
    assert any(e.entity_type == "PHONE_NUMBER" for e in out)


@pytest.mark.asyncio
async def test_detects_ip_address() -> None:
    det = RegexPIIDetector()
    out = await det.detect("Server is at 203.0.113.42")
    assert any(e.entity_type == "IP_ADDRESS" for e in out)


@pytest.mark.asyncio
async def test_detects_aws_access_key() -> None:
    det = RegexPIIDetector()
    out = await det.detect("My key is AKIAIOSFODNN7EXAMPLE oops")
    assert any(e.entity_type == "AWS_ACCESS_KEY" for e in out)


@pytest.mark.asyncio
async def test_filters_by_entity_type() -> None:
    det = RegexPIIDetector(entity_types=["EMAIL_ADDRESS"])
    out = await det.detect("Email a@b.com and call 555-123-4567")
    types = {e.entity_type for e in out}
    assert types == {"EMAIL_ADDRESS"}


@pytest.mark.asyncio
async def test_filters_by_group_alias_pii() -> None:
    det = RegexPIIDetector(entity_types=["pii"])
    out = await det.detect("Token AKIAIOSFODNN7EXAMPLE and email a@b.com")
    types = {e.entity_type for e in out}
    # AWS_ACCESS_KEY is in "secrets", not "pii" — should be filtered out
    assert "EMAIL_ADDRESS" in types
    assert "AWS_ACCESS_KEY" not in types


@pytest.mark.asyncio
async def test_returns_correct_offsets() -> None:
    det = RegexPIIDetector(entity_types=["EMAIL_ADDRESS"])
    text = "Contact jane@example.com today"
    out = await det.detect(text)
    assert len(out) == 1
    entity = out[0]
    assert text[entity.start : entity.end] == "jane@example.com"


@pytest.mark.asyncio
async def test_empty_input() -> None:
    det = RegexPIIDetector()
    assert await det.detect("") == []


@pytest.mark.asyncio
async def test_no_pii_returns_empty() -> None:
    det = RegexPIIDetector()
    assert await det.detect("Just a casual sentence with no PII at all.") == []


@pytest.mark.asyncio
async def test_detector_name() -> None:
    assert RegexPIIDetector().name == "regex"
