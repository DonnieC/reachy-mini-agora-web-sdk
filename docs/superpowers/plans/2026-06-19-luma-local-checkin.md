# Luma Local Check-In Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a spoken-request-triggered Luma QR check-in flow that validates guests through Luma's public endpoint, records unique check-ins in SQLite, welcomes guests through the active Agora agent, and exports records as Excel.

**Architecture:** ConvoAI emits a `check_in_luma` `_publish_message` action only after a spoken check-in request. The browser owns the Reachy camera track, so it scans frames for up to 10 seconds and posts the decoded Luma URL to FastAPI. Focused Python modules parse and look up Luma tickets, persist idempotent records in SQLite, generate `.xlsx` exports, and invoke Agora's active-agent `speak` endpoint.

**Tech Stack:** Python 3.10+, FastAPI, SQLite (`sqlite3`), Requests, OpenPyXL, Agora Web SDK 4.24, browser `BarcodeDetector`, Node built-in test runner, unittest/pytest.

---

## File Structure

- Create `src/reachy_mini_agora_web_sdk/luma_client.py`: strict Luma QR parsing and public guest lookup.
- Create `src/reachy_mini_agora_web_sdk/checkin_store.py`: SQLite schema, insert, duplicate lookup, and listing.
- Create `src/reachy_mini_agora_web_sdk/checkin_service.py`: check-in orchestration, guest normalization, redaction, statuses, and speech messages.
- Create `src/reachy_mini_agora_web_sdk/checkin_export.py`: `.xlsx` workbook generation from normalized records.
- Create `static/web_rtc/qr_checkin.mjs`: action extraction and bounded QR scanning with dependency-injected browser APIs.
- Create `tests/test_luma_client.py`, `tests/test_checkin_store.py`, `tests/test_checkin_service.py`, `tests/test_checkin_export.py`, and `tests/test_qr_checkin.mjs`.
- Modify `src/reachy_mini_agora_web_sdk/agent_manager.py`: add the Agora `speak` REST call.
- Modify `src/reachy_mini_agora_web_sdk/web_session_service.py`: expose safe speech through the active runtime agent.
- Modify `src/reachy_mini_agora_web_sdk/web_rtc_server.py`: initialize check-in dependencies and expose list/create/export endpoints.
- Modify `static/web_rtc/app.js`: intercept the agent action, run QR scanning, call check-in APIs, and render states.
- Modify `static/web_rtc/index.html` and `static/web_rtc/styles.css`: add the focused Check-In tab, status, recent table, and Excel export.
- Modify `prompt.txt`: require explicit spoken check-in intent and define the new action.
- Modify `pyproject.toml`: add OpenPyXL and HTTPX test dependencies.
- Modify `.gitignore`: exclude `data/` and visual-companion artifacts.

### Task 1: Parse Luma QR Codes and Persist Unique Check-Ins

**Files:**
- Create: `src/reachy_mini_agora_web_sdk/luma_client.py`
- Create: `src/reachy_mini_agora_web_sdk/checkin_store.py`
- Create: `tests/test_luma_client.py`
- Create: `tests/test_checkin_store.py`
- Modify: `.gitignore`

- [ ] **Step 1: Write failing Luma parser and client tests**

```python
# tests/test_luma_client.py
import unittest
from unittest.mock import Mock

from reachy_mini_agora_web_sdk.luma_client import LumaClient, parse_luma_qr


class LumaClientTests(unittest.TestCase):
    def test_parse_documented_guest_key_url(self) -> None:
        parsed = parse_luma_qr("https://luma.com/check-in/evt-123?pk=g-abc123")
        self.assertEqual(parsed.event_id, "evt-123")
        self.assertEqual(parsed.key, "g-abc123")

    def test_rejects_non_luma_and_missing_key_urls(self) -> None:
        for value in ("https://example.com/check-in/evt?pk=x", "https://luma.com/check-in/evt"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_luma_qr(value)

    def test_lookup_sends_event_and_key_without_api_credentials(self) -> None:
        response = Mock(status_code=200)
        response.raise_for_status.return_value = None
        response.json.return_value = {"guest": {"name": "Maya Chen"}}
        session = Mock()
        session.get.return_value = response

        result = LumaClient(session=session).get_guest("evt-123", "g-abc123")

        self.assertEqual(result["guest"]["name"], "Maya Chen")
        session.get.assert_called_once_with(
            "https://public-api.luma.com/v1/events/guests/get",
            params={"event_id": "evt-123", "id": "g-abc123"},
            timeout=(3.0, 7.0),
        )
```

