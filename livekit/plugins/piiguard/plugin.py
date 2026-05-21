"""LiveKit :class:`Plugin` registration for piiguard."""

from __future__ import annotations

from livekit.agents import Plugin

from .log import logger
from .version import __version__


class PIIGuardPlugin(Plugin):
    """Marker for ``livekit.agents.Plugin.registered_plugins`` introspection."""

    def __init__(self) -> None:
        super().__init__(
            title="piiguard",
            version=__version__,
            package=__package__,
            logger=logger,
        )

    def download_files(self) -> None:
        """No bundled models — detectors are local-regex or optional Presidio."""
        return None


Plugin.register_plugin(PIIGuardPlugin())
