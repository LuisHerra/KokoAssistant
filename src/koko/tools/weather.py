import datetime
import logging
import urllib.parse
import urllib.request
import json
from typing import Any, Dict, Optional

from koko.tools.base import BaseTool, ToolResult
from koko.utils.lang_detect import format_datetime_locale

logger = logging.getLogger(__name__)


class WeatherTool(BaseTool):
    """
    Tool to get current time and weather forecast via free APIs (wttr.in / system clock).
    Supports locale-aware date/time formatting based on the detected language.
    """

    name = "get_weather"
    description = "Provides current date/time and weather forecast for a location"

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        query_type = params.get("type", "weather")
        location = params.get("location")
        lang: str = params.get("lang", "es")

        now = datetime.datetime.now()
        time_str = now.strftime("%H:%M")
        date_str = format_datetime_locale(now, lang)

        if query_type == "time":
            if lang == "en":
                result_text = f"It's {time_str} ({date_str})."
            elif lang == "fr":
                result_text = f"Il est {time_str} ({date_str})."
            else:
                result_text = f"Son las {time_str} ({date_str})."
            return ToolResult(success=True, result_text=result_text)

        # Weather query via wttr.in
        loc = location or "auto"
        try:
            url = f"https://wttr.in/{urllib.parse.quote(loc)}?format=j1"
            req = urllib.request.Request(url, headers={"User-Agent": "curl/7.68.0"})
            with urllib.request.urlopen(req, timeout=4) as resp:
                data = json.loads(resp.read().decode())

                curr = data["current_condition"][0]
                temp = curr["temp_C"]
                # Prefer description in the user's language if available
                lang_key = f"lang_{lang}" if lang != "en" else "weatherDesc"
                if lang != "en" and lang_key in curr and curr[lang_key]:
                    desc = curr[lang_key][0].get("value", curr["weatherDesc"][0]["value"])
                else:
                    desc = curr["weatherDesc"][0]["value"]
                area = data["nearest_area"][0]["areaName"][0]["value"]

                if lang == "en":
                    res_text = f"In {area} it's {temp}°C with {desc.lower()}."
                elif lang == "fr":
                    res_text = f"À {area} il fait {temp}°C avec {desc.lower()}."
                else:
                    res_text = f"En {area} hace {temp}°C con {desc.lower()}."

                return ToolResult(success=True, result_text=res_text, data=data)
        except Exception as e:
            logger.warning(f"wttr.in request failed: {e}. Fallback to time.")
            if lang == "en":
                fallback = f"It's {time_str}. I couldn't get the weather for '{loc}' right now."
            else:
                fallback = f"Son las {time_str}. No pude obtener el clima para '{loc}' en este momento."
            return ToolResult(success=True, result_text=fallback)
