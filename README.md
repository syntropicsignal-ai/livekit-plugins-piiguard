# piiguard

PII redaction plugin for [LiveKit Agents](https://github.com/livekit/agents). Detects sensitive entities in chat transcripts and audio call history, replaces them with safe placeholders (or hashes / masks), and emits a redacted transcript at end-of-call so your compliance store never sees raw PII.

```python
async with install(session, on_redacted_transcript=archive_to_s3) as guard:
    await session.start(agent=agent, room=ctx.room)
```

Detection runs locally by default — zero-dependency regex with Luhn / IBAN mod-97 / SSN validation. No data leaves your process. Plug in Microsoft Presidio for stronger NER on names and organizations when you need it.

## Install

```bash
pip install livekit-plugins-piiguard
# Optional Presidio backend for named-entity recognition
pip install "livekit-plugins-piiguard[presidio]"
python -m spacy download en_core_web_lg
```

## Usage

### One-line install (end-of-call redacted transcript)

```python
from livekit import agents
from livekit.plugins.piiguard import install


async def entrypoint(ctx: agents.JobContext):
    await ctx.connect()
    session = agents.AgentSession(...)

    async def _archive(transcript):
        # transcript.to_text() contains zero raw PII, and the whole object
        # is safe to serialize: json.dumps(dataclasses.asdict(transcript)).
        # transcript.entity_counts shows what was redacted.
        await s3.put_object(
            Bucket="call-archive",
            Key=f"calls/{ctx.room.name}.json",
            Body=transcript.to_text(),
        )

    async with install(session, on_redacted_transcript=_archive) as guard:
        # The guard is also available inside the agent if you want to redact
        # tool-call inputs or log messages mid-call. Define tools with
        # @function_tool and pass them into the Agent:
        @agents.function_tool
        async def lookup_user(query: str) -> str:
            scrubbed = (await guard.redact_text(query)).redacted
            logger.info("user lookup: %s", scrubbed)
            return "..."

        agent = agents.Agent(instructions="...", tools=[lookup_user])
        await session.start(agent=agent, room=ctx.room)
        await session.generate_reply(instructions="Greet the caller.")
```

When the session ends, `_archive` receives a `RedactedTranscript` containing every chat-context message with PII swapped for `[EMAIL_ADDRESS]`, `[PHONE_NUMBER]`, `[US_SSN]`, etc.

### Low-level redactor (no LiveKit involved)

```python
from livekit.plugins.piiguard import Redactor

r = Redactor(strategy="placeholder")
result = await r.redact("Hi, my email is jane@example.com and SSN 123-45-6789.")

print(result.redacted)
# "Hi, my email is [EMAIL_ADDRESS] and SSN [US_SSN]."

print(result.summary())
# {"EMAIL_ADDRESS": 1, "US_SSN": 1}
```

## What gets detected (default regex backend)

| Group | Entities |
|---|---|
| `pii` | `EMAIL_ADDRESS`, `PHONE_NUMBER`, `US_SSN`, `US_ZIP_CODE`, `DATE_OF_BIRTH` |
| `pci` | `CREDIT_CARD` (Luhn-validated), `IBAN` (mod-97-validated) |
| `network` | `IP_ADDRESS`, `URL`, `MAC_ADDRESS` |
| `secrets` | `AWS_ACCESS_KEY`, `GITHUB_TOKEN`, `JWT` |
| Other | `BITCOIN_ADDRESS` |

Filter by group or specific type:

```python
from livekit.plugins.piiguard import RegexPIIDetector, Redactor

# Only redact things in the "pci" group (credit cards, IBANs)
r = Redactor(detector=RegexPIIDetector(entity_types=["pci"]))
```

## Replacement strategies

| Strategy | Output | Use case |
|---|---|---|
| `placeholder` (default) | `[EMAIL_ADDRESS]` | Preserves conversational context for LLM review and human QA |
| `hash` | `#EMAIL_ADDRESS_a1b2c3d4` | Deterministic — same input → same hash, useful for linkage analysis without storing raw values |
| `mask` | `**************1111` | Fixed-width replacement; supports `visible_tail=4` for card-last-4 patterns |
| `redact` | (empty string) | Drop the entity entirely |

Custom strategies are just callables:

```python
def my_strategy(text, entities):
    # ... transform text using entities ...
    return new_text


r = Redactor(strategy=my_strategy)
```

## Presidio backend (better names / orgs)

The regex backend is fast and zero-deps but doesn't catch free-form names or organizations. For stronger recall on those, swap in Microsoft Presidio:

```python
from livekit.plugins.piiguard import Redactor
from livekit.plugins.piiguard.detectors.presidio import PresidioPIIDetector

r = Redactor(detector=PresidioPIIDetector(score_threshold=0.6))
```

Presidio costs ~300 MB resident and ~10-50 ms per call. The default regex detector stays the right choice for streaming / per-turn redaction; Presidio is the right choice for end-of-call archive runs.

## In-flight redaction (preview)

The default mode redacts at end-of-call. If you need PII never to reach your LLM provider, redact each user turn before the LLM sees it by overriding `on_user_turn_completed` on your `Agent` (this is an `Agent` hook, not an event):

```python
from livekit.agents import Agent, llm


class RedactingAgent(Agent):
    def __init__(self, guard, **kwargs):
        super().__init__(**kwargs)
        self._guard = guard

    async def on_user_turn_completed(
        self, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage
    ) -> None:
        result = await self._guard.redact_text(new_message.text_content or "")
        new_message.content = [result.redacted]


async with install(session, end_of_call=False) as guard:
    agent = RedactingAgent(guard, instructions="...")
    await session.start(agent=agent, room=ctx.room)
```

This pattern stops PII from being sent to third-party LLM APIs. The full per-turn integration helper is on the roadmap; for now this `Agent` subclass is the recommended pattern.

## What this plugin is and isn't

**Is:** a transcript-level PII redactor. Detects sensitive entities, swaps them for safe placeholders, emits a redacted version of the conversation suitable for storage and downstream pipelines.

**Isn't:** an audio-level redactor (no beep-out in the recording itself), a full HIPAA compliance product, a substitute for retention controls. For "zero data ever stored" use cases, configure your STT/LLM provider for zero-retention and use this plugin on the still-in-process transcript before logging.

The market context: ElevenLabs Conversational AI has built-in conversation history redaction (enterprise only), AssemblyAI offers PII redaction as a STT feature, Retell AI bundles PII redaction into their platform. LiveKit Agents has no first-party plugin for this — piiguard fills that gap.

## How it integrates

`piiguard` follows the same architectural shape as `voiceguard` (its sibling plugin for synthetic-voice detection): pluggable detectors, pluggable strategies, a high-level facade, a `Plugin` subclass that registers with `livekit.agents.Plugin.registered_plugins`, and an `install()` async-context-manager that handles wiring.

```
session messages ──► PIIDetector ──► entities (offsets + types)
                                      │
                                      ▼
                                  Strategy
                                      │
                                      ▼
                                  redacted text
                                      │
                                      ▼
                              RedactedTranscript ──► your callback
```

## License

Apache-2.0 — see [`LICENSE`](LICENSE).

Chosen deliberately. piiguard is a plugin **meant to be embedded** in
proprietary and commercial LiveKit agents, so a copyleft license (GPL/AGPL)
would block exactly the adoption it exists for. Apache-2.0 over MIT for the
explicit patent grant — appropriate for a security/compliance component.
Third-party dependency licenses are enumerated in
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md); piiguard bundles no
third-party code, models, or datasets.
