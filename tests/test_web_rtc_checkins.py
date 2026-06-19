import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from reachy_mini_agora_web_sdk.checkin_service import CheckinService
from reachy_mini_agora_web_sdk.checkin_store import CheckinStore
from reachy_mini_agora_web_sdk.web_rtc_server import create_web_rtc_app


class FakeSessionService:
    def shutdown(self) -> None:
        pass


class WebRtcCheckinRouteTests(unittest.TestCase):
    def test_create_list_and_export_checkin(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            luma = Mock()
            luma.get_guest.return_value = {
                "guest": {
                    "name": "Maya Chen",
                    "email": "maya@example.com",
                    "ticket_key": "private-ticket",
                }
            }
            store = CheckinStore(Path(directory) / "checkins.sqlite3")
            service = CheckinService(luma, store, AsyncMock(return_value=True))
            app = create_web_rtc_app(
                session_service=FakeSessionService(),  # type: ignore[arg-type]
                checkin_service=service,
            )

            with TestClient(app) as client:
                response = client.post(
                    "/api/checkins",
                    json={"qr_value": "https://luma.com/check-in/evt-123?pk=g-secret"},
                )
                records = client.get("/api/checkins")
                export = client.get("/api/checkins/export.xlsx")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "checked_in")
        public_record = records.json()["checkins"][0]
        self.assertEqual(public_record["guestName"], "Maya Chen")
        self.assertNotIn("lumaResponse", public_record)
        self.assertNotIn("guestDetails", public_record)
        self.assertTrue(
            export.headers["content-type"].startswith(
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
        )
        workbook = load_workbook(filename=__import__("io").BytesIO(export.content))
        self.assertEqual(workbook["Check-ins"]["B2"].value, "Maya Chen")


if __name__ == "__main__":
    unittest.main()
