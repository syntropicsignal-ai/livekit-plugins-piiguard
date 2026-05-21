"""Importing piiguard self-registers it with livekit.agents.Plugin.

This side effect is an advertised, introspectable feature
(``Plugin.registered_plugins``); a regression that drops the registration
call would silently break it.
"""

from __future__ import annotations

from livekit.agents import Plugin

import livekit.plugins.piiguard  # noqa: F401  (import triggers registration)


def test_importing_piiguard_registers_the_plugin() -> None:
    assert "piiguard" in [p.title for p in Plugin.registered_plugins]