- [ ] **Step 2: Run parser tests and verify they fail**

Run: `uv run pytest tests/test_luma_client.py -v`

Expected: FAIL with `ModuleNotFoundError: reachy_mini_agora_web_sdk.luma_client`.

- [ ] **Step 3: Implement strict parsing and public lookup**

```python
# src/reachy_mini_agora_web_sdk/luma_client.py
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse
from typing import Any

import requests


@dataclass(frozen=True)
class LumaQr:
    event_id: str
    key: str


def parse_luma_qr(value: str) -> LumaQr:
    parsed = urlparse(str(value).strip())
    parts = [part for part in parsed.path.split("/") if part]
    query = parse_qs(parsed.query)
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
    endpoint = "https://public-api.luma.com/v1/events/guests/get"

    def __init__(self, session: requests.Session | None = None) -> None:
        self._session = session or requests.Session()

    def get_guest(self, event_id: str, key: str) -> dict[str, Any]:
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
```

- [ ] **Step 4: Run parser tests and verify they pass**

Run: `uv run pytest tests/test_luma_client.py -v`

Expected: 3 tests PASS.

- [ ] **Step 5: Write failing SQLite store tests**

```python
# tests/test_checkin_store.py
import tempfile
import unittest
from pathlib import Path

from reachy_mini_agora_web_sdk.checkin_store import CheckinRecord, CheckinStore


class CheckinStoreTests(unittest.TestCase):
    def test_insert_persists_and_duplicate_returns_existing_row(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = CheckinStore(Path(directory) / "checkins.sqlite3")
            record = CheckinRecord(
                ticket_fingerprint="abc",
                event_id="evt-123",
                guest_name="Maya Chen",
                guest_email="maya@example.com",
                guest_details={"registration_status": "approved"},
                luma_response={"guest": {"name": "Maya Chen"}},
                checked_in_at="2026-06-19T02:00:00Z",
            )
            first, created = store.insert(record)
            second, duplicate_created = store.insert(record)
            self.assertTrue(created)
            self.assertFalse(duplicate_created)
            self.assertEqual(first.id, second.id)
            self.assertEqual(len(store.list_checkins()), 1)
```

- [ ] **Step 6: Run store tests and verify they fail**

Run: `uv run pytest tests/test_checkin_store.py -v`

Expected: FAIL with `ModuleNotFoundError: reachy_mini_agora_web_sdk.checkin_store`.

- [ ] **Step 7: Implement the SQLite store and Git exclusions**

Implement immutable `CheckinRecord` and `StoredCheckin` dataclasses. `CheckinStore.__init__` creates the parent directory and a `checkins` table with `ticket_fingerprint TEXT NOT NULL UNIQUE`; `insert()` runs `INSERT OR IGNORE` in one connection and returns the inserted or existing row; `list_checkins(limit=None)` orders by `checked_in_at ASC, id ASC`. Serialize JSON with `ensure_ascii=False` and deserialize on reads.

Add these exact ignore entries:

```gitignore
# Local check-in data and design companion
data/
.superpowers/
```

- [ ] **Step 8: Run store tests and the focused backend tests**

Run: `uv run pytest tests/test_luma_client.py tests/test_checkin_store.py -v`

Expected: all tests PASS.

- [ ] **Step 9: Commit Task 1**

```bash
git add .gitignore src/reachy_mini_agora_web_sdk/luma_client.py src/reachy_mini_agora_web_sdk/checkin_store.py tests/test_luma_client.py tests/test_checkin_store.py
git commit -m "Add Luma lookup and local check-in storage"
```

### Task 2: Orchestrate Check-In Results and Generate Excel

