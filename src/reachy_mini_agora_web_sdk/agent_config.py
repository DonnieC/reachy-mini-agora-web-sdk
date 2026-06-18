"""Resolve the active Agora Conversational AI agent configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


AGENT_CONFIG_FILES = {
    "one_key": "agent_config_one_key.json",
    "image": "agent_config_image.json",
}


@dataclass(frozen=True)
class AgentConfigSelection:
    """Selected agent configuration mode and file."""

    mode: str
    path: Path


def resolve_agent_config(app_root: Path) -> AgentConfigSelection:
    """Resolve an allowlisted config mode relative to the application root."""
    mode = os.getenv("AGORA_AGENT_CONFIG_MODE", "one_key").strip().lower() or "one_key"
    filename = AGENT_CONFIG_FILES.get(mode)
    if filename is None:
        allowed = ", ".join(AGENT_CONFIG_FILES)
        raise ValueError(f"Invalid AGORA_AGENT_CONFIG_MODE {mode!r}; expected one of: {allowed}")
    return AgentConfigSelection(mode=mode, path=app_root / filename)
