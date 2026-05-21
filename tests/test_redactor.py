"""Tests for the :class:`Redactor` orchestrator."""

from __future__ import annotations

import dataclasses
import json

import pytest

from livekit.plugins.piiguard import (
    PIIDetector,
    Redactor,
)
from livekit.plugins.piiguard.types import DetectedEntity


class _FakeDetector(PIIDetector):
    def __init__(self, entities: list[DetectedEntity]) -> None:
        self._entities = entities

    @property
    def name(self) -> str:
        return "fake"

    async def detect(self, text: str) -> list[DetectedEntity]:
        return list(self._entities)


@pytest.mark.asyncio
async def test_redact_replaces_with_placeholder_by_default() -> None:
    r = Redactor()
    out = await r.redact("Email me at jane@example.com today")
    assert out.original == "Email me at jane@example.com today"
    assert out.redacted == "Email me at [EMAIL_ADDRESS] today"
    assert out.has_pii


@pytest.mark.asyncio
async def test_redact_empty_string() -> None:
    r = Redactor()
    out = await r.redact("")
    assert out.redacted == ""
    assert not out.has_pii


@pytest.mark.asyncio
async def test_redact_no_pii() -> None:
    r = Redactor()
    out = await r.redact("Just a normal sentence")
    assert out.redacted == "Just a normal sentence"
    assert not out.has_pii


@pytest.mark.asyncio
async def test_hash_strategy() -> None:
    r = Redactor(strategy="hash")
    out = await r.redact("Send to a@b.com")
    assert "[EMAIL_ADDRESS]" not in out.redacted
    assert "#EMAIL_ADDRESS_" in out.redacted


@pytest.mark.asyncio
async def test_mask_strategy() -> None:
    r = Redactor(strategy="mask")
    out = await r.redact("Email a@b.com here")
    assert "*" in out.redacted
    assert "a@b.com" not in out.redacted


@pytest.mark.asyncio
async def test_entity_types_filter_what_redactor_acts_on() -> None:
    """``entity_types`` restricts what's redacted, not what's detected."""
    r = Redactor(entity_types=["US_SSN"])
    out = await r.redact("Email a@b.com SSN 123-45-6789")
    # SSN is redacted, email is left alone
    assert "[US_SSN]" in out.redacted
    assert "a@b.com" in out.redacted
    # But the audit log still shows both detected entities
    detected_types = {e.entity_type for e in out.entities}
    assert "EMAIL_ADDRESS" in detected_types
    assert "US_SSN" in detected_types


@pytest.mark.asyncio
async def test_min_confidence_drops_low_scoring_entities() -> None:
    fake = _FakeDetector(
        [
            DetectedEntity("PERSON", 0, 4, "Jane", confidence=0.3),
            DetectedEntity("PERSON", 5, 10, "Smith", confidence=0.9),
        ]
    )
    r = Redactor(detector=fake, min_confidence=0.5)
    out = await r.redact("Jane Smith")
    # Both detected entities are reported; only the high-confidence one
    # actually got redacted
    assert "Jane" in out.redacted
    assert "Smith" not in out.redacted
    assert "[PERSON]" in out.redacted


@pytest.mark.asyncio
async def test_summary_counts_entity_types() -> None:
    r = Redactor()
    out = await r.redact("Emails a@b.com and c@d.com and SSN 123-45-6789")
    summary = out.summary()
    assert summary.get("EMAIL_ADDRESS") == 2
    assert summary.get("US_SSN") == 1


@pytest.mark.asyncio
async def test_redact_messages_produces_transcript() -> None:
    r = Redactor()
    messages = [
        {"role": "user", "content": "Hi, my email is jane@example.com"},
        {"role": "assistant", "content": "Thanks Jane, I'll send to that email."},
        {"role": "user", "content": "Call me at 415-555-1234"},
    ]
    out = await r.redact_messages(messages)
    assert len(out.messages) == 3
    assert out.messages[0].role == "user"
    assert "[EMAIL_ADDRESS]" in out.messages[0].redacted
    assert "[PHONE_NUMBER]" in out.messages[2].redacted
    assert out.entity_counts.get("EMAIL_ADDRESS") == 1
    assert out.entity_counts.get("PHONE_NUMBER") == 1


