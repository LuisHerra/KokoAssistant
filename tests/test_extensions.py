import unittest
from koko.extensions.manager import ExtensionManager
from koko.extensions.email_extension import EmailExtension
from koko.extensions.calendar_extension import CalendarExtension
from koko.extensions.notion_extension import NotionExtension
from koko.extensions.homeassistant_extension import HomeAssistantExtension
from koko.extensions.webhook_extension import WebhookExtension


class TestExtensions(unittest.TestCase):
    def setUp(self):
        self.manager = ExtensionManager()

    def test_builtin_extensions_loaded(self):
        exts = self.manager.list_extensions()
        self.assertGreaterEqual(len(exts), 12)
        ids = [e["metadata"]["id"] for e in exts]
        self.assertIn("gmail_manager", ids)
        self.assertIn("email_custom", ids)
        self.assertIn("calendar_agenda", ids)
        self.assertIn("notion_notes", ids)
        self.assertIn("home_assistant", ids)
        self.assertIn("custom_webhooks", ids)
        # KokoEnvironment Suite
        self.assertIn("kokomusic", ids)
        self.assertIn("airme", ids)
        self.assertIn("papers_discovery", ids)
        self.assertIn("ido_tasks", ids)
        self.assertIn("wallcraft", ids)
        self.assertIn("kokomo_cost", ids)

    def test_toggle_extension(self):
        initial = self.manager.get_extension("email_manager").enabled
        new_state = self.manager.toggle_extension("email_manager")
        self.assertEqual(new_state, not initial)
        self.assertEqual(self.manager.get_extension("email_manager").enabled, new_state)

        # Restore
        self.manager.toggle_extension("email_manager", initial)

    def test_configure_extension(self):
        updated = self.manager.configure_extension("calendar_agenda", {"default_reminder_minutes": 30})
        self.assertEqual(updated["config"]["default_reminder_minutes"], 30)

    def test_calendar_extension_actions(self):
        cal = CalendarExtension()
        res = cal.execute_action("add", {"title": "Reunión de prueba", "date": "hoy", "time": "16:00"})
        self.assertTrue(res["success"])
        self.assertIn("programado", res["message"])

        res_list = cal.execute_action("list", {})
        self.assertTrue(res_list["success"])
        self.assertIn("Reunión de prueba", res_list["message"])

    def test_notion_extension_local_fallback(self):
        notion = NotionExtension()
        res = notion.execute_action("create", {"content": "Nota de prueba unitaria"})
        self.assertTrue(res["success"])
        self.assertIn("Nota añadida", res["message"])

    def test_extension_voice_trigger_matching(self):
        self.manager.toggle_extension("calendar_agenda", True)
        matched = self.manager.find_extension_for_trigger("¿Qué tengo hoy en la agenda?")
        self.assertIsNotNone(matched)
        ext, trig = matched
        self.assertEqual(ext.id, "calendar_agenda")

    def test_test_connection_methods(self):
        cal = CalendarExtension()
        res_cal = cal.test_connection()
        self.assertTrue(res_cal["success"])

        notion = NotionExtension()
        res_notion = notion.test_connection()
        self.assertTrue(res_notion["success"])


    def test_youtube_extension_loaded_and_configured(self):
        ext = self.manager.get_extension("youtube")
        self.assertIsNotNone(ext)
        self.assertTrue(ext.is_configured())

        test_res = ext.test_connection()
        self.assertTrue(test_res["success"])

        # Test enable/disable toggle
        self.manager.toggle_extension("youtube", True)
        self.assertTrue(self.manager.get_extension("youtube").enabled)

    def test_youtube_extension_execution_embed_payload(self):
        ext = self.manager.get_extension("youtube")
        res = ext.execute_action("play_video", {"query": "spider-man brand new day trailer"})
        self.assertTrue(res["success"])
        self.assertEqual(res.get("popup"), "youtube")
        if res.get("video_id"):
            self.assertIn("embed_url", res)
            self.assertIn("youtube-nocookie.com/embed", res["embed_url"])


if __name__ == "__main__":
    unittest.main()

