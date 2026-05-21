# Third-Party Notices

`livekit-plugins-piiguard` is licensed under Apache-2.0 (see `LICENSE`). It
does **not bundle or redistribute** any third-party code, model, dataset, or
regex corpus. The regex detection pack is original work derived from public
format specifications (RFC 5322 email shape, the Luhn algorithm, the ISO 13616
IBAN mod-97 check, SSA SSN area rules) — no scraped or leaked PII corpus is
included.

The packages below are **dependencies installed separately by the user**, not
shipped inside this distribution. Each is listed with its license for
attribution; all are redistributable and compatible with Apache-2.0.

## Runtime dependency (required)

| Package | License | Notes |
|---|---|---|
| `livekit-agents` (>=1.0.0) | Apache-2.0 | The host framework this plugin extends. |

## Optional dependency — `piiguard[presidio]` extra

Installed only if the user opts into the Presidio detector backend.

| Package | License | Notes |
|---|---|---|
| `presidio-analyzer` (>=2.2) | MIT | Microsoft Presidio. User-installed via the extra. |
| `presidio-anonymizer` (>=2.2) | MIT | Microsoft Presidio. User-installed via the extra. |

## Optional model — downloaded by the user

| Asset | License | Notes |
|---|---|---|
| spaCy `en_core_web_lg` | MIT | Fetched by the user via `python -m spacy download en_core_web_lg`. Not bundled, not redistributed by piiguard. |

## Development-only tools (not part of the distributed package)

`hatchling` (MIT), `pytest` (MIT), `pytest-asyncio` (Apache-2.0), `ruff`
(MIT), `mypy` (MIT). Listed for completeness; none ship in the wheel or sdist.

## Redistributability

No dependency or asset above is non-redistributable. The required runtime
dependency is Apache-2.0; every optional component is MIT. Both are compatible
with this project's Apache-2.0 license, and none impose copyleft obligations on
applications that embed piiguard.
