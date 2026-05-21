"""piiguard — PII redaction for LiveKit Agents.

See https://github.com/syntropicsignal-ai/piiguard for the full README.

Quick start::

    from livekit.plugins.piiguard import install

    async def entrypoint(ctx):
        await ctx.connect()
        session = AgentSession(...)

        async def _persist(transcript):
            await s3.put(f"calls/{call_id}.json", transcript.to_text())

        async with install(session, on_redacted_transcript=_persist) as guard:
            await session.start(agent=agent, room=ctx.room)
"""

from __future__ import annotations

from .detectors import PIIDetector, RegexPIIDetector
from .install import install
from .integration import PIIGuard
from .observer import AgentSessionRedactor
from .plugin import PIIGuardPlugin
from .redactor import Redactor
from .strategies import (
    RedactionStrategy,
    StrategyName,
    hash_strategy,
    mask_strategy,
    placeholder_strategy,
    redact_strategy,
    resolve_strategy,
)
from .types import (
    DetectedEntity,
    PIIEntityType,
    RedactedMessage,
    RedactedTranscript,
    RedactionResult,
)
from .version import __version__

__all__ = [
    "AgentSessionRedactor",
    "DetectedEntity",
    "PIIDetector",
    "PIIEntityType",
    "PIIGuard",
    "PIIGuardPlugin",
    "RedactedMessage",
    "RedactedTranscript",
    "RedactionResult",
    "RedactionStrategy",
    "Redactor",
    "RegexPIIDetector",
    "StrategyName",
    "__version__",
    "hash_strategy",
    "install",
    "mask_strategy",
    "placeholder_strategy",
    "redact_strategy",
    "resolve_strategy",
]
