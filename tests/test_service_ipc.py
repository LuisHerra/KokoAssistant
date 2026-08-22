import unittest
from koko.cli.client import KokoCLIClient

class TestServiceIPC(unittest.TestCase):
    def test_cli_client_direct_fallback(self):
        client = KokoCLIClient(port=9999) # Non-existent port -> fallback
        res = client.process_text("qué hora es")
        self.assertIn("Son las", res)

if __name__ == "__main__":
    unittest.main()
