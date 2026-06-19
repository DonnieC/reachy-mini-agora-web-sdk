import tempfile
import unittest
from pathlib import Path

from reachy_mini_agora_web_sdk.checkin_store import CheckinRecord, CheckinStore


class CheckinStoreTests(unittest.TestCase):
    def test_insert_persists_and_duplicate_returns_existing_row(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "checkins.sqlite3"
            store = CheckinStore(path)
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
            reopened = CheckinStore(path)

            self.assertTrue(created)
            self.assertFalse(duplicate_created)
            self.assertEqual(first.id, second.id)
            self.assertEqual(reopened.list_checkins(), [first])

    def test_list_orders_oldest_first_and_honors_limit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = CheckinStore(Path(directory) / "checkins.sqlite3")
            for fingerprint, timestamp in (("new", "2026-06-19T03:00:00Z"), ("old", "2026-06-19T02:00:00Z")):
                store.insert(
                    CheckinRecord(
                        ticket_fingerprint=fingerprint,
                        event_id="evt-123",
                        guest_name=fingerprint,
                        guest_email="",
                        guest_details={},
                        luma_response={},
                        checked_in_at=timestamp,
                    )
                )

            self.assertEqual([row.ticket_fingerprint for row in store.list_checkins()], ["old", "new"])
            self.assertEqual([row.ticket_fingerprint for row in store.list_checkins(limit=1)], ["new"])


if __name__ == "__main__":
    unittest.main()
