import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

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

    def test_stop_running_agents_stops_every_remote_agent(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "agent.json"
            config_path.write_text("{}", encoding="utf-8")
            manager = AgentManager("app", "api", "secret", str(config_path))
            manager._query_running_agent_ids = Mock(return_value=["agent-1", "agent-2"])  # type: ignore[method-assign]
            manager.stop_agent_by_id = Mock(return_value=True)  # type: ignore[method-assign]

            stopped = manager.stop_running_agents("channel-a")

        self.assertTrue(stopped)
        self.assertEqual(
            manager.stop_agent_by_id.call_args_list,
            [unittest.mock.call("agent-1"), unittest.mock.call("agent-2")],
        )

    def test_running_agent_query_filters_by_channel(self) -> None:
        response = Mock(status_code=200)
        response.json.return_value = {
            "agents": [
                {"agent_id": "same", "status": "running", "channel": "channel-a"},
                {"agent_id": "other", "status": "running", "channel": "channel-b"},
                {"agent_id": "unknown", "status": "running"},
            ]
        }
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "agent.json"
            config_path.write_text("{}", encoding="utf-8")
            manager = AgentManager("app", "api", "secret", str(config_path))
            with patch("reachy_mini_agora_web_sdk.agent_manager.requests.get", return_value=response):
                agent_ids = manager._query_running_agent_ids({}, channel_name="channel-a")

        self.assertEqual(agent_ids, ["same"])

    def test_speak_posts_append_message_to_active_agent(self) -> None:
        response = Mock(status_code=200)
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "agent.json"
            config_path.write_text("{}", encoding="utf-8")
            manager = AgentManager("app", "api", "secret", str(config_path))
            manager.agent_id = "agent-123"
            with patch("reachy_mini_agora_web_sdk.agent_manager.requests.post", return_value=response) as post:
                spoken = manager.speak("Welcome, Maya Chen. You're checked in.")

        self.assertTrue(spoken)
        post.assert_called_once_with(
            "https://api.agora.io/api/conversational-ai-agent/v2/projects/app/agents/agent-123/speak",
            headers={"Authorization": manager._get_auth_header(), "Content-Type": "application/json"},
            json={
                "text": "Welcome, Maya Chen. You're checked in.",
                "priority": "APPEND",
                "interruptable": False,
            },
            timeout=10,
        )

    def test_speak_rejects_invalid_priority_without_request(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "agent.json"
            config_path.write_text("{}", encoding="utf-8")
            manager = AgentManager("app", "api", "secret", str(config_path))
            manager.agent_id = "agent-123"
            with patch("reachy_mini_agora_web_sdk.agent_manager.requests.post") as post:
                spoken = manager.speak("Hello", priority="normal")

        self.assertFalse(spoken)
        post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
