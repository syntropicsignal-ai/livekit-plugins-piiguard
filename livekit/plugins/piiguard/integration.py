"""High-level :class:`PIIGuard` facade.

Thin convenience wrapper around :class:`Redactor` that exposes the methods
users actually call from agent code.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .detectors.base import PIIDetector
from .redactor import Redactor
from .strategies import RedactionStrategy, StrategyName
from .types import RedactedTranscript, RedactionResult


class PIIGuard:
    """User-facing entry point.

    Mostly delegates to :class:`Redactor`, with the addition of a
    LiveKit-aware helper (:meth:`redact_session_history`) that knows how to
    pull a transcript out of an :class:`AgentSession`.

    Args:
        detector: Optional :class:`PIIDetector`. Defaults to regex.
        strategy: Replacement strategy. ``"placeholder"`` / ``"hash"`` /
            ``"mask"`` / ``"redact"`` or a custom callable.
        entity_types: Optionally restrict redaction to these entity types.
        min_confidence: Drop entities below this confidence.
        keep_entity_text: Keep the raw matched substring on each entity in
            the redacted transcript. Defaults to ``False`` so the transcript
            is safe to serialize wholesale into a compliance store.
    """

    def __init__(
        self,
        detector: PIIDetector | None = None,
        *,
        strategy: StrategyName | RedactionStrategy = "placeholder",
        entity_types: list[str] | None = None,
        min_confidence: float = 0.0,
        keep_entity_text: bool = False,
    ) -> None:
        self._redactor = Redactor(
            detector=detector,
            strategy=strategy,
            entity_types=entity_types,
            min_confidence=min_confidence,
            keep_entity_text=keep_entity_text,
        )

    @property
    def redactor(self) -> Redactor:
        return self._redactor

    async def redact_text(self, text: str) -> RedactionResult:
        """Redact a single string."""
        return await self._redactor.redact(text)

    async def redact_messages(
        self, messages: Iterable[dict[str, Any]], *, content_key: str = "content"
    ) -> RedactedTranscript:
        """Redact a list of chat-style messages."""
        return await self._redactor.redact_messages(messages, content_key=content_key)

    async def redact_session_history(self, session: Any) -> RedactedTranscript:
        """Pull the full chat history off an ``AgentSession`` and redact it.

        Tries multiple known LiveKit-Agents APIs in order of preference so
        this keeps working across SDK versions:

        1. ``session.history.to_dict()["items"]`` (1.5.x)
        2. ``session.history`` if it's directly iterable
        3. ``session.current_agent.chat_ctx.items``
        4. ``session.current_agent.chat_ctx.messages()``
        """
        messages = _extract_messages_from_session(session)
        return await self._redactor.redact_messages(messages)


def _extract_messages_from_session(session: Any) -> list[dict[str, Any]]:
    history = getattr(session, "history", None)
    if history is not None:
        # Try the typed history representation
        to_dict = getattr(history, "to_dict", None)
        if callable(to_dict):
            data = to_dict()
            items = data.get("items") if isinstance(data, dict) else None
            if isinstance(items, list):
                return [_normalize_history_item(it) for it in items if isinstance(it, dict)]
        # Some versions expose .items directly
        items_attr = getattr(history, "items", None)
        if isinstance(items_attr, list):
            return [_normalize_history_item(it) for it in items_attr if isinstance(it, dict)]

    agent = getattr(session, "current_agent", None)
    if agent is not None:
        chat_ctx = getattr(agent, "chat_ctx", None)
        if chat_ctx is not None:
            items_attr = getattr(chat_ctx, "items", None)
            if isinstance(items_attr, list):
                return [_normalize_chat_item(it) for it in items_attr]
            messages_fn = getattr(chat_ctx, "messages", None)
            if callable(messages_fn):
                return [_normalize_chat_item(it) for it in messages_fn()]

    return []


def _normalize_history_item(item: dict[str, Any]) -> dict[str, Any]:
    role = item.get("role") or item.get("type") or "unknown"
    content = item.get("content") or item.get("text") or item.get("transcript") or ""
    if isinstance(content, list):
        content = " ".join(str(c) for c in content)
    return {
        "role": role,
        "content": content,
        **{k: v for k, v in item.items() if k not in {"role", "content"}},
    }


def _normalize_chat_item(item: Any) -> dict[str, Any]:
    if isinstance(item, dict):
        return _normalize_history_item(item)
    role = getattr(item, "role", "unknown")
    content = (
        getattr(item, "text_content", None)
        or getattr(item, "content", None)
        or getattr(item, "text", None)
        or ""
    )
    if isinstance(content, list):
        content = " ".join(str(c) for c in content)
    return {"role": role, "content": content}
