import unittest
from unittest.mock import Mock

from reachy_mini_agora_web_sdk.web_motion_bridge import WebSpeechMotionBridge


class WebSpeechMotionBridgeTests(unittest.TestCase):
    def test_inactive_rtc_session_stops_motion_bridge(self) -> None:
        bridge = WebSpeechMotionBridge()
        bridge._running = True
        bridge.stop = Mock()  # type: ignore[method-assign]

        bridge.update_session_state(False)

        bridge.stop.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