**Files:**
- Create: `src/reachy_mini_agora_web_sdk/checkin_service.py`
- Create: `src/reachy_mini_agora_web_sdk/checkin_export.py`
- Create: `tests/test_checkin_service.py`
- Create: `tests/test_checkin_export.py`
- Modify: `pyproject.toml`

- [ ] **Step 1: Add dependencies and write failing service tests**

Add `"openpyxl>=3.1.5"` to project dependencies and `"httpx>=0.27.0"` to the dev dependency group.

Test these concrete outcomes using mocked `LumaClient`, temporary `CheckinStore`, and `AsyncMock` speech callback:

```python
async def test_success_records_guest_and_speaks_name():
    result = await service.check_in("https://luma.com/check-in/evt-123?pk=g-secret")
    assert result.status == "checked_in"
    assert result.record.guest_name == "Maya Chen"
    speaker.assert_awaited_once_with("Welcome, Maya Chen. You're checked in.")

async def test_duplicate_does_not_add_row_and_speaks_duplicate_message():
    first = await service.check_in(qr)
    second = await service.check_in(qr)
    assert first.status == "checked_in"
    assert second.status == "already_checked_in"
    assert len(store.list_checkins()) == 1

async def test_invalid_qr_never_calls_luma_or_store():
    result = await service.check_in("https://example.com/not-luma")
    assert result.status == "invalid_qr"
    luma.get_guest.assert_not_called()

async def test_speech_failure_preserves_record():
    speaker.side_effect = RuntimeError("agent unavailable")
    result = await service.check_in(qr)
    assert result.status == "agent_unavailable"
    assert len(store.list_checkins()) == 1
```

- [ ] **Step 2: Run service tests and verify they fail**

Run: `uv run pytest tests/test_checkin_service.py -v`

Expected: FAIL because `CheckinService` does not exist.

- [ ] **Step 3: Implement check-in orchestration**

Implement these concrete public contracts, with private helpers for guest normalization, recursive redaction, and UTC timestamp generation:

```python
@dataclass(frozen=True)
class CheckinResult:
    status: str
    message: str
    record: StoredCheckin | None = None


class CheckinService:
    def __init__(self, client: LumaClient, store: CheckinStore, speaker: Callable[[str], Awaitable[bool]]) -> None:
        self._client = client
        self._store = store
        self._speaker = speaker

    async def check_in(self, qr_value: str) -> CheckinResult:
        """Validate one QR, insert it exactly once, and announce the result."""

    def list_checkins(self, limit: int | None = None) -> list[StoredCheckin]:
        return self._store.list_checkins(limit=limit)
```

Normalization must accept a top-level guest object or a payload nested under `guest`; require a non-empty `name`, accept optional `email`, retain other normalized details, recursively replace values for keys containing `key`, `token`, `pk`, or `secret` with `"***REDACTED***"`, and never include the raw QR or ticket key in results or logs. Map `requests.Timeout`/`requests.RequestException` to `lookup_unavailable`, missing guest identity to `guest_not_found`, and speech exceptions after insertion to `agent_unavailable`.

- [ ] **Step 4: Run service tests and verify they pass**

Run: `uv run pytest tests/test_checkin_service.py -v`

Expected: all service tests PASS.

- [ ] **Step 5: Write the failing Excel export test**

```python
def test_export_contains_public_columns_and_excludes_debug_json(tmp_path):
    store = seeded_store(tmp_path)
    workbook_bytes = build_checkins_workbook(store.list_checkins())
    workbook = load_workbook(BytesIO(workbook_bytes))
    sheet = workbook["Check-ins"]
    assert [cell.value for cell in sheet[1]] == [
        "Check-in ID", "Guest name", "Guest email", "Event ID", "Check-in time", "Ticket fingerprint"
    ]
    assert [cell.value for cell in sheet[2]][1:4] == ["Maya Chen", "maya@example.com", "evt-123"]
    assert "luma_response_json" not in [cell.value for cell in sheet[1]]
```

- [ ] **Step 6: Implement workbook generation**

Create a workbook with one `Check-ins` sheet, bold/frozen headers, autofilter, readable column widths, UTC timestamps, and one row per record ordered as supplied. Return bytes through `BytesIO`; do not write a temporary file.

