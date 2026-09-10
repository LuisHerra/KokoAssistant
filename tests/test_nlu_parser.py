import unittest
from koko.nlu.intent_parser import IntentParser
from koko.nlu.schemas import IntentType

class TestIntentParser(unittest.TestCase):
    def setUp(self):
        self.parser = IntentParser()

    def test_volume_intents(self):
        res = self.parser.parse("pon el volumen al 50%")
        self.assertEqual(res.intent, IntentType.VOLUME_CONTROL)
        self.assertEqual(res.parameters.get("action"), "set")
        self.assertEqual(res.parameters.get("level"), 50)

        res = self.parser.parse("volumen 30")
        self.assertEqual(res.intent, IntentType.VOLUME_CONTROL)
        self.assertEqual(res.parameters.get("action"), "set")
        self.assertEqual(res.parameters.get("level"), 30)

        res = self.parser.parse("sube el volumen al máximo")
        self.assertEqual(res.intent, IntentType.VOLUME_CONTROL)
        self.assertEqual(res.parameters.get("action"), "set")
        self.assertEqual(res.parameters.get("level"), 100)

        res = self.parser.parse("mutea el sonido")
        self.assertEqual(res.intent, IntentType.VOLUME_CONTROL)
        self.assertEqual(res.parameters.get("action"), "mute")

        res = self.parser.parse("sube el volumen")
        self.assertEqual(res.intent, IntentType.VOLUME_CONTROL)
        self.assertEqual(res.parameters.get("action"), "increase")

    def test_weather_and_time_intents(self):
        res = self.parser.parse("qué hora es")
        self.assertEqual(res.intent, IntentType.GET_WEATHER)
        self.assertEqual(res.parameters.get("type"), "time")

        res = self.parser.parse("cuál es el clima en Madrid")
        self.assertEqual(res.intent, IntentType.GET_WEATHER)
        self.assertEqual(res.parameters.get("location"), "Madrid")

    def test_web_search_intents(self):
        res = self.parser.parse("busca en la web sobre la teoría de la relatividad")
        self.assertIn(res.intent, (IntentType.WEB_SEARCH, IntentType.WEB_RESEARCH))
        self.assertIn("relatividad", res.parameters.get("query", ""))

    def test_spotify_intents(self):
        res = self.parser.parse("pausa la música")
        self.assertEqual(res.intent, IntentType.SPOTIFY_CONTROL)
        self.assertEqual(res.parameters.get("action"), "pause")

        res = self.parser.parse("siguiente canción")
        self.assertEqual(res.intent, IntentType.SPOTIFY_CONTROL)
        self.assertEqual(res.parameters.get("action"), "next")

    def test_compound_queries(self):
        intents = self.parser.parse_intent_list("hay alguna novedad del fichaje de rodri por algun club? sube el volumen al 100%")
        self.assertEqual(len(intents), 2)
        self.assertEqual(intents[0].intent, IntentType.WEB_RESEARCH)
        self.assertEqual(intents[1].intent, IntentType.VOLUME_CONTROL)
        self.assertEqual(intents[1].parameters.get("level"), 100)

        intents2 = self.parser.parse_intent_list("pon el volumen al 50% y dime qué hora es")
        self.assertEqual(len(intents2), 2)
        self.assertEqual(intents2[0].intent, IntentType.VOLUME_CONTROL)
        self.assertEqual(intents2[1].intent, IntentType.GET_WEATHER)

    def test_open_folder_intents(self):
        res1 = self.parser.parse("abre la carpeta de descargas")
        self.assertEqual(res1.intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(res1.parameters.get("action"), "open")
        self.assertIn(res1.parameters.get("target"), ("descargas", "Downloads", "Descargas"))

        res2 = self.parser.parse("abre descargas")
        self.assertEqual(res2.intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(res2.parameters.get("action"), "open")
        self.assertEqual(res2.parameters.get("target"), "descargas")

        res3 = self.parser.parse("abre la carpeta de documentos")
        self.assertEqual(res3.intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(res3.parameters.get("action"), "open")
        self.assertEqual(res3.parameters.get("target"), "documentos")

        res4 = self.parser.parse("abre el escritorio")
        self.assertEqual(res4.intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(res4.parameters.get("action"), "open")
        self.assertEqual(res4.parameters.get("target"), "escritorio")

    def test_close_assistant_intents(self):
        """Voice queries requesting to close the assistant must map to SYSTEM_ACTION close koko."""
        queries = ["cierra el asistente", "ciérrate", "cierrate", "cierra koko", "salir de koko", "apaga el asistente"]
        for q in queries:
            res = self.parser.parse(q)
            self.assertEqual(res.intent, IntentType.SYSTEM_ACTION, f"Failed on query '{q}'")
            self.assertEqual(res.parameters.get("action"), "close", f"Failed on query '{q}'")
            self.assertEqual(res.parameters.get("target"), "koko", f"Failed on query '{q}'")


if __name__ == "__main__":
    unittest.main()
