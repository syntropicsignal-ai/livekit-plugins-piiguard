"""One-line installer for the end-of-call redaction pattern."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from .detectors.base import PIIDetector
from .integration import PIIGuard
from .observer import AgentSessionRedactor, OnRedactedTranscriptFn
from .strategies import RedactionStrategy, StrategyName

if TYPE_CHECKING:
    from livekit.agents.voice import AgentSession


@asynccontextmanager
async def install(
    session: AgentSession,
    *,
    detector: PIIDetector | None = None,
    strategy: StrategyName | RedactionStrategy = "placeholder",
    entity_types: list[str] | None = None,
    min_confidence: float = 0.0,
    keep_entity_text: bool = False,
    on_redacted_transcript: OnRedactedTranscriptFn | None = None,
    end_of_call: bool = True,
) -> AsyncIterator[PIIGuard]:
    """Wire PIIGuard into a LiveKit agent session.

    Example::

        from livekit.plugins.piiguard import install

        async def entrypoint(ctx):
            await ctx.connect()
            session = AgentSession(...)

            async def _persist(transcript):
                # Your compliance store / S3 / webhook lives here
                await s3.put_object(
                    Bucket="call-archive",
                    Key=f"{call_id}.json",
                    Body=transcript.to_text(),
                )

            async with install(session, on_redacted_transcript=_persist) as guard:
                await session.start(agent=agent, room=ctx.room)
                # at session end the redacted transcript fires through _persist

    Returns the :class:`PIIGuard` so you can also redact ad-hoc text inside
    the agent's tool calls (``await guard.redact_text(...)``) before logging
    or returning data.
    """
    guard = PIIGuard(
        detector=detector,
        strategy=strategy,
        entity_types=entity_types,
        min_confidence=min_confidence,
        keep_entity_text=keep_entity_text,
    )
    observer = AgentSessionRedactor(
        guard,
        session,
        end_of_call=end_of_call,
        on_redacted_transcript=on_redacted_transcript,
    )
    observer.attach()
    try:
        yield guard
    finally:
        # Fallback for sessions that never emitted a clean close event (e.g.
        # crashed mid-call, or a test that never fired "close"). aclose() is
        # idempotent: if the close observer already fired, this is a no-op,
        # so the callback runs exactly once — never double-fires.
        await observer.aclose()
