import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from reachy_mini_agora_web_sdk.agent_config import resolve_agent_config
from reachy_mini_agora_web_sdk.agent_manager import AgentManager


class AgentConfigTests(unittest.TestCase):
    def test_config_mode_defaults_to_one_key(self) -> None:
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, {}, clear=True
        ):
            selection = resolve_agent_config(Path(directory))

        self.assertEqual(selection.mode, "one_key")
        self.assertEqual(selection.path.name, "agent_config_one_key.json")

    def test_config_mode_selects_image(self) -> None:
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, {"AGORA_AGENT_CONFIG_MODE": "image"}, clear=True
        ):
            selection = resolve_agent_config(Path(directory))

        self.assertEqual(selection.mode, "image")
        self.assertEqual(selection.path.name, "agent_config_image.json")

    def test_config_mode_rejects_unknown_value(self) -> None:
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, {"AGORA_AGENT_CONFIG_MODE": "other"}, clear=True
        ):
            with self.assertRaisesRegex(ValueError, "one_key, image"):
                resolve_agent_config(Path(directory))

    def test_agent_manager_expands_environment_placeholders(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "agent.json"
            config_path.write_text(
                json.dumps(
                    {
                        "properties": {
                            "llm": {
                                "api_key": "${AGORA_LLM_KEY}",
                                "params": {"conversation_id": "${conversationName}"},
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"AGORA_LLM_KEY": "test-secret"}, clear=True):
                manager = AgentManager("app", "api", "secret", str(config_path))

        self.assertEqual(
            manager.agent_config,
            {
                "properties": {
                    "llm": {
                        "api_key": "test-secret",
                        "params": {"conversation_id": "${conversationName}"},
                    }
                }
            },
        )

    def test_agent_manager_rejects_missing_environment_placeholder(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "agent.json"
            config_path.write_text(
                json.dumps(
                    {"properties": {"tts": {"params": {"key": "${AGORA_TTS_KEY}"}}}}
                ),
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=True), self.assertLogs(
                "reachy_mini_agora_web_sdk.agent_manager", level="ERROR"
            ) as logs:
                manager = AgentManager("app", "api", "secret", str(config_path))

        self.assertIsNone(manager.agent_config)
        self.assertIn("AGORA_TTS_KEY", "\n".join(logs.output))


if __name__ == "__main__":
    unittest.main()
