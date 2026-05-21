"""Tests for the AgentSession observer + install() helper.

Uses an in-process fake AgentSession that exposes the ``.history.to_dict()``
shape live LiveKit 1.5.x uses, so the observer's extraction logic is
exercised end-to-end without spinning up a real session.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from livekit.plugins.piiguard import (
    AgentSessionRedactor,
    PIIGuard,
    install,
)


class _FakeHistory:
    def __init__(self, items: list[dict[str, Any]]) -> None:
        self._items = items

    def to_dict(self) -> dict[str, Any]:
        return {"items": self._items}


class _FakeSession:
    def __init__(self, items: list[dict[str, Any]] | None = None) -> None:
        self.history = _FakeHistory(items or [])
        self._handlers: dict[str, list[Any]] = {}

    def on(self, event: str, handler: Any) -> Any:
        self._handlers.setdefault(event, []).append(handler)
        return handler

    def fire(self, event: str, *args: Any, **kwargs: Any) -> None:
        for h in list(self._handlers.get(event, [])):
            h(*args, **kwargs)


@pytest.mark.asyncio
async def test_redact_session_history_pulls_messages_from_to_dict() -> None:
    session = _FakeSession(
        [
            {"role": "user", "content": "Hi, jane@example.com here"},
            {"role": "assistant", "content": "Got it, thanks!"},
        ]
    )
    guard = PIIGuard()
    transcript = await guard.redact_session_history(session)
    assert len(transcript.messages) == 2
    assert "[EMAIL_ADDRESS]" in transcript.messages[0].redacted
    assert transcript.entity_counts.get("EMAIL_ADDRESS") == 1


@pytest.mark.asyncio
async def test_observer_fires_callback_on_close() -> None:
    session = _FakeSession([{"role": "user", "content": "Call 415-555-1234 please"}])
    guard = PIIGuard()
    received: list[Any] = []

    async def on_redacted(t: Any) -> None:
        received.append(t)

    observer = AgentSessionRedactor(guard, session, on_redacted_transcript=on_redacted)  # type: ignore[arg-type]
    observer.attach()

    # Simulate session shutdown
    session.fire("close")
    # Give the background task time to complete
    await asyncio.sleep(0.05)

    assert len(received) == 1
    transcript = received[0]
    assert "[PHONE_NUMBER]" in transcript.messages[0].redacted


@pytest.mark.asyncio
async def test_observer_attach_is_idempotent() -> None:
    session = _FakeSession([{"role": "user", "content": "jane@example.com"}])
    guard = PIIGuard()
    received: list[Any] = []

    observer = AgentSessionRedactor(
        guard,
        session,  # type: ignore[arg-type]
        on_redacted_transcript=lambda t: received.append(t),
    )
    observer.attach()
    observer.attach()  # second call should not double-register

    session.fire("close")
    await asyncio.sleep(0.05)

    # Should fire exactly once even though attach was called twice
    assert len(received) == 1


@pytest.mark.asyncio
async def test_observer_fires_once_across_close_and_shutdown_events() -> None:
    """attach() subscribes to both 'close' and 'shutdown'; some LiveKit
    versions emit both. The archive callback must still fire exactly once.
    """
    session = _FakeSession([{"role": "user", "content": "ssn 123-45-6789"}])
    guard = PIIGuard()
    received: list[Any] = []

    observer = AgentSessionRedactor(
        guard,
        session,  # type: ignore[arg-type]
        on_redacted_transcript=lambda t: received.append(t),
    )
    observer.attach()

    session.fire("close")
    session.fire("shutdown")
    await asyncio.sleep(0.05)

    assert len(received) == 1


@pytest.mark.asyncio
async def test_install_fires_exactly_once_when_close_then_context_exit() -> None:
    """Regression: the close observer AND the install() finally both fired,
    so a clean session close produced two archive calls. Must be one.
    """
    session = _FakeSession([{"role": "user", "content": "email jane@example.com"}])
    received: list[Any] = []

    async def on_redacted(t: Any) -> None:
        received.append(t)

    async with install(session, on_redacted_transcript=on_redacted):  # type: ignore[arg-type]
        session.fire("close")  # real LiveKit emits this at shutdown
        await asyncio.sleep(0.05)
    # context exit runs install()'s finally fallback on top of the above
    await asyncio.sleep(0.05)

    assert len(received) == 1


@pytest.mark.asyncio
async def test_redact_now_works_without_close_event() -> None:
    session = _FakeSession([{"role": "user", "content": "Card 4111111111111111"}])
    guard = PIIGuard()
    observer = AgentSessionRedactor(guard, session)  # type: ignore[arg-type]
    transcript = await observer.redact_now()
    assert "[CREDIT_CARD]" in transcript.messages[0].redacted


@pytest.mark.asyncio
async def test_install_yields_guard_and_fires_callback_on_exit() -> None:
    session = _FakeSession([{"role": "user", "content": "Hi, my email is jane@example.com"}])
    received: list[Any] = []

    async def on_redacted(t: Any) -> None:
        received.append(t)

    async with install(session, on_redacted_transcript=on_redacted) as guard:  # type: ignore[arg-type]
        # User can also redact ad-hoc text inside the agent
        result = await guard.redact_text("Test 123-45-6789 here")
        assert "[US_SSN]" in result.redacted

    # On context-manager exit (best-effort), the callback fires with the
    # final redacted transcript
    assert len(received) == 1
    assert "[EMAIL_ADDRESS]" in received[0].messages[0].redacted


@pytest.mark.asyncio
async def test_install_respects_strategy_argument() -> None:
    session = _FakeSession([{"role": "user", "content": "Email a@b.com"}])
    captured: list[Any] = []

    async with install(
        session,  # type: ignore[arg-type]
        strategy="hash",
        on_redacted_transcript=lambda t: captured.append(t),
    ):
        pass

    assert "[EMAIL_ADDRESS]" not in captured[0].messages[0].redacted
    assert "#EMAIL_ADDRESS_" in captured[0].messages[0].redacted


@pytest.mark.asyncio
async def test_install_with_entity_types_only_redacts_those() -> None:
    session = _FakeSession([{"role": "user", "content": "Email a@b.com SSN 123-45-6789"}])
    captured: list[Any] = []

    async with install(
        session,  # type: ignore[arg-type]
        entity_types=["US_SSN"],
        on_redacted_transcript=lambda t: captured.append(t),
    ):
        pass

    redacted = captured[0].messages[0].redacted
    assert "a@b.com" in redacted  # email left alone
    assert "[US_SSN]" in redacted
