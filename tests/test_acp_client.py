import asyncio
import unittest
from koko.acp.client import ACPClient
from koko.acp.schemas import ACPTaskStatus

class TestACPClient(unittest.TestCase):
    def test_submit_task_sync(self):
        results = []
        def on_completed(res):
            results.append(res)

        client = ACPClient(on_task_completed=on_completed)
        task_id = client.submit_task("Analizar git status", target_agent="codex")
        self.assertTrue(task_id.startswith("acp-"))

if __name__ == "__main__":
    unittest.main()
