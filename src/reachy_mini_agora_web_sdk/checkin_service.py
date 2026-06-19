"""Local Luma check-in orchestration."""

from __future__ import annotations
import hashlib
import logging
from typing import Any, Callable, Awaitable, cast
from datetime import UTC, datetime
from dataclasses import dataclass

import requests

from reachy_mini_agora_web_sdk.luma_client import LumaClient, parse_luma_qr
from reachy_mini_agora_web_sdk.checkin_store import CheckinStore, CheckinRecord, StoredCheckin


logger = logging.getLogger(__name__)
_REDACTED = "***REDACTED***"


@dataclass(frozen=True)
class CheckinResult:
    """Public result of one local check-in attempt."""

    status: str
    message: str
    record: StoredCheckin | None = None


def _redact(node: Any) -> Any:
    if isinstance(node, dict):
        result: dict[str, Any] = {}
        for key, value in node.items():
            lowered = str(key).lower()
            result[str(key)] = _REDACTED if any(secret in lowered for secret in ("key", "token", "pk", "secret")) else _redact(value)
        return result
    if isinstance(node, list):
        return [_redact(value) for value in node]
    return node


def _guest_from_payload(payload: dict[str, Any]) -> dict[str, Any] | None:
    nested = payload.get("guest")
    if isinstance(nested, dict):
        return nested
    data = payload.get("data")
    if isinstance(data, dict) and isinstance(data.get("guest"), dict):
        return cast(dict[str, Any], data["guest"])
    return payload


def _guest_name(guest: dict[str, Any]) -> str:
    for field in ("name", "guest_name", "display_name"):
        value = str(guest.get(field, "")).strip()
        if value:
            return value
    combined = " ".join(str(guest.get(field, "")).strip() for field in ("first_name", "last_name")).strip()
    return combined


class CheckinService:
    """Validate, persist, and announce local Luma check-ins."""

    def __init__(
        self,
        client: LumaClient,
        store: CheckinStore,
        speaker: Callable[[str], Awaitable[bool]],
    ) -> None:
        """Initialize the service with lookup, storage, and speech adapters."""
        self._client = client
        self._store = store
        self._speaker = speaker

    async def _speak(self, text: str) -> bool:
        try:
            return bool(await self._speaker(text))
        except Exception as error:
            logger.warning("Unable to announce local check-in result: %s", type(error).__name__)
            return False

    async def check_in(self, qr_value: str) -> CheckinResult:
        """Validate one QR, insert it exactly once, and announce the result."""
        try:
            parsed = parse_luma_qr(qr_value)
        except ValueError:
            message = "I couldn't read a valid Luma ticket. Please hold the QR code steady and try again."
            await self._speak(message)
            return CheckinResult(status="invalid_qr", message=message)

        try:
            payload = self._client.get_guest(parsed.event_id, parsed.key)
        except (requests.RequestException, ValueError):
            message = "I couldn't verify that ticket right now. Please try again."
            await self._speak(message)
            return CheckinResult(status="lookup_unavailable", message=message)

        guest = _guest_from_payload(payload)
        name = _guest_name(guest) if guest is not None else ""
        if guest is None or not name:
            message = "I couldn't find a guest for that ticket. Please try again."
            await self._speak(message)
            return CheckinResult(status="guest_not_found", message=message)

        email = str(guest.get("email", "")).strip()
        fingerprint = hashlib.sha256(f"{parsed.event_id}\0{parsed.key}".encode()).hexdigest()
        sanitized_guest = _redact(guest)
        sanitized_payload = _redact(payload)
        stored, created = self._store.insert(
            CheckinRecord(
                ticket_fingerprint=fingerprint,
                event_id=parsed.event_id,
                guest_name=name,
                guest_email=email,
                guest_details=sanitized_guest,
                luma_response=sanitized_payload,
                checked_in_at=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            )
        )

        if created:
            message = f"Welcome, {name}. You're checked in."
            announced = await self._speak(message)
            status = "checked_in" if announced else "agent_unavailable"
            return CheckinResult(status=status, message=message, record=stored)

        message = f"Welcome back, {name}. You're already checked in."
        await self._speak(message)
        return CheckinResult(status="already_checked_in", message=message, record=stored)

    def list_checkins(self, limit: int | None = None) -> list[StoredCheckin]:
        """List persisted local check-ins."""
        return self._store.list_checkins(limit=limit)
