# Luma Local Check-In Design

## Goal

Add a Luma QR check-in workflow that does not require Luma Plus. The always-running Agora ConvoAI agent listens for a guest's check-in request, triggers a bounded QR-scanning session using the Reachy Mini camera feed, and welcomes a successfully verified guest by name.

The application records check-ins locally and can export them as an Excel workbook. It does not update Luma's official check-in state.

## Scope

### Included

- Agent-triggered QR check-in after a spoken check-in request.
- Deterministic QR decoding in the browser.
- Guest lookup through Luma's public guest endpoint.
- Persistent local SQLite records.
- Duplicate-ticket prevention.
- Spoken success and failure responses through the active ConvoAI agent.
- A focused check-in view based on the approved kiosk layout.
- Downloadable `.xlsx` export of check-in records.

### Excluded

- Updating check-in status in Luma.
- Luma Plus or authenticated Luma API integration.
- Manual guest-name entry when lookup fails.
- Reading QR contents directly from the vision model's generated text.
- Cloud database, multi-device synchronization, or user authentication.

## Architecture

The browser owns the Reachy camera track in the current WebRTC runtime. The Python motion bridge has no camera frame buffer. QR decoding therefore stays in the browser, while validation, persistence, and Agora REST calls stay in FastAPI.

1. The browser publishes the Reachy Mini camera and microphone to the RTC channel.
2. The image-enabled ConvoAI configuration continuously supplies camera images to the vision-capable LLM.
3. The guest asks Reachy to check in using a clear phrase such as "check in" or its equivalent in the active conversation language.
4. ConvoAI recognizes that intent and invokes `_publish_message` with a local `check_in_luma` action. Camera images alone never trigger check-in.
5. The browser receives the action over the Agora data stream and opens a 10-second scanning window. It samples current local video frames until it decodes one QR code or the window expires.
6. The browser sends the decoded QR value to a FastAPI check-in endpoint.
7. FastAPI validates the URL shape, extracts the Luma guest or ticket key, and calls Luma's public guest lookup endpoint.
8. A successful lookup is inserted into SQLite in one transaction. A unique ticket fingerprint makes the operation idempotent.
9. FastAPI uses the active runtime agent ID to request a short spoken result from Agora's agent `speak` API.
10. The focused check-in view displays success, duplicate, or failure status and refreshes its recent-record list.

The LLM decides when to initiate the workflow from conversational intent. It does not initiate check-in solely because a QR code is visible, provide the decoded ticket value, validate guests, or write records.

## Components

### ConvoAI Prompt and Action

The image-mode prompt gains one action:

```json
{"action_type":"check_in_luma"}
```

The agent should call it only after the user clearly requests check-in. Merely seeing a QR code or ticket is insufficient. The agent should ask the guest to hold the Luma QR code in front of Reachy's camera, then call the action without guessing QR contents or announcing success before validation. The backend-generated `speak` request delivers the final guest-specific message because the existing `_publish_message` bridge does not return local tool results to the LLM.

### Browser QR Coordinator

The browser coordinator listens for `check_in_luma`, prevents overlapping scans, and attempts to decode a QR from successive Reachy video frames for up to 10 seconds. It stops immediately after decoding one QR. It uses the browser `BarcodeDetector` API for QR decoding. Unsupported-browser and scan-timeout outcomes are explicit failures and create no record.

The coordinator posts only the decoded QR string to the backend. It never sends Agora or Luma credentials to the browser.

### Check-In Service

The FastAPI service:

- Accepts a decoded QR value.
- Allows only the documented Luma check-in URL structure.
- Extracts and normalizes the event and guest/ticket identifiers.
- Calls `GET https://public-api.luma.com/v1/event/get-guest?id={key}` with a bounded timeout.
- Requires a successful response with usable guest identity data.
- Computes a SHA-256 ticket fingerprint before persistence; the raw ticket key is not stored.
- Inserts the record or returns an already-checked-in result.
- Requests an appropriate spoken response from the currently running Agora agent.

### SQLite Store

The database is created automatically at `data/checkins.sqlite3`. The `data/` directory is excluded from Git, and schema migrations run during service initialization.

The `checkins` table contains:

| Column | Purpose |
| --- | --- |
| `id` | Integer primary key |
| `ticket_fingerprint` | Unique SHA-256 fingerprint used for duplicate prevention |
| `event_id` | Luma event identifier when available |
| `guest_name` | Display name returned by Luma |
| `guest_email` | Email when returned by Luma |
| `guest_details_json` | Normalized non-secret guest details used by the application |
| `luma_response_json` | Redacted lookup response retained only for local debugging |
| `checked_in_at` | UTC ISO-8601 check-in timestamp |

