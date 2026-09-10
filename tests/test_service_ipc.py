import unittest
from koko.cli.client import KokoCLIClient

class TestServiceIPC(unittest.TestCase):
    def test_cli_client_direct_fallback(self):
        client = KokoCLIClient(port=9999) # Non-existent port -> fallback
        res = client.process_text("qué hora es")
        self.assertIn("Son las", res)


    def test_ipc_open_url_action(self):

        import asyncio
        from unittest.mock import patch
        from koko.service.ipc_server import KokoIPCServer

        server = KokoIPCServer(port=8888)
        with patch("webbrowser.open") as mock_wb:
            res = server._process_action("open_url", {"url": "https://google.com"})
            self.assertEqual(res["status"], "ok")
            self.assertEqual(res["url"], "https://google.com")
            mock_wb.assert_called_once_with("https://google.com")



if __name__ == "__main__":
    unittest.main()

