import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import requests

from reachy_mini_agora_web_sdk.checkin_service import CheckinService
from reachy_mini_agora_web_sdk.checkin_store import CheckinStore


class CheckinServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.store = CheckinStore(Path(self.temporary_directory.name) / "checkins.sqlite3")
        self.luma = Mock()
        self.luma.get_guest.return_value = {
            "guest": {
                "name": "Maya Chen",
                "email": "maya@example.com",
                "registration_status": "approved",
                "ticket_key": "must-not-be-stored",
            },
            "request_pk": "must-not-be-stored",
        }
        self.speaker = AsyncMock(return_value=True)
        self.service = CheckinService(self.luma, self.store, self.speaker)
        self.qr = "https://luma.com/check-in/evt-123?pk=g-secret"

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    async def test_success_records_guest_and_speaks_name(self) -> None:
        result = await self.service.check_in(self.qr)

        self.assertEqual(result.status, "checked_in")
        self.assertIsNotNone(result.record)
        assert result.record is not None
        self.assertEqual(result.record.guest_name, "Maya Chen")
        self.assertNotIn("g-secret", str(result.record))
        self.assertNotIn("must-not-be-stored", str(result.record))
        self.speaker.assert_awaited_once_with("Welcome, Maya Chen. You're checked in.")

    async def test_duplicate_does_not_add_row(self) -> None:
        first = await self.service.check_in(self.qr)
        second = await self.service.check_in(self.qr)

        self.assertEqual(first.status, "checked_in")
        self.assertEqual(second.status, "already_checked_in")
        self.assertEqual(len(self.store.list_checkins()), 1)
        self.assertEqual(
            self.speaker.await_args_list[-1].args[0],
            "Welcome back, Maya Chen. You're already checked in.",
        )

    async def test_invalid_qr_never_calls_luma_or_store(self) -> None:
        result = await self.service.check_in("https://example.com/not-luma")

        self.assertEqual(result.status, "invalid_qr")
        self.luma.get_guest.assert_not_called()
        self.assertEqual(self.store.list_checkins(), [])

    async def test_missing_guest_name_creates_no_record(self) -> None:
        self.luma.get_guest.return_value = {"guest": {"email": "maya@example.com"}}

        result = await self.service.check_in(self.qr)

        self.assertEqual(result.status, "guest_not_found")
        self.assertEqual(self.store.list_checkins(), [])

    async def test_lookup_timeout_creates_no_record(self) -> None:
        self.luma.get_guest.side_effect = requests.Timeout("slow")

        result = await self.service.check_in(self.qr)

        self.assertEqual(result.status, "lookup_unavailable")
        self.assertEqual(self.store.list_checkins(), [])

    async def test_speech_failure_preserves_record(self) -> None:
        self.speaker.return_value = False

        result = await self.service.check_in(self.qr)

        self.assertEqual(result.status, "agent_unavailable")
        self.assertEqual(len(self.store.list_checkins()), 1)


if __name__ == "__main__":
    unittest.main()
