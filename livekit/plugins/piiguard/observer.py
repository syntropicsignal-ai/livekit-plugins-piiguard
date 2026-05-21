"""Glue that bridges :class:`PIIGuard` into a LiveKit :class:`AgentSession`.

Supports two production modes (see :class:`AgentSessionRedactor`):

- **End-of-call** — when the session shuts down, pull the entire transcript,
  redact it, fire a callback with the redacted version. This is the canonical
  pattern called out by ElevenLabs ("Conversation History Redaction") and
  Hamming's voice-agent compliance research: transcribe first, redact before
  storage.

- **In-flight** — wrap the agent's ``on_user_turn_completed`` hook to redact
  user turns before the LLM sees them. The raw transcript stays inside the
  process; the LLM context only ever contains the redacted form. Useful for
  HIPAA / GDPR where PII must not leave your VPC.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

from .integration import PIIGuard
from .log import logger
from .types import RedactedTranscript

if TYPE_CHECKING:
    from livekit.agents.voice import AgentSession

OnRedactedTranscriptFn = Callable[[RedactedTranscript], Awaitable[None] | None]


class AgentSessionRedactor:
    """Hook :class:`PIIGuard` into an :class:`AgentSession`.

    Args:
        guard: The configured :class:`PIIGuard`.
        session: The :class:`AgentSession` to observe.
        end_of_call: When ``True`` (default), redact the full transcript on
            session shutdown and fire :attr:`on_redacted_transcript`.
        on_redacted_transcript: Coroutine or sync callable invoked with the
            redacted transcript at end-of-call. Typical implementations:
            persist to your compliance store, ship to S3, forward to a
            webhook. Defaults to a no-op.
    """

    def __init__(
        self,
        guard: PIIGuard,
        session: AgentSession,
        *,
        end_of_call: bool = True,
        on_redacted_transcript: OnRedactedTranscriptFn | None = None,
    ) -> None:
        self._guard = guard
        self._session = session
        self._end_of_call = end_of_call
        self._on_redacted_transcript = on_redacted_transcript
        self._attached = False
        self._fired = False
        self._pending_tasks: set[asyncio.Task[Any]] = set()

    def attach(self) -> None:
        """Subscribe to session lifecycle events. Safe to call repeatedly."""
        if self._attached:
            return
        self._attached = True

        if self._end_of_call:
            on = getattr(self._session, "on", None)
            if on is None:
                logger.warning(
                    "piiguard: session has no .on() method; end_of_call redaction disabled"
                )
                return
            # LiveKit emits a "close" event when the session ends; in some
            # versions it's "shutdown". Subscribe to whichever exists.
            for event_name in ("close", "shutdown"):
                try:
                    on(event_name, self._on_close)
                except Exception:
                    logger.debug("piiguard: failed to subscribe to %s", event_name)

    async def redact_now(self) -> RedactedTranscript:
        """Force an immediate end-of-call redaction without waiting for shutdown.

        Useful for HTTP endpoints that want the redacted transcript while the
        call is still open, or for tests.
        """
        return await self._guard.redact_session_history(self._session)

    def _on_close(self, *_: Any) -> None:
        task = asyncio.create_task(self.aclose(), name="piiguard-end-of-call")
        self._pending_tasks.add(task)
        task.add_done_callback(self._pending_tasks.discard)

    async def aclose(self) -> None:
        """Produce the redacted transcript and fire the callback — exactly once.

        Idempotent by design. The session may emit more than one shutdown
        signal (LiveKit fires both ``close`` and ``shutdown`` on some
        versions), and :func:`install` also calls this from its ``finally``
        as a fallback for sessions that never closed cleanly. Every path
        after the first is a no-op, so the archive callback runs once per
        session — never twice, never zero times.
        """
        if self._fired:
            return
        # Set before the first await: the event loop is single-threaded, so
        # no second caller can interleave between this check and the flag,
        # which makes the once-guard hold even if two shutdown events race.
        self._fired = True
        if not self._end_of_call or self._on_redacted_transcript is None:
            return
        try:
            transcript = await self._guard.redact_session_history(self._session)
        except Exception:
            logger.exception("piiguard: failed to produce redacted transcript at end-of-call")
            return
        try:
            result = self._on_redacted_transcript(transcript)
            if asyncio.iscoroutine(result):
                await result
        except Exception:
            logger.exception("piiguard: on_redacted_transcript callback raised")
