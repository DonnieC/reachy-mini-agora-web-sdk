import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from reachy_mini_agora_web_sdk.web_session_service import WebSessionService


class WebSessionServiceTests(unittest.TestCase):
    def test_session_uses_selected_config_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "agent_config_image.json").write_text(
                json.dumps(
                    {
                        "name": "image-agent",
                        "properties": {
                            "agent_rtc_uid": "1000",
                            "llm": {"input_modalities": ["text", "image"]},
                        },
                    }
                ),
                encoding="utf-8",
            )
            env = {
                "AGORA_AGENT_CONFIG_MODE": "image",
                "AGORA_APP_ID": "app-id",
                "AGORA_Reachy_mini_USER_ID": "12345",
            }
            with patch.dict(os.environ, env, clear=True):
                payload = WebSessionService(app_root=root).get_session_payload()

        self.assertEqual(payload["agentConfigMode"], "image")
        self.assertEqual(payload["agentConfigFile"], "agent_config_image.json")
        self.assertEqual(payload["agentName"], "image-agent")

    def test_start_reloads_dotenv_and_selected_config(self) -> None:
        class FakeAgentManager:
            config_file = ""

            def __init__(self, app_id: str, api_key: str, api_secret: str, config_file: str) -> None:
                del app_id, api_key, api_secret
                FakeAgentManager.config_file = config_file
                self.agent_id = "runtime-agent"

            def start_agent_from_config(self, channel_name: str, user_uid: int, token: str = "") -> bool:
                del channel_name, user_uid, token
                return True

            def stop_running_agents(self, channel_name: str) -> bool:
                del channel_name
                return True

            def is_agent_running(self) -> bool:
                return True

            def stop_agent(self) -> bool:
                return True

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env").write_text(
                "\n".join(
                    [
                        "AGORA_AGENT_CONFIG_MODE=image",
                        "AGORA_APP_ID=app-id",
                        "AGORA_API_KEY=api-key",
                        "AGORA_API_SECRET=api-secret",
                        "AGORA_CHANNEL_NAME=updated-channel",
                        "AGORA_Reachy_mini_USER_ID=12345",
                    ]
                ),
                encoding="utf-8",
            )
            (root / "agent_config_image.json").write_text(
                json.dumps({"properties": {"agent_rtc_uid": "1000"}}),
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"AGORA_AGENT_CONFIG_MODE": "one_key"}, clear=True), patch(
                "reachy_mini_agora_web_sdk.web_session_service.AgentManager", FakeAgentManager
            ):
                result = WebSessionService(app_root=root).start_agent()

        self.assertTrue(result["started"])
        self.assertEqual(Path(FakeAgentManager.config_file).name, "agent_config_image.json")

    def test_stop_agent_keeps_service_ready_for_restart(self) -> None:
        class FakeAgentManager:
            agent_id = "runtime-agent"

            def is_agent_running(self) -> bool:
                return True

            def stop_agent(self) -> bool:
                return True

        service = WebSessionService()
        service._agent_started = True
        service._agent_manager = FakeAgentManager()  # type: ignore[assignment]

        result = service.stop_agent()

        self.assertTrue(result["stopped"])
        self.assertEqual(result["runtimeAgentId"], "runtime-agent")
        self.assertFalse(service._agent_started)
        self.assertIsNone(service._agent_manager)

    def test_start_stops_existing_agents_before_starting_fresh_agent(self) -> None:
        events: list[str] = []

        class ExistingManager:
            agent_id = "old-agent"

            def is_agent_running(self) -> bool:
                return True

            def stop_agent(self) -> bool:
                events.append("stop-local")
                return True

        class NewManager:
            agent_id = "new-agent"

            def __init__(self, app_id: str, api_key: str, api_secret: str, config_file: str) -> None:
                del app_id, api_key, api_secret, config_file

            def stop_running_agents(self, channel_name: str) -> bool:
                events.append(f"stop-remote:{channel_name}")
                return True

            def start_agent_from_config(self, channel_name: str, user_uid: int, token: str = "") -> bool:
                del channel_name, user_uid, token
                events.append("start-new")
                return True

            def is_agent_running(self) -> bool:
                return True

            def stop_agent(self) -> bool:
                return True

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env").write_text(
                "\n".join(
                    [
                        "AGORA_AGENT_CONFIG_MODE=one_key",
                        "AGORA_APP_ID=app-id",
                        "AGORA_API_KEY=api-key",
                        "AGORA_API_SECRET=api-secret",
                        "AGORA_CHANNEL_NAME=channel",
                        "AGORA_Reachy_mini_USER_ID=12345",
                    ]
                ),
                encoding="utf-8",
            )
            (root / "agent_config_one_key.json").write_text(
                json.dumps({"properties": {"agent_rtc_uid": "1000"}}),
                encoding="utf-8",
            )
            service = WebSessionService(app_root=root)
            service._agent_started = True
            service._agent_manager = ExistingManager()  # type: ignore[assignment]
            with patch.dict(os.environ, {}, clear=True), patch(
                "reachy_mini_agora_web_sdk.web_session_service.AgentManager", NewManager
            ):
                result = service.start_agent()

        self.assertTrue(result["started"])
        self.assertEqual(result["runtimeAgentId"], "new-agent")
        self.assertEqual(events, ["stop-local", "stop-remote:channel", "start-new"])

    def test_speak_delegates_to_running_agent(self) -> None:
        manager = Mock()
        manager.is_agent_running.return_value = True
        manager.speak.return_value = True
        service = WebSessionService()
        service._agent_started = True
        service._agent_manager = manager

        spoken = service.speak("Welcome")

        self.assertTrue(spoken)
        manager.speak.assert_called_once_with("Welcome", priority="APPEND", interruptable=False)

    def test_speak_returns_false_without_running_agent(self) -> None:
        service = WebSessionService()

        self.assertFalse(service.speak("Welcome"))


if __name__ == "__main__":
    unittest.main()
