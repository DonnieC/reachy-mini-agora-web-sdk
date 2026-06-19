"""Session/token/agent lifecycle service for web rtc server."""

from __future__ import annotations

import os
import json
import logging
import threading
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from dotenv import load_dotenv

from reachy_mini_agora_web_sdk.agent_config import AgentConfigSelection, resolve_agent_config
from reachy_mini_agora_web_sdk.agent_manager import AgentManager
from reachy_mini_agora_web_sdk.token_builder import TokenGenerator


logger = logging.getLogger(__name__)


def _env_bool(name: str, default: bool) -> bool:
    raw = str(os.getenv(name, "")).strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = str(os.getenv(name, "")).strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = str(os.getenv(name, "")).strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


class WebSessionService:
    """Build Agora session payload and own the agent lifecycle."""

    def __init__(self, app_root: Path | None = None) -> None:
        self._app_root = app_root or Path(__file__).resolve().parents[2]
        self._agent_start_lock = threading.Lock()
        self._agent_started = False
        self._agent_manager: AgentManager | None = None
        self._last_session: dict[str, Any] = {}

    def _resolve_agent_config(self) -> AgentConfigSelection:
        try:
            return resolve_agent_config(self._app_root)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    def _reload_environment(self) -> None:
        dotenv_path = self._app_root / ".env"
        if dotenv_path.exists():
            load_dotenv(dotenv_path=dotenv_path, override=True)

    def _resolve_agent_uid(self, agent_cfg: Path) -> int:
        try:
            data = agent_cfg.read_text(encoding="utf-8")
            payload = json.loads(data)
            props = payload.get("properties", {}) if isinstance(payload, dict) else {}
            uid = props.get("agent_rtc_uid")
            if uid is None:
                return 0
            return int(uid)
        except Exception:
            return 0

    def _resolve_agent_metadata(self, agent_cfg: Path) -> dict[str, str]:
        try:
            payload = json.loads(agent_cfg.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                return {}
            props = payload.get("properties", {})
            llm = props.get("llm", {}) if isinstance(props, dict) else {}
            params = llm.get("params", {}) if isinstance(llm, dict) else {}
            return {
                "agentName": str(payload.get("name", "") or ""),
                "preset": str(payload.get("preset", "") or ""),
                "agentRtcUid": str(props.get("agent_rtc_uid", "") or "") if isinstance(props, dict) else "",
                "configuredAgentId": str(params.get("agentId", "") or ""),
            }
        except Exception:
            return {}

    def get_session_payload(self) -> dict[str, Any]:
        agent_config = self._resolve_agent_config()
        app_id = str(os.getenv("AGORA_APP_ID", "")).strip()
        if not app_id:
            raise HTTPException(status_code=400, detail="AGORA_APP_ID is required")

        channel_name = str(os.getenv("AGORA_CHANNEL_NAME", "reachy_conversation")).strip() or "reachy_conversation"
        uid = _env_int("AGORA_Reachy_mini_USER_ID", 0)
        if uid <= 0:
            raise HTTPException(status_code=400, detail="AGORA_Reachy_mini_USER_ID is required")

        generator = TokenGenerator(
            app_id=app_id,
            app_certificate=str(os.getenv("AGORA_APP_CERTIFICATE", "")),
        )
        token = ""
        if generator.is_certificate_enabled():
            token = generator.generate_token_for_user(channel_name=channel_name, uid=uid, expire_time=3600)
        agent_token = ""
        if generator.is_certificate_enabled():
            agent_uid = self._resolve_agent_uid(agent_config.path)
            agent_token = generator.generate_token_for_agent(
                channel_name=channel_name,
                agent_uid=agent_uid,
                expire_time=3600,
            )

        keywords_raw = str(os.getenv("AGORA_REACHY_DEVICE_KEYWORDS", "Reachy,USB,Pollen"))
        device_keywords = [s.strip() for s in keywords_raw.split(",") if s.strip()]
        strict_reachy_devices = _env_bool("AGORA_STRICT_REACHY_DEVICES", True)
        playback_volume = _env_float("PLAYBACK_VOLUME", 1.0)
        playback_volume = min(max(playback_volume, 0.0), 1.0)

        payload = {
            "appId": app_id,
            "channel": channel_name,
            "uid": uid,
            "token": token,
            "agentToken": agent_token,
            "strictReachyDevices": strict_reachy_devices,
            "deviceKeywords": device_keywords,
            "playbackVolume": playback_volume,
            "agentConfigMode": agent_config.mode,
            "agentConfigFile": agent_config.path.name,
            **self._resolve_agent_metadata(agent_config.path),
        }
        self._last_session = payload
        return payload

    def start_agent(self) -> dict[str, Any]:
        """Reload configuration and start the agent."""
        with self._agent_start_lock:
            if self._agent_manager is not None and self._agent_manager.is_agent_running():
                logger.info("Stopping current local agent before fresh start...")
                if not self._agent_manager.stop_agent():
                    return {"ok": False, "started": False, "error": "existing agent stop failed"}
            self._agent_started = False
            self._agent_manager = None

            self._reload_environment()
            session = self.get_session_payload()
            app_id = str(session.get("appId", "")).strip()
            channel_name = str(session.get("channel", "")).strip()
            uid = int(session.get("uid", 0))
            agent_token = str(session.get("agentToken", ""))
            api_key = str(os.getenv("AGORA_API_KEY", "")).strip()
            api_secret = str(os.getenv("AGORA_API_SECRET", "")).strip()
            agent_cfg = self._resolve_agent_config().path

            if not api_key or not api_secret:
                return {"ok": False, "started": False, "error": "AGORA_API_KEY/AGORA_API_SECRET missing"}
            if not agent_cfg.exists():
                return {"ok": False, "started": False, "error": f"missing {agent_cfg}"}

            manager = AgentManager(
                app_id=app_id,
                api_key=api_key,
                api_secret=api_secret,
                config_file=str(agent_cfg),
            )
            if not manager.stop_running_agents(channel_name):
                return {"ok": False, "started": False, "error": "unable to stop running agents"}
            started = manager.start_agent_from_config(
                channel_name=channel_name,
                user_uid=uid,
                token=agent_token,
            )
            self._agent_started = bool(started)
            if self._agent_started:
                self._agent_manager = manager
                logger.info("Agent start succeeded (triggered after web join).")
                return {"ok": True, "started": True, "runtimeAgentId": manager.agent_id or ""}
            return {"ok": False, "started": False, "error": "agent start failed"}

    def stop_agent(self) -> dict[str, Any]:
        """Stop the agent without stopping the web server or Reachy daemon."""
        with self._agent_start_lock:
            manager = self._agent_manager
            runtime_agent_id = manager.agent_id if manager is not None else ""
            if manager is None or not manager.is_agent_running():
                self._agent_started = False
                self._agent_manager = None
                return {
                    "ok": True,
                    "stopped": False,
                    "reason": "not_running",
                    "runtimeAgentId": runtime_agent_id or "",
                }

            stopped = manager.stop_agent()
            if not stopped:
                return {
                    "ok": False,
                    "stopped": False,
                    "error": "agent stop failed",
                    "runtimeAgentId": runtime_agent_id or "",
                }

            self._agent_started = False
            self._agent_manager = None
            return {
                "ok": True,
                "stopped": True,
                "runtimeAgentId": runtime_agent_id or "",
            }

    def speak(self, text: str) -> bool:
        """Broadcast text through the currently running agent."""
        with self._agent_start_lock:
            manager = self._agent_manager
            if not self._agent_started or manager is None or not manager.is_agent_running():
                return False
            return manager.speak(text, priority="APPEND", interruptable=False)

    def shutdown(self) -> None:
        if self._agent_manager is not None and self._agent_manager.is_agent_running():
            logger.info("Stopping agent during web server shutdown...")
            result = self.stop_agent()
            if result.get("ok"):
                logger.info("Auto-started agent stopped successfully.")
            else:
                logger.warning("Failed to stop auto-started agent during shutdown.")
