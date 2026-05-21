"""Drift guards for the closed vocabularies.

The `Literal` aliases make a typo a static type error. These runtime checks
add the complementary backstop: the dispatch table and the type alias cannot
silently diverge, and the built-in detectors cannot emit a label outside the
neutral taxonomy. A reasonable change (adding a strategy, adding a regex
pattern with a mistyped entity type) breaks one of these.
"""

from __future__ import annotations

from typing import get_args

from livekit.plugins.piiguard import PIIEntityType, StrategyName
from livekit.plugins.piiguard.detectors.presidio import (
    _NEUTRAL_FALLBACK,
    _PRESIDIO_TO_PIIGUARD,
)
from livekit.plugins.piiguard.detectors.regex import _PATTERNS
from livekit.plugins.piiguard.strategies import STRATEGIES


def test_strategy_dispatch_table_matches_literal() -> None:
    assert set(STRATEGIES) == set(get_args(StrategyName))


def test_regex_patterns_only_emit_neutral_vocabulary() -> None:
    vocab = set(get_args(PIIEntityType))
    offenders = {p.entity_type for p in _PATTERNS} - vocab
    assert not offenders, f"regex pack emits non-neutral labels: {offenders}"


def test_presidio_adapter_translates_into_neutral_vocabulary() -> None:
    vocab = set(get_args(PIIEntityType))
    leaks = set(_PRESIDIO_TO_PIIGUARD.values()) - vocab
    assert not leaks, f"presidio map targets non-neutral labels: {leaks}"
    assert _NEUTRAL_FALLBACK in vocab
