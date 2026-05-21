"""End-of-call PII redaction with piiguard.

Runs a standard LiveKit voice agent. When the call ends, piiguard pulls the
full session history, redacts every message, and hands a clean transcript to
your callback. In this example we just print and write to local disk; in
production you'd persist to your compliance store / S3 / webhook.

Requirements:
    pip install livekit-plugins-piiguard
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from livekit.agents import AgentSession, JobContext, cli, inference

from livekit import agents
from livekit.plugins import silero
from livekit.plugins.piiguard import install
from livekit.plugins.piiguard.types import RedactedTranscript

logger = logging.getLogger("piiguard-example")


async def entrypoint(ctx: JobContext) -> None:
    await ctx.connect()

    session = AgentSession(
        vad=silero.VAD.load(),
        stt=inference.STT("deepgram/nova-3", language="multi"),
        llm=inference.LLM("openai/gpt-4.1-mini"),
        tts=inference.TTS(
            "cartesia/sonic-3",
            voice="9626c31c-bec5-4cca-baa8-f8ba9e84c8bc",
        ),
    )

    instructions = (
        "You are a customer-support agent. Help the caller. If they share "
        "an email, phone number, or other identifier, confirm verbally but "
        "don't repeat it back. Decline to discuss other customers' data."
    )

    async def archive(transcript: RedactedTranscript) -> None:
        # Persist the redacted transcript. Nothing here contains raw PII.
        out_dir = Path("call-archive")
        out_dir.mkdir(exist_ok=True)
        out_path = out_dir / f"{ctx.room.name}.json"
        out_path.write_text(
            json.dumps(
                {
                    "room": ctx.room.name,
                    "entity_counts": transcript.entity_counts,
                    "messages": [
                        {"role": m.role, "redacted": m.redacted} for m in transcript.messages
                    ],
                },
                indent=2,
            )
        )
        logger.info(
            "piiguard: archived %d messages, entity counts=%s",
            len(transcript.messages),
            transcript.entity_counts,
        )

    async with install(session, on_redacted_transcript=archive) as guard:
        # The guard is also useful mid-call — e.g. for sanitizing logs or
        # tool-call inputs before they leave the agent. Tools are passed
        # into the Agent constructor, not assigned afterwards.
        @agents.function_tool
        async def lookup_account(query: str) -> str:
            # Scrub PII from the log line, not from the actual lookup
            scrubbed = (await guard.redact_text(query)).redacted
            logger.info("account lookup: %s", scrubbed)
            return "Account found."  # placeholder

        agent = agents.Agent(instructions=instructions, tools=[lookup_account])

        await session.start(agent=agent, room=ctx.room)
        await session.generate_reply(
            instructions="Greet the caller and ask how you can help today.",
        )


if __name__ == "__main__":
    cli.run_app(agents.WorkerOptions(entrypoint_fnc=entrypoint))
