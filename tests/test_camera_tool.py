import os
import unittest
from unittest.mock import MagicMock, patch
from PIL import Image

from koko.tools.camera_tool import CameraTool


class TestCameraTool(unittest.TestCase):

    def test_camera_tool_execution_creates_image(self):
        tool = CameraTool()
        mock_img = Image.new("RGB", (640, 480), color=(100, 150, 200))

        with patch("koko.tools.camera_tool.capture_screen_image", return_value=mock_img):
            res = tool.execute({"action": "photo"})
            self.assertTrue(res.success)
            self.assertIn("path", res.data)
            saved_path = res.data["path"]
            self.assertTrue(os.path.exists(saved_path))
            # Cleanup
            try:
                os.remove(saved_path)
            except Exception:
                pass


if __name__ == "__main__":
    unittest.main()
