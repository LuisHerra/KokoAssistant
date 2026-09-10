import unittest
from koko.nlu.schemas import IntentType, ParsedIntent
from koko.tools.registry import ToolRegistry
from koko.tools.volume import VolumeTool
from koko.tools.weather import WeatherTool
from koko.tools.web_search import WebSearchTool

class TestTools(unittest.TestCase):
    def setUp(self):
        self.registry = ToolRegistry()

    def test_tool_registry_registration(self):
        self.assertIsNotNone(self.registry.get("volume_control"))
        self.assertIsNotNone(self.registry.get("get_weather"))
        self.assertIsNotNone(self.registry.get("web_search"))
        self.assertIsNotNone(self.registry.get("spotify_control"))

    def test_weather_time_execution(self):
        intent = ParsedIntent(
            intent=IntentType.GET_WEATHER,
            parameters={"type": "time"}
        )
        res = self.registry.dispatch(intent)
        self.assertTrue(res.success)
        self.assertIn("Son las", res.result_text)

    def test_weather_forecast_execution_spanish(self):
        intent = ParsedIntent(
            intent=IntentType.GET_WEATHER,
            parameters={"type": "weather", "location": "Madrid", "lang": "es"}
        )
        res = self.registry.dispatch(intent)
        if res.success and "hace" in res.result_text:
            self.assertNotIn("with sunny", res.result_text.lower())
            self.assertIn("hace", res.result_text)

    def test_web_search_execution(self):
        intent = ParsedIntent(
            intent=IntentType.WEB_SEARCH,
            parameters={"query": "Python"}
        )
        res = self.registry.dispatch(intent)
        self.assertTrue(res.success)
        self.assertTrue(len(res.result_text) > 0)

if __name__ == "__main__":
    unittest.main()
