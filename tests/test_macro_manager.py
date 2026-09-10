import unittest
import tempfile
from pathlib import Path

from koko.core.macro_manager import Macro, MacroManager
from koko.nlu.intent_parser import IntentParser
from koko.nlu.schemas import IntentType
from koko.tools.macro_tool import MacroTool


class TestMacroManager(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.storage_file = Path(self.temp_dir.name) / "test_macros.json"
        self.mgr = MacroManager(storage_path=str(self.storage_file))

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_add_and_list_macros(self):
        self.mgr.add_macro(
            name="modo_estudio",
            triggers=["modo estudio", "a estudiar"],
            commands=["pon el volumen al 20%", "pon música lo-fi"],
            description="Macro de prueba"
        )
        macros = self.mgr.list_macros()
        self.assertEqual(len(macros), 1)
        self.assertEqual(macros[0].name, "modo_estudio")
        self.assertEqual(len(macros[0].triggers), 2)
        self.assertEqual(len(macros[0].commands), 2)

    def test_update_macro(self):
        self.mgr.add_macro(
            name="modo_antiguo",
            triggers=["trigger viejo"],
            commands=["pon el volumen al 10%"],
            description="Antes de editar"
        )
        updated = self.mgr.update_macro(
            name="modo_antiguo",
            new_name="modo_nuevo",
            triggers=["trigger nuevo", "segundo trigger"],
            commands=["pon el volumen al 50%", "qué hora es"],
            description="Editado con éxito"
        )
        self.assertIsNotNone(updated)
        self.assertEqual(updated.name, "modo_nuevo")
        self.assertEqual(len(updated.triggers), 2)
        self.assertEqual(len(updated.commands), 2)
        self.assertIsNone(self.mgr.get_macro("modo_antiguo"))
        self.assertIsNotNone(self.mgr.get_macro("modo_nuevo"))

    def test_macros_context_prompt_generation(self):
        self.mgr.add_macro(
            name="modo_trabajo",
            triggers=["modo trabajo", "a currar"],
            commands=["abre visual studio code", "pon el volumen al 30%"]
        )
        ctx = self.mgr.get_macros_context_prompt()
        self.assertIn("modo_trabajo", ctx)
        self.assertIn("modo trabajo", ctx)
        self.assertIn("abre visual studio code", ctx)

    def test_trigger_matching(self):
        self.mgr.add_macro(
            name="modo_trabajo",
            triggers=["modo trabajo", "preparar jornada"],
            commands=["abre visual studio code", "pon el volumen al 30%"]
        )

        # Exact match
        m1 = self.mgr.match_trigger("modo trabajo")
        self.assertIsNotNone(m1)
        self.assertEqual(m1.name, "modo_trabajo")

        # Case & accent insensitive
        m2 = self.mgr.match_trigger("MODO TRABAJO")
        self.assertIsNotNone(m2)
        self.assertEqual(m2.name, "modo_trabajo")

        # Command phrase match
        m3 = self.mgr.match_trigger("inicia modo trabajo por favor")
        self.assertIsNotNone(m3)
        self.assertEqual(m3.name, "modo_trabajo")

        # Non-matching query
        m4 = self.mgr.match_trigger("qué hora es")
        self.assertIsNone(m4)

    def test_delete_macro(self):
        self.mgr.add_macro(
            name="temporal",
            triggers=["macro temp"],
            commands=["qué hora es"]
        )
        self.assertEqual(len(self.mgr.list_macros()), 1)
        res = self.mgr.delete_macro("temporal")
        self.assertTrue(res)
        self.assertEqual(len(self.mgr.list_macros()), 0)

    def test_intent_parser_macro_expansion(self):
        self.mgr.add_macro(
            name="setup_manana",
            triggers=["buenos dias koko", "inicia la mañana"],
            commands=["pon el volumen al 40%", "qué hora es"]
        )
        parser = IntentParser(macro_manager=self.mgr)
        intents = parser.parse_intent_list("buenos dias koko")

        self.assertEqual(len(intents), 2)
        self.assertEqual(intents[0].intent, IntentType.VOLUME_CONTROL)
        self.assertEqual(intents[0].parameters.get("level"), 40)
        self.assertEqual(intents[1].intent, IntentType.GET_WEATHER)
        self.assertEqual(intents[1].parameters.get("type"), "time")

    def test_macro_tool_execution(self):
        tool = MacroTool(macro_manager=self.mgr)

        # Create via tool
        res_create = tool.execute({
            "action": "create",
            "name": "modo_gaming",
            "triggers": ["modo juego", "a jugar"],
            "commands": ["pon el volumen al 70%", "pausa spotify"]
        })
        self.assertTrue(res_create.success)

        # Update via tool
        res_update = tool.execute({
            "action": "update",
            "name": "modo_gaming",
            "triggers": ["modo juego hardcore"],
            "commands": ["pon el volumen al 90%"]
        })
        self.assertTrue(res_update.success)
        self.assertIn("actualizado", res_update.result_text.lower())

        # List via tool
        res_list = tool.execute({"action": "list"})
        self.assertTrue(res_list.success)
        self.assertIn("modo_gaming", res_list.result_text)

        # Run via tool
        res_run = tool.execute({"action": "run", "name": "modo_gaming"})
        self.assertTrue(res_run.success)
        self.assertEqual(len(res_run.data.get("commands", [])), 1)

        # Delete via tool
        res_del = tool.execute({"action": "delete", "name": "modo_gaming"})
        self.assertTrue(res_del.success)


if __name__ == "__main__":
    unittest.main()