- [ ] **Step 7: Run Task 2 tests**

Run: `uv run pytest tests/test_checkin_service.py tests/test_checkin_export.py -v`

Expected: all tests PASS.

- [ ] **Step 8: Commit Task 2**

```bash
git add pyproject.toml src/reachy_mini_agora_web_sdk/checkin_service.py src/reachy_mini_agora_web_sdk/checkin_export.py tests/test_checkin_service.py tests/test_checkin_export.py
git commit -m "Add check-in workflow and Excel export"
```

### Task 3: Add Agora Speech and FastAPI Check-In Routes

**Files:**
- Modify: `src/reachy_mini_agora_web_sdk/agent_manager.py`
- Modify: `src/reachy_mini_agora_web_sdk/web_session_service.py`
- Modify: `src/reachy_mini_agora_web_sdk/web_rtc_server.py`
- Modify: `tests/test_agent_config.py`
- Modify: `tests/test_web_session_service.py`
- Create: `tests/test_web_rtc_checkins.py`

- [ ] **Step 1: Write failing Agora speech tests**

```python
def test_speak_posts_to_active_agent(self) -> None:
    response = Mock(status_code=200)
    manager = AgentManager("app", "api", "secret", str(config_path))
    manager.agent_id = "agent-123"
    with patch("reachy_mini_agora_web_sdk.agent_manager.requests.post", return_value=response) as post:
        self.assertTrue(manager.speak("Welcome, Maya Chen. You're checked in."))
    post.assert_called_once_with(
        "https://api.agora.io/api/conversational-ai-agent/v2/projects/app/agents/agent-123/speak",
        headers={"Authorization": manager._get_auth_header(), "Content-Type": "application/json"},
        json={"text": "Welcome, Maya Chen. You're checked in.", "priority": "APPEND", "interruptable": False},
        timeout=10,
    )
```

Add service tests proving `WebSessionService.speak()` returns `False` with no active manager and delegates to the active manager otherwise.

- [ ] **Step 2: Run focused speech tests and verify they fail**

Run: `uv run pytest tests/test_agent_config.py tests/test_web_session_service.py -v`

Expected: new speech tests FAIL because the methods are absent.

- [ ] **Step 3: Implement Agora speech methods**

Add `AgentManager.speak(text, priority="APPEND", interruptable=False) -> bool` using Agora's documented `/agents/{agent_id}/speak` endpoint. Accept only Agora's documented uppercase priorities `INTERRUPT`, `APPEND`, and `IGNORE`. Reject empty text or missing `agent_id`; return true for HTTP 200/204; log status without logging guest text. Add a lock-protected `WebSessionService.speak(text) -> bool` that delegates only while the current manager is active.

- [ ] **Step 4: Run speech tests and verify they pass**

Run: `uv run pytest tests/test_agent_config.py tests/test_web_session_service.py -v`

Expected: all tests PASS.

- [ ] **Step 5: Write failing FastAPI route tests**

Use `fastapi.testclient.TestClient` with injected temporary storage and fake check-in/session services. Cover:

```python
response = client.post("/api/checkins", json={"qr_value": valid_qr})
assert response.status_code == 200
assert response.json()["status"] == "checked_in"

records = client.get("/api/checkins").json()["checkins"]
assert records[0]["guestName"] == "Maya Chen"
assert "lumaResponse" not in records[0]

export = client.get("/api/checkins/export.xlsx")
assert export.status_code == 200
assert export.headers["content-type"].startswith(
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)
```

- [ ] **Step 6: Implement injected check-in dependencies and routes**

Change `create_web_rtc_app` to accept optional `app_root`, `session_service`, and `checkin_service`. Default construction uses `app_root / "data/checkins.sqlite3"`, `LumaClient`, and `WebSessionService.speak`. Add a `QrPayload` Pydantic model, a private `public_record()` serializer that exposes only `id`, `guestName`, `guestEmail`, `eventId`, `checkedInAt`, and `ticketFingerprint`, and these routes:

