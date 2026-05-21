"""Tests for replacement strategies."""

from __future__ import annotations

import pytest

from livekit.plugins.piiguard import (
    DetectedEntity,
    hash_strategy,
    mask_strategy,
    placeholder_strategy,
    redact_strategy,
    resolve_strategy,
)


def _entity(type_: str, start: int, end: int, text: str) -> DetectedEntity:
    return DetectedEntity(entity_type=type_, start=start, end=end, text=text)


def test_placeholder_replaces_with_entity_type() -> None:
    text = "My email is jane@example.com today"
    e = _entity("EMAIL_ADDRESS", 12, 28, "jane@example.com")
    assert placeholder_strategy(text, [e]) == "My email is [EMAIL_ADDRESS] today"


def test_placeholder_custom_template() -> None:
    text = "Send to jane@example.com"
    e = _entity("EMAIL_ADDRESS", 8, 24, "jane@example.com")
    out = placeholder_strategy(text, [e], template="<{entity_type}>")
    assert out == "Send to <EMAIL_ADDRESS>"


def test_hash_is_deterministic() -> None:
    text = "ssn 123-45-6789 ssn 123-45-6789"
    e1 = _entity("US_SSN", 4, 15, "123-45-6789")
    e2 = _entity("US_SSN", 20, 31, "123-45-6789")
    out = hash_strategy(text, [e1, e2])
    # Both occurrences should hash to the same value
    parts = out.split()
    # parts[1] and parts[3] are the two hashes; they must match
    assert parts[1] == parts[3]


def test_hash_is_salt_sensitive() -> None:
    e = _entity("US_SSN", 0, 11, "123-45-6789")
    a = hash_strategy("123-45-6789", [e], salt="salt-a")
    b = hash_strategy("123-45-6789", [e], salt="salt-b")
    assert a != b


def test_mask_replaces_with_stars() -> None:
    text = "Card 4111111111111111 end"
    e = _entity("CREDIT_CARD", 5, 21, "4111111111111111")
    out = mask_strategy(text, [e])
    assert out == "Card **************** end"


def test_mask_with_visible_tail() -> None:
    text = "Card 4111111111111111 end"
    e = _entity("CREDIT_CARD", 5, 21, "4111111111111111")
    out = mask_strategy(text, [e], visible_tail=4)
    assert out == "Card ************1111 end"


def test_redact_drops_entity_entirely() -> None:
    text = "before SECRET after"
    e = _entity("US_SSN", 7, 13, "SECRET")
    assert redact_strategy(text, [e]) == "before  after"


def test_no_entities_returns_text_unchanged() -> None:
    text = "Just normal text"
    assert placeholder_strategy(text, []) == text


def test_overlapping_spans_dedupe_to_outer() -> None:
    text = "abc.def@x.com extra"
    # An inner overlapping span should be dropped in favor of the outer one
    inner = _entity("PERSON", 4, 7, "def")
    outer = _entity("EMAIL_ADDRESS", 0, 13, "abc.def@x.com")
    out = placeholder_strategy(text, [outer, inner])
    assert out == "[EMAIL_ADDRESS] extra"


def test_resolve_strategy_by_name() -> None:
    assert resolve_strategy("placeholder") is placeholder_strategy
    assert resolve_strategy("hash") is hash_strategy
    assert resolve_strategy("mask") is mask_strategy
    assert resolve_strategy("redact") is redact_strategy


def test_resolve_strategy_passes_through_callable() -> None:
    def my_strategy(text: str, entities: list[DetectedEntity]) -> str:
        return text.upper()

    assert resolve_strategy(my_strategy) is my_strategy


def test_resolve_strategy_rejects_unknown_name() -> None:
    with pytest.raises(ValueError, match="Unknown strategy"):
        resolve_strategy("badname")


@pytest.mark.parametrize("name", ["placeholder", "hash", "mask", "redact"])
def test_no_builtin_strategy_leaks_the_raw_span(name: str) -> None:
    """The core redaction-strategy contract: whatever the output shape, the
    original sensitive substring must never appear in it.
    """
    raw = "4111111111111111"
    text = f"card {raw} on file"
    e = _entity("CREDIT_CARD", 5, 5 + len(raw), raw)
    out = resolve_strategy(name)(text, [e])
    assert raw not in out
