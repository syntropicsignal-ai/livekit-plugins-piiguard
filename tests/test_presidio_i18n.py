"""Presidio backend must work for non-English, or fail loudly.

Presidio + spaCy are an optional, heavy extra and are not installed in CI,
so these tests exercise everything *except* a live spaCy model:

  - model-name resolution per language (and override);
  - NER-tagset -> Presidio-entity mapping (Polish NKJP), and the contract
    that every mapped Presidio entity actually resolves through the
    piiguard translation table (so persName ends up PERSON, not OTHER);
  - the fail-loud guard: a default English analyzer used for ``language="pl"``
    raises instead of silently detecting nothing — the silent-passthrough
    failure mode this backend explicitly refuses;
  - detect() end-to-end against an injected fake analyzer.
"""

from __future__ import annotations

import pytest

from livekit.plugins.piiguard.detectors.presidio import (
    _PRESIDIO_TO_PIIGUARD,
    PresidioPIIDetector,
    _resolve_ner_mapping,
    _resolve_spacy_model,
)

# --- model-name resolution --------------------------------------------------


def test_english_uses_web_model() -> None:
    assert _resolve_spacy_model("en", None) == "en_core_web_lg"


def test_known_non_english_uses_news_model() -> None:
    assert _resolve_spacy_model("pl", None) == "pl_core_news_lg"
    assert _resolve_spacy_model("de", None) == "de_core_news_lg"


def test_unknown_language_falls_back_to_news_convention() -> None:
    assert _resolve_spacy_model("sv", None) == "sv_core_news_lg"


def test_explicit_spacy_model_override_wins() -> None:
    assert _resolve_spacy_model("pl", "pl_core_news_sm") == "pl_core_news_sm"


# --- NER mapping ------------------------------------------------------------


def test_polish_nkjp_mapping_present() -> None:
    m = _resolve_ner_mapping("pl", None)
    assert m is not None
    # The exact NKJP labels pl_core_news_* emits, which Presidio's default
    # mapping does NOT cover — the silent-passthrough defect.
    assert m["persName"] == "PERSON"
    assert m["placeName"] == "LOCATION"
    assert m["geogName"] == "LOCATION"
    assert m["orgName"] == "ORGANIZATION"


def test_english_uses_presidio_default_mapping() -> None:
    assert _resolve_ner_mapping("en", None) is None


def test_mapping_override_wins() -> None:
    custom = {"FOO": "PERSON"}
    assert _resolve_ner_mapping("pl", custom) is custom


def test_mapped_presidio_entities_resolve_to_neutral_vocab() -> None:
    """The full chain must close: NKJP label -> Presidio entity ->
    piiguard neutral type. If a mapped Presidio entity were not in the
    translation table it would collapse to OTHER and silently fail to
    redact a name as PERSON."""
    mapping = _resolve_ner_mapping("pl", None)
    assert mapping is not None
    for presidio_entity in set(mapping.values()):
        assert presidio_entity in _PRESIDIO_TO_PIIGUARD, (
            f"{presidio_entity} not in _PRESIDIO_TO_PIIGUARD -> would become OTHER"
        )


# --- fail-loud guard --------------------------------------------------------


class _FakeResult:
    def __init__(self, entity_type: str, start: int, end: int, score: float) -> None:
        self.entity_type = entity_type
        self.start = start
        self.end = end
        self.score = score


class _FakeAnalyzer:
    def __init__(self, supported: list[str], results: list[_FakeResult]) -> None:
        self.supported_languages = supported
        self._results = results

    def analyze(self, text: str, language: str) -> list[_FakeResult]:
        return self._results


@pytest.mark.asyncio
async def test_english_only_analyzer_used_for_polish_fails_loudly() -> None:
    # A default (English) analyzer asked to work in Polish must raise,
    # not return [] silently.
    english_only = _FakeAnalyzer(supported=["en"], results=[])
    det = PresidioPIIDetector(language="pl", analyzer=english_only)
    with pytest.raises(RuntimeError, match="does not support language 'pl'"):
        await det.detect("Nazywam się Jan Kowalski")


@pytest.mark.asyncio
async def test_matching_analyzer_detects_and_maps_entities() -> None:
    analyzer = _FakeAnalyzer(
        supported=["pl"],
        results=[_FakeResult("PERSON", 12, 24, 0.99)],
    )
    det = PresidioPIIDetector(language="pl", analyzer=analyzer)
    out = await det.detect("Nazywam się Jan Kowalski")
    assert len(out) == 1
    assert out[0].entity_type == "PERSON"
    assert out[0].detector == "presidio"
    assert out[0].confidence == pytest.approx(0.99)


@pytest.mark.asyncio
async def test_score_threshold_filters_low_confidence() -> None:
    analyzer = _FakeAnalyzer(
        supported=["pl"],
        results=[_FakeResult("PERSON", 0, 3, 0.20)],
    )
    det = PresidioPIIDetector(language="pl", analyzer=analyzer, score_threshold=0.5)
    assert await det.detect("Jan") == []


@pytest.mark.asyncio
async def test_unknown_presidio_entity_collapses_to_other_not_leaks() -> None:
    analyzer = _FakeAnalyzer(
        supported=["pl"],
        results=[_FakeResult("SOME_VENDOR_LABEL", 0, 4, 0.9)],
    )
    det = PresidioPIIDetector(language="pl", analyzer=analyzer)
    out = await det.detect("xxxx")
    assert out[0].entity_type == "OTHER"


@pytest.mark.asyncio
async def test_empty_text_short_circuits_without_building_analyzer() -> None:
    # No analyzer injected and presidio not installed: empty input must not
    # try to build anything.
    det = PresidioPIIDetector(language="pl")
    assert await det.detect("") == []
