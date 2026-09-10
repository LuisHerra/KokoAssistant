import unittest
from unittest import mock
import os
from pathlib import Path

from koko.tools.file_ops_tool import _find_path, FileOpsTool
from koko.tools.system_tool import find_file_in_github_dir
from koko.providers.ai_router import AIRouter
from koko.pipeline.orchestrator import KokoOrchestrator


class TestFileOpsEscalation(unittest.TestCase):

    def test_find_path_nonexistent_cpp(self):
        """_find_path('nonexistent_test_123.cpp') must return None and NOT substitute another file or folder."""
        res = _find_path("nonexistent_test_123.cpp", is_dir=False)
        self.assertIsNone(res)

    def test_find_path_extension_integrity(self):
        """find_file_in_github_dir must strictly match extension when provided."""
        res = find_file_in_github_dir("nonexistent_file_99.cpp")
        self.assertIsNone(res)

    def test_file_ops_move_missing_source(self):
        """FileOpsTool._move must return success=False when source file is missing."""
        tool = FileOpsTool()
        result = tool.execute({
            "action": "move",
            "source": "nonexistent_source_file_88.cpp",
            "destination": "koko assistant"
        })
        self.assertFalse(result.success)
        self.assertIn("No encontré", result.result_text)

    def test_ai_router_code_extension_complexity(self):
        """AIRouter should assign higher complexity when code files (.cpp, .rs, .py) are referenced."""
        router = AIRouter(complexity_threshold=0.78)
        decision = router.route("mueve new.cpp a la carpeta koko assistant")
        self.assertGreater(decision.complexity, 0.3)

    @unittest.mock.patch("koko.pipeline.orchestrator.call_complex_layer", return_value="Escalated response")
    def test_orchestrator_tool_failure_escalation(self, mock_complex):
        """Orchestrator should trigger layer escalation if local file tool fails on missing target."""
        orchestrator = KokoOrchestrator(play_audio=False)
        result = orchestrator.process_user_input("mueve archivo_inexistente_9999.cpp a la carpeta koko assistant")
        self.assertIsNotNone(result.result_text)
        debug_steps = result.data.get("debug_steps", [])
        escalation_steps = [s for s in debug_steps if s.get("step") == "layer_escalation"]
        self.assertTrue(len(escalation_steps) > 0 or not result.success)


if __name__ == "__main__":
    unittest.main()
