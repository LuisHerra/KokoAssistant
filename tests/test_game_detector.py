import unittest
from koko.core.game_detector import AssistantMode, GameDetector

class TestGameDetector(unittest.TestCase):
    def test_assistant_mode_enum(self):
        self.assertEqual(AssistantMode.GAMING.value, "gaming")
        self.assertEqual(AssistantMode.QUALITY.value, "quality")

    def test_game_detector_initialization(self):
        detector = GameDetector(game_executables={"test_game.exe"})
        self.assertIn("test_game.exe", detector.game_executables)
        self.assertEqual(detector.current_mode, AssistantMode.QUALITY)

    def test_check_mode_switch(self):
        events = []
        def on_change(mode):
            events.append(mode)

        detector = GameDetector(game_executables={"test_game.exe"}, on_mode_change=on_change)
        
        # Mock foreground process
        detector.get_foreground_process_name = lambda: "test_game.exe"
        mode = detector.check_mode()
        self.assertEqual(mode, AssistantMode.GAMING)
        self.assertEqual(events, [AssistantMode.GAMING])

        # Switch back
        detector.get_foreground_process_name = lambda: "chrome.exe"
        mode = detector.check_mode()
        self.assertEqual(mode, AssistantMode.QUALITY)
        self.assertEqual(events, [AssistantMode.GAMING, AssistantMode.QUALITY])

if __name__ == "__main__":
    unittest.main()
