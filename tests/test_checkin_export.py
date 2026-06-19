import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

from reachy_mini_agora_web_sdk.checkin_export import build_checkins_workbook
from reachy_mini_agora_web_sdk.checkin_store import CheckinRecord, CheckinStore


class CheckinExportTests(unittest.TestCase):
    def test_export_contains_public_columns_and_excludes_debug_json(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = CheckinStore(Path(directory) / "checkins.sqlite3")
            store.insert(
                CheckinRecord(
                    ticket_fingerprint="abc123",
                    event_id="evt-123",
                    guest_name="Maya Chen",
                    guest_email="maya@example.com",
                    guest_details={"registration_status": "approved"},
                    luma_response={"internal": "debug"},
                    checked_in_at="2026-06-19T02:00:00Z",
                )
            )

            workbook_bytes = build_checkins_workbook(store.list_checkins())

        workbook = load_workbook(BytesIO(workbook_bytes))
        sheet = workbook["Check-ins"]
        headers = [cell.value for cell in sheet[1]]
        self.assertEqual(
            headers,
            [
                "Check-in ID",
                "Guest name",
                "Guest email",
                "Event ID",
                "Check-in time",
                "Ticket fingerprint",
            ],
        )
        self.assertEqual(
            [cell.value for cell in sheet[2]],
            [1, "Maya Chen", "maya@example.com", "evt-123", "2026-06-19T02:00:00Z", "abc123"],
        )
        self.assertNotIn("internal", headers)
        self.assertEqual(sheet.freeze_panes, "A2")


if __name__ == "__main__":
    unittest.main()
