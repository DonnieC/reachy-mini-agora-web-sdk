import unittest
from unittest.mock import Mock

from reachy_mini_agora_web_sdk.luma_client import LumaClient, parse_luma_qr


class LumaClientTests(unittest.TestCase):
    def test_parse_documented_guest_key_url(self) -> None:
        parsed = parse_luma_qr("https://luma.com/check-in/evt-123?pk=g-abc123")

        self.assertEqual(parsed.event_id, "evt-123")
        self.assertEqual(parsed.key, "g-abc123")

    def test_parse_documented_ticket_key_url(self) -> None:
        parsed = parse_luma_qr("https://www.luma.com/check-in/evt-123?pk=xyz789")

        self.assertEqual(parsed.event_id, "evt-123")
        self.assertEqual(parsed.key, "xyz789")

    def test_rejects_non_luma_and_malformed_urls(self) -> None:
        invalid_values = (
            "https://example.com/check-in/evt?pk=x",
            "https://luma.com/check-in/evt",
            "http://luma.com/check-in/evt?pk=x",
            "https://luma.com/check-in/evt/extra?pk=x",
            "https://luma.com.evil.example/check-in/evt?pk=x",
        )
        for value in invalid_values:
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


if __name__ == "__main__":
    unittest.main()