@pytest.mark.asyncio
async def test_redact_messages_to_text_excludes_raw_pii() -> None:
    r = Redactor()
    out = await r.redact_messages([{"role": "user", "content": "jane@example.com"}])
    rendered = out.to_text()
    assert "jane@example.com" not in rendered
    assert "[EMAIL_ADDRESS]" in rendered


@pytest.mark.asyncio
async def test_transcript_serializes_without_raw_pii_by_default() -> None:
    """A whole transcript must be safe to json.dumps into a compliance store.

    Regression: RedactedMessage used to keep DetectedEntity.text, so
    dataclasses.asdict(transcript) leaked the raw matched substrings even
    though to_text() was clean.
    """
    r = Redactor()
    raw = "Reach jane@example.com, SSN 123-45-6789, card 4111111111111111"
    out = await r.redact_messages([{"role": "user", "content": raw}])

    blob = json.dumps(dataclasses.asdict(out))
    for secret in ("jane@example.com", "123-45-6789", "4111111111111111"):
        assert secret not in blob

    # text is blanked but the audit-relevant fields survive
    ent = out.messages[0].entities[0]
    assert ent.text == ""
    assert ent.entity_type
    assert ent.end > ent.start
    # entity_counts is still accurate even though raw text was stripped
    assert out.entity_counts.get("EMAIL_ADDRESS") == 1
    assert out.entity_counts.get("US_SSN") == 1


@pytest.mark.asyncio
async def test_keep_entity_text_retains_raw_for_audit() -> None:
    r = Redactor(keep_entity_text=True)
    out = await r.redact_messages([{"role": "user", "content": "email jane@example.com"}])
    texts = {e.text for e in out.messages[0].entities}
    assert "jane@example.com" in texts


@pytest.mark.asyncio
async def test_single_string_redact_still_keeps_entity_text() -> None:
    """keep_entity_text only governs the transcript artifact, not redact()."""
    r = Redactor()  # default: strip in transcript
    out = await r.redact("email jane@example.com")
    assert out.entities[0].text == "jane@example.com"


@pytest.mark.asyncio
async def test_redact_messages_preserves_metadata() -> None:
    r = Redactor()
    out = await r.redact_messages(
        [{"role": "user", "content": "hi", "timestamp": 12345, "id": "msg-1"}]
    )
    assert out.messages[0].metadata == {"timestamp": 12345, "id": "msg-1"}


@pytest.mark.asyncio
async def test_custom_detector_is_used() -> None:
    fake = _FakeDetector([DetectedEntity("CUSTOM", 0, 5, "hello", detector="fake")])
    r = Redactor(detector=fake)
    out = await r.redact("hello world")
    assert out.redacted == "[CUSTOM] world"


@pytest.mark.asyncio
async def test_structural_detector_works_without_inheriting_protocol() -> None:
    """Contract: a backend that merely implements name + detect (no import of
    or inheritance from PIIDetector) is a valid detector. This is what makes a
    second backend droppable with zero changes to piiguard's public types.
    """

    class StructuralDetector:  # deliberately does NOT subclass PIIDetector
        @property
        def name(self) -> str:
            return "structural"

        async def detect(self, text: str) -> list[DetectedEntity]:
            return [DetectedEntity("PERSON", 0, 5, text[:5], detector=self.name)]

    det = StructuralDetector()
    assert isinstance(det, PIIDetector)  # @runtime_checkable Protocol

    r = Redactor(detector=det)
    out = await r.redact("hello world")
    assert out.redacted == "[PERSON] world"
    assert out.entities[0].detector == "structural"
