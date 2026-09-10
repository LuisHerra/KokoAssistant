import unittest
from unittest.mock import patch, MagicMock
from pathlib import Path
import os

from koko.nlu.intent_parser import IntentParser
from koko.nlu.schemas import IntentType
from koko.pipeline.orchestrator import KokoOrchestrator
from koko.tools.file_ops_tool import FileOpsTool
from koko.tools.system_tool import SystemActionTool, resolve_special_folder, find_file_in_github_dir


class TestFileCopyAndOpenChain(unittest.TestCase):
    def setUp(self):
        self.parser = IntentParser(ultra_mode=False, auto_ultra=False)

    def test_base_mode_nlu_copy_and_open_image_chain(self):
        """Test 'copia equipacion.png a escritorio y abre la imagen' decomposes and links correctly."""
        query = "copia equipacion.png a escritorio y abre la imagen"
        intents = self.parser.parse_intent_list(query, ultra_mode=False)

        self.assertEqual(len(intents), 2)
        
        # Intent 0: Copy file
        self.assertEqual(intents[0].intent, IntentType.FILE_OPS)
        self.assertEqual(intents[0].parameters.get("action"), "copy")
        self.assertEqual(intents[0].parameters.get("source"), "equipacion.png")
        self.assertIn("escritorio", intents[0].parameters.get("destination", "").lower())

        # Intent 1: Open image linked to equipacion.png in escritorio
        self.assertEqual(intents[1].intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(intents[1].parameters.get("action"), "open")
        self.assertEqual(intents[1].parameters.get("target"), "equipacion.png")
        self.assertIn("escritorio", intents[1].parameters.get("folder_hint", "").lower())
        self.assertEqual(intents[1].depends_on, 0)

    def test_base_mode_nlu_move_and_open_chain(self):
        """Test 'mueve informe.pdf a Documentos y ábrelo' links target and folder."""
        query = "mueve informe.pdf a Documentos y ábrelo"
        intents = self.parser.parse_intent_list(query, ultra_mode=False)

        self.assertEqual(len(intents), 2)
        self.assertEqual(intents[0].intent, IntentType.FILE_OPS)
        self.assertEqual(intents[0].parameters.get("action"), "move")
        self.assertEqual(intents[0].parameters.get("source"), "informe.pdf")

        self.assertEqual(intents[1].intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(intents[1].parameters.get("action"), "open")
        self.assertEqual(intents[1].parameters.get("target"), "informe.pdf")
        self.assertEqual(intents[1].depends_on, 0)

    def test_ultra_mode_toggle_variations(self):
        """Test robust voice activation and deactivation triggers for Ultra Mode."""
        enable_queries = [
            "activa el modo ultra",
            "activar modo ultra",
            "activa ultra",
            "pon el modo ultra",
            "modo ultra on",
            "modo ultra",
            "enciende el modo ultra",
            "pasa a modo ultra",
            "habilita modo ultra",
        ]
        for q in enable_queries:
            res = self.parser._check_ultra_mode_toggle(q)
            self.assertIsNotNone(res, f"Failed to detect enable query: '{q}'")
            self.assertEqual(res.intent, IntentType.ULTRA_MODE_TOGGLE)
            self.assertTrue(res.parameters.get("enabled"))

        disable_queries = [
            "desactiva el modo ultra",
            "desactivar modo ultra",
            "desactiva ultra",
            "modo ultra off",
            "vuelve al modo normal",
            "cambia al modo normal",
            "pasa a modo base",
            "apaga el modo ultra"
        ]
        for q in disable_queries:
            res = self.parser._check_ultra_mode_toggle(q)
            self.assertIsNotNone(res, f"Failed to detect disable query: '{q}'")
            self.assertEqual(res.intent, IntentType.ULTRA_MODE_TOGGLE)
            self.assertFalse(res.parameters.get("enabled"))

    def test_resolve_special_folder_excludes_singular_file_terms(self):
        """Ensure 'la imagen', 'foto', 'archivo' don't falsely resolve to system folders."""
        self.assertIsNone(resolve_special_folder("la imagen"))
        self.assertIsNone(resolve_special_folder("imagen"))
        self.assertIsNone(resolve_special_folder("la foto"))
        self.assertIsNone(resolve_special_folder("el archivo"))
        self.assertIsNone(resolve_special_folder("el documento"))

        # But valid folder names still resolve properly
        desktop = resolve_special_folder("escritorio")
        self.assertIsNotNone(desktop)
        self.assertTrue(os.path.isdir(desktop))

    def test_orchestrator_copy_and_open_image_execution(self):
        """Test full orchestrator execution of 'copia equipacion.png a escritorio y abre la imagen'."""
        orch = KokoOrchestrator(play_audio=False)
        orch.active_nlu_provider = IntentParser(ultra_mode=False, auto_ultra=False)

        mock_source = Path("C:/mock_user/equipacion.png")
        mock_dest_dir = Path("C:/mock_user/Desktop")
        mock_copied_target = "C:/mock_user/Desktop/equipacion.png"

        with patch("koko.tools.file_ops_tool._find_path", return_value=mock_source), \
             patch("koko.tools.system_tool.find_closest_folder", return_value=str(mock_dest_dir)), \
             patch("shutil.copy2", return_value=mock_copied_target), \
             patch("os.path.exists", return_value=True), \
             patch("os.path.isfile", return_value=True), \
             patch("os.path.isdir", side_effect=lambda p: str(p) == str(mock_dest_dir)), \
             patch("os.startfile", return_value=None) as mock_startfile, \
             patch("koko.pipeline.orchestrator.detect_language", return_value="es"):

            query = "copia equipacion.png a escritorio y abre la imagen"
            result = orch.process_user_input(query)

            self.assertTrue(result.success)
            self.assertIn("copiado con éxito", result.result_text)
            self.assertIn("Abriendo", result.result_text)
            # Ensure startfile opened the image file, NOT the Desktop directory
            mock_startfile.assert_called_once()
            called_path = mock_startfile.call_args[0][0]
            self.assertIn("equipacion.png", called_path)
            self.assertFalse(called_path.endswith("Desktop"))


if __name__ == "__main__":
    unittest.main()
