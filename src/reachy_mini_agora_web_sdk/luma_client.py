"""Luma QR parsing and public guest lookup."""

from __future__ import annotations
from typing import Any
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

import requests


@dataclass(frozen=True)
class LumaQr:
    """Identifiers encoded in a documented Luma check-in QR URL."""

    event_id: str
    key: str


def parse_luma_qr(value: str) -> LumaQr:
    """Parse a documented `https://luma.com/check-in/{event}?pk={key}` URL."""
    parsed = urlparse(str(value).strip())
    parts = [part for part in parsed.path.split("/") if part]
    query = parse_qs(parsed.query, keep_blank_values=True)

    if parsed.scheme != "https" or parsed.hostname not in {"luma.com", "www.luma.com"}:
        raise ValueError("QR is not a Luma URL")
    if len(parts) != 2 or parts[0] != "check-in":
        raise ValueError("QR is not a Luma check-in URL")

    event_id = parts[1].strip()
    key = str(query.get("pk", [""])[0]).strip()
    if not event_id or not key:
        raise ValueError("Luma QR is missing event or ticket key")
    return LumaQr(event_id=event_id, key=key)


class LumaClient:
    """Small client for Luma's public external check-in lookup endpoint."""

    endpoint = "https://public-api.luma.com/v1/events/guests/get"

    def __init__(self, session: requests.Session | None = None) -> None:
        """Initialize with an optional HTTP session for testing and reuse."""
        self._session = session or requests.Session()

    def get_guest(self, event_id: str, key: str) -> dict[str, Any]:
        """Return guest information for either a Luma guest key or ticket key."""
        response = self._session.get(
            self.endpoint,
            params={"event_id": event_id, "id": key},
            timeout=(3.0, 7.0),
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Luma guest response must be an object")
        return payload
