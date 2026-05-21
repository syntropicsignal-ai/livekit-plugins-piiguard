# Contributing

## Local setup

```bash
git clone https://github.com/syntropicsignal-ai/piiguard.git
cd piiguard
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,presidio]"
```

## Run checks

```bash
pytest tests/ -v
ruff check .
ruff format --check .
mypy livekit/plugins/piiguard
```

CI runs the same three on Python 3.10 / 3.11 / 3.12.

## What kinds of PRs land

- New `PIIDetector` implementations — wrap GLiNER, scrubadub, an internal model, a cloud DLP API. Include tests against the detector's response shape (mocked, not against the live service).
- Additional regex patterns in `detectors/regex.py` — must include a validator where false-positives are likely (e.g. checksum, format, range).
- New replacement strategies in `strategies.py`.
- LiveKit SDK compatibility shims when `AgentSession.history` shape changes upstream.

## Out of scope (probably)

- Audio-level redaction (beep-out at timestamps). Belongs in a sibling project that operates on the audio track, not the transcript.
- Reversible / deanon flows. Useful in some workflows but adds key-management surface area we'd rather not own in v0.x.

## Notes for new patterns

Don't ship patterns without a validator. False-positive redactions destroy transcripts and erode trust in the plugin. Test new patterns against both positive and negative examples.

Never commit real PII to the test suite — use synthetic data (test card numbers from card brands, IANA reserved addresses, etc.).
