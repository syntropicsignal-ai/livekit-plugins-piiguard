# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] — initial release

### Added
- `PIIDetector` protocol with two implementations: `RegexPIIDetector` (zero deps, Luhn / IBAN mod-97 / SSN-area validation) and `PresidioPIIDetector` (optional, via `[presidio]` extra).
- 14 default entity types covering PII / PCI / network / secrets categories.
- `Redactor` orchestrator with four built-in strategies (placeholder, hash, mask, redact) and a callable interface for custom strategies.
- `PIIGuard` facade with `redact_text`, `redact_messages`, `redact_session_history`.
- `AgentSessionRedactor` observer that hooks the session shutdown event and produces a `RedactedTranscript`. The archive callback fires exactly once — idempotent across duplicate `close`/`shutdown` events and the `install()` fallback path, so a clean session close never double-archives.
- `install()` async context manager for one-line wiring.
- `RedactedTranscript` carries no raw PII even under full serialization (`dataclasses.asdict` / `json.dumps`): every entity's raw `text` is blanked by default. Opt back in with `keep_entity_text=True` for audit stores that may hold PII.
- `PIIGuardPlugin(livekit.agents.Plugin)` registered at import time.
- Test suite covering detector validation, strategies, observer lifecycle, facade — ~50 tests.
- GitHub Actions CI across Python 3.10 / 3.11 / 3.12 with ruff + mypy.