```python
@app.post("/api/checkins")
async def create_checkin(payload: QrPayload) -> dict[str, Any]:
    result = await checkins.check_in(payload.qr_value)
    return {
        "status": result.status,
        "message": result.message,
        "record": public_record(result.record) if result.record else None,
    }

@app.get("/api/checkins")
def list_checkins() -> dict[str, Any]:
    return {"checkins": [public_record(record) for record in checkins.list_checkins(limit=20)]}

@app.get("/api/checkins/export.xlsx")
def export_checkins() -> Response:
    content = build_checkins_workbook(checkins.list_checkins())
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="luma-checkins.xlsx"'},
    )
```

Return camelCase public fields only. Use `Content-Disposition: attachment; filename="luma-checkins.xlsx"`.

- [ ] **Step 7: Run route and regression tests**

Run: `uv run pytest tests/test_web_rtc_checkins.py tests/test_web_session_service.py tests/test_agent_config.py -v`

Expected: all tests PASS.

- [ ] **Step 8: Commit Task 3**

```bash
git add src/reachy_mini_agora_web_sdk/agent_manager.py src/reachy_mini_agora_web_sdk/web_session_service.py src/reachy_mini_agora_web_sdk/web_rtc_server.py tests/test_agent_config.py tests/test_web_session_service.py tests/test_web_rtc_checkins.py
git commit -m "Expose Luma check-in APIs and agent speech"
```

### Task 4: Trigger a Bounded Browser QR Scan from ConvoAI

**Files:**
- Create: `static/web_rtc/qr_checkin.mjs`
- Create: `tests/test_qr_checkin.mjs`
- Modify: `static/web_rtc/app.js`
- Modify: `prompt.txt`

- [ ] **Step 1: Write failing pure JavaScript tests**

```javascript
// tests/test_qr_checkin.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { extractActionPayload, scanQrFrames } from "../static/web_rtc/qr_checkin.mjs";

test("extracts nested ConvoAI check-in action", () => {
  assert.deepEqual(
    extractActionPayload({ object: "message.user", content: '{"action_type":"check_in_luma"}' }),
    { action_type: "check_in_luma" },
  );
});

test("scans until the first QR and stops", async () => {
  let calls = 0;
  const detector = { detect: async () => (++calls === 3 ? [{ rawValue: "https://luma.com/check-in/e?pk=g-x" }] : []) };
  const result = await scanQrFrames({ detector, frameSource: {}, timeoutMs: 1000, intervalMs: 0, sleep: async () => {} });
  assert.equal(result, "https://luma.com/check-in/e?pk=g-x");
  assert.equal(calls, 3);
});
```

Add tests for malformed nested content, unsupported detector, and timeout returning `null`.

- [ ] **Step 2: Run Node tests and verify they fail**

Run: `node --test tests/test_qr_checkin.mjs`

Expected: FAIL because `qr_checkin.mjs` does not exist.

- [ ] **Step 3: Implement pure action extraction and scanning helpers**

`extractActionPayload(value)` must unwrap `message.user.content` when it is JSON and return only object payloads. `scanQrFrames` must use an injected clock/sleep in tests, reject unsupported detectors with a typed error, call `detector.detect(frameSource)` every 150 ms in production, return the first non-empty `rawValue`, and return `null` after 10,000 ms.

- [ ] **Step 4: Run Node tests and verify they pass**

Run: `node --test tests/test_qr_checkin.mjs`

Expected: all tests PASS.

- [ ] **Step 5: Update the ConvoAI prompt**

Add this action and mandatory policy:

```text
7) Luma check-in
{"action_type":"check_in_luma"}

- Call this action only after the user explicitly asks to check in.
- A visible QR code without a spoken check-in request must never trigger this action.
- Ask the guest to hold the Luma QR code steady in front of Reachy's camera.
- Send the action once, then wait for the check-in system to announce the result.
- Never guess, transcribe, or speak the QR value.
```

- [ ] **Step 6: Connect the browser data stream to the scanner**

Import the module in `app.js`. In the stream-message callback, extract the action before generic forwarding. For `check_in_luma`, call a guarded `runLumaCheckin()` that obtains the `<video>` generated inside `#local-video`, constructs `new BarcodeDetector({formats: ["qr_code"]})`, scans for 10 seconds, posts `{qr_value: decoded}`, renders the result, and always releases the in-flight guard. Do not forward this action to `WebDatastreamProcessor`, which only handles robot motion actions.

