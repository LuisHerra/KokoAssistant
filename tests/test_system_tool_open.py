import unittest
import os
import sys

# Ensure src/ is on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from unittest.mock import patch, MagicMock

from koko.tools.system_tool import SystemActionTool
from koko.tools.base import ToolResult


class TestSystemToolOpen(unittest.TestCase):

    def setUp(self):
        self.tool = SystemActionTool()

    @patch("koko.tools.system_tool._open_in_chrome_or_browser")
    def test_open_direct_url(self, mock_chrome_open):
        """Opening a direct HTTP URL should call _open_in_chrome_or_browser and return success."""
        mock_chrome_open.return_value = True
        res = self.tool.execute({"action": "open", "target": "https://google.com"})
        self.assertTrue(res.success)
        mock_chrome_open.assert_called_once_with("https://google.com")
        self.assertIn("https://google.com", res.result_text)

    @patch("koko.tools.system_tool._open_in_chrome_or_browser")
    @patch("koko.tools.system_tool.find_file_in_github_dir")
    def test_open_html_file_launches_browser(self, mock_find_file, mock_chrome_open):
        """Opening an HTML file should format file URL and launch Chrome/browser helper."""
        dummy_path = os.path.abspath("test_page.html")
        mock_find_file.return_value = dummy_path
        mock_chrome_open.return_value = True

        res = self.tool.execute({"action": "open", "target": "test_page.html"})
        self.assertTrue(res.success)
        self.assertTrue(mock_chrome_open.called)
        call_arg = mock_chrome_open.call_args[0][0]
        self.assertTrue(call_arg.startswith("file:///"))
        self.assertTrue("test_page.html" in call_arg)

    @patch("subprocess.Popen")
    @patch("os.startfile", create=True)
    @patch("koko.tools.system_tool.find_file_in_github_dir")
    def test_open_image_launches_os_handler(self, mock_find_file, mock_startfile, mock_popen):
        """Opening an image file should call OS shell launcher."""
        dummy_path = os.path.abspath("bocetoAsistente.png")
        mock_find_file.return_value = dummy_path

        res = self.tool.execute({"action": "open", "target": "bocetoAsistente.png"})
        self.assertTrue(res.success)
        self.assertIn("bocetoAsistente.png", res.result_text)
        if sys.platform == "win32":
            self.assertTrue(mock_startfile.called or mock_popen.called)

    @patch("subprocess.Popen")
    @patch("os.startfile", create=True)
    def test_open_special_folder_descargas(self, mock_startfile, mock_popen):
        """Opening 'descargas' or 'la carpeta de descargas' should resolve Downloads folder and succeed."""
        res = self.tool.execute({"action": "open", "target": "descargas"})
        self.assertTrue(res.success)
        self.assertIn("Downloads", res.data.get("path", "") or "Descargas" in res.data.get("path", ""))
        self.assertTrue(mock_startfile.called or mock_popen.called)

        # Also with prepositions
        res2 = self.tool.execute({"action": "open", "target": "la carpeta de descargas"})
        self.assertTrue(res2.success)

        # English
        res3 = self.tool.execute({"action": "open", "target": "downloads"})
        self.assertTrue(res3.success)

    @patch("subprocess.Popen")
    @patch("os.startfile", create=True)
    def test_open_special_folder_documentos(self, mock_startfile, mock_popen):
        """Opening 'documentos' or 'documents' should resolve Documents folder and succeed."""
        res = self.tool.execute({"action": "open", "target": "documentos"})
        self.assertTrue(res.success)
        self.assertIn("Documents", res.data.get("path", "") or "Documentos" in res.data.get("path", ""))

    @patch("subprocess.Popen")
    @patch("os.startfile", create=True)
    def test_open_special_folder_escritorio(self, mock_startfile, mock_popen):
        """Opening 'escritorio' or 'desktop' should resolve Desktop folder and succeed."""
        res = self.tool.execute({"action": "open", "target": "escritorio"})
        self.assertTrue(res.success)
        self.assertIn("Desktop", res.data.get("path", "") or "Escritorio" in res.data.get("path", ""))

    def test_open_empty_target(self):
        """Opening empty target returns failure."""
        res = self.tool.execute({"action": "open", "target": ""})
        self.assertFalse(res.success)
        self.assertIn("No se especificó", res.result_text)


if __name__ == "__main__":
    unittest.main()