The unique constraint on `ticket_fingerprint` is the source of truth for duplicate detection. Concurrent requests for the same ticket cannot create two records.

### Focused Check-In View

The approved layout adds a dedicated Check-In tab alongside the existing conversation controls. It contains:

- The Reachy camera preview and QR target area.
- Current state: ready, scanning, validating, success, duplicate, or failure.
- The latest successful guest and timestamp.
- A compact recent-check-ins table.
- An Export Excel button.

The UI does not claim that Luma's official attendance state was changed. Successful records are labeled as locally checked in.

### Excel Export

`GET /api/checkins/export.xlsx` generates a workbook from SQLite and returns it as an attachment. The workbook contains one sheet named `Check-ins`, ordered from oldest to newest, with:

- Local check-in ID
- Guest name
- Guest email when available
- Event ID when available
- Check-in time
- Ticket fingerprint

The export excludes `luma_response_json` and `guest_details_json`.

## API Surface

### `POST /api/checkins`

Request:

```json
{"qr_value":"https://luma.com/check-in/event-id?pk=ticket-key"}
```

Response outcomes use a stable `status` field:

- `checked_in`: record created and welcome requested.
- `already_checked_in`: existing record returned, no insert performed.
- `invalid_qr`: value is not an accepted Luma check-in URL.
- `guest_not_found`: Luma did not return a usable guest.
- `lookup_unavailable`: public lookup failed or timed out.
- `agent_unavailable`: record was created, but no active agent could speak. This outcome must not roll back the check-in.

### `GET /api/checkins`

Returns recent local records for the focused check-in view. Raw Luma responses are never returned.

### `GET /api/checkins/export.xlsx`

Returns the Excel workbook without exposing raw Luma responses.

## Spoken Behavior

- Success: welcome the verified guest by name and confirm local check-in.
- Duplicate: tell the guest they are already checked in; do not create another record.
- Invalid or unreadable QR: ask the guest to hold the Luma QR steady and try again.
- Lookup failure: say the ticket could not be verified and ask the guest to try again.

Messages are concise and follow the existing language policy. Guest and ticket values are treated as untrusted input and are never interpolated into protocol fields or prompts beyond the normalized display name used for speech.

## Error and Privacy Rules

- Any failure before the SQLite insert creates no record.
- A failure to speak after a successful insert does not remove the record.
- The raw ticket key is never logged, stored, displayed, or exported. Lookup responses are recursively redacted before debugging data is persisted.
- Logs may contain the ticket fingerprint and internal record ID.
- Luma requests use explicit connect/read timeouts and do not retry automatically during one scan.
- The browser applies a short cooldown after each action to prevent repeated speech transcripts from creating a scan loop.
- The backend remains authoritative for duplicate detection even if multiple browser actions arrive.

## Testing

### Backend

- Accept valid documented Luma QR formats and reject unrelated URLs.
- Mock successful, missing, malformed, and timed-out Luma responses.
- Verify successful insertion and field normalization.
- Verify duplicate and concurrent duplicate requests produce one row.
- Verify raw ticket keys never appear in stored rows, API responses, exports, or logs.
- Verify agent speech failure preserves the successful record.
- Verify Excel headers, ordering, values, and excluded raw fields.

### Frontend

- Mock `BarcodeDetector` success, no-code, and unsupported-browser states.
- Verify the scanner retries across frames for at most 10 seconds and stops after the first decoded QR.
- Verify one agent action creates at most one in-flight scan.
- Verify each backend outcome maps to the correct focused-view state.
- Verify the export control requests the workbook endpoint.

### Integrated Demo

- Start the image-mode ConvoAI agent and show a valid Luma QR to Reachy without speaking; confirm no check-in starts.
- Ask Reachy to check in, then show the QR during the scanning window.
- Confirm the LLM emits the action, the browser decodes a frame, one SQLite row appears, and Reachy welcomes the guest.
- Present the same QR again and confirm no second row is added.
- Export the workbook and confirm the visible record matches SQLite without raw Luma response data.

## Acceptance Criteria

- A spoken check-in request followed by a valid Luma ticket can be checked in without Luma Plus.
- Showing a QR code without a spoken check-in request never starts the workflow.
- The check-in is persisted across application restarts.
- Duplicate tickets never create duplicate rows.
- Reachy speaks a guest-specific welcome after successful validation.
- Invalid or unverified tickets create no records.
- The user can download an `.xlsx` file containing the local check-in list.
- The workbook excludes raw Luma API responses.
- No workflow attempts to modify Luma's official check-in status.