- [ ] **Step 7: Run JavaScript and backend regressions**

Run: `node --test tests/test_qr_checkin.mjs && uv run pytest -q`

Expected: Node tests and all Python tests PASS.

- [ ] **Step 8: Commit Task 4**

```bash
git add static/web_rtc/qr_checkin.mjs static/web_rtc/app.js prompt.txt tests/test_qr_checkin.mjs
git commit -m "Trigger Luma QR scans from ConvoAI"
```

### Task 5: Build and Verify the Focused Check-In View

**Files:**
- Modify: `static/web_rtc/index.html`
- Modify: `static/web_rtc/styles.css`
- Modify: `static/web_rtc/app.js`
- Modify: `README.md`

- [ ] **Step 1: Add semantic tab and check-in markup**

Add two accessible tab buttons, `Conversation` and `Check-In`, with `aria-selected` and matching tab panels. Keep existing agent controls and metadata in Conversation. Put the existing `#local-video` inside Check-In with status elements `#checkin-state`, `#checkin-message`, `#last-checkin`, table body `#checkin-rows`, and an icon-plus-text `#export-checkins` command linked to `/api/checkins/export.xlsx`.

- [ ] **Step 2: Add focused kiosk styling**

Use a restrained neutral/green status palette, square camera target corners, cards at no more than 8 px radius, responsive table overflow, stable 4:3 camera dimensions, and a mobile breakpoint that stacks controls without text overlap. Preserve the existing operational look instead of adding marketing content.

- [ ] **Step 3: Implement view state and recent-record rendering**

Add `setCheckinState(state, message, record)`, `loadRecentCheckins()`, and tab selection. State labels are exactly `Ready`, `Scanning`, `Validating`, `Checked in locally`, `Already checked in`, and `Unable to verify`. Refresh recent rows after `checked_in` or `already_checked_in`; display at most 20 rows; use `textContent` for every guest-derived value.

- [ ] **Step 4: Document operation and privacy behavior**

Add a README section explaining: use `AGORA_AGENT_CONFIG_MODE=image`; start ConvoAI; say “check in”; hold the Luma QR steady; records live at `data/checkins.sqlite3`; Export Excel downloads local records; Luma's official check-in state is not modified; Luma Plus is not used by this flow.

- [ ] **Step 5: Run automated verification**

Run:

```bash
uv run ruff check src tests
uv run mypy src
uv run pytest -q
node --test tests/test_qr_checkin.mjs
```

Expected: all commands exit 0.

- [ ] **Step 6: Start the server and verify the UI in a browser**

Run: `uv run reachy-mini-agora-web-sdk-server`

Open the reported local URL. Verify desktop at 1440x900 and mobile at 390x844: both tabs work, camera area remains 4:3, no text overlaps, all six check-in states fit, recent table scrolls on mobile, and Excel export downloads an `.xlsx` file. In a browser with mocked API responses, verify valid, duplicate, invalid, lookup failure, and unavailable-agent rendering.

- [ ] **Step 7: Perform the real Reachy/Luma smoke test**

With image mode and the real robot connected:

1. Start ConvoAI and confirm showing a QR silently does not begin scanning.
2. Say “check in” and confirm the page enters `Scanning` for no longer than 10 seconds.
3. Present a valid Luma QR and confirm one SQLite row, one spoken welcome, and one recent-table row.
4. Repeat the same request and QR; confirm `Already checked in` and still one row.
5. Export Excel and verify the guest record exists without raw JSON or ticket key.

- [ ] **Step 8: Commit Task 5**

```bash
git add static/web_rtc/index.html static/web_rtc/styles.css static/web_rtc/app.js README.md
git commit -m "Add focused Luma check-in interface"
```

- [ ] **Step 9: Final repository check**

Run: `git status --short && git log -5 --oneline`

Expected: no unexpected tracked changes; recent commits correspond to Tasks 1-5. Local `data/` and `.superpowers/` artifacts are ignored.
