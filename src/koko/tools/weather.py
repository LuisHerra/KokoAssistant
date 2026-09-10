import datetime
import logging
import urllib.parse
import urllib.request
import json
from typing import Any, Dict, Optional

from koko.tools.base import BaseTool, ToolResult
from koko.utils.lang_detect import format_datetime_locale

logger = logging.getLogger(__name__)

WEATHER_TRANSLATIONS_ES = {
    "sunny": "cielo soleado",
    "clear": "cielo despejado",
    "partly cloudy": "cielo parcialmente nublado",
    "cloudy": "cielo nublado",
    "overcast": "cielo cubierto",
    "mist": "neblina",
    "fog": "niebla",
    "freezing fog": "niebla helada",
    "patchy rain possible": "posibilidad de lluvias dispersas",
    "patchy snow possible": "posibilidad de nieve dispersa",
    "patchy sleet possible": "posibilidad de aguanieve dispersa",
    "patchy freezing drizzle possible": "posibilidad de llovizna helada",
    "thundery outbreaks possible": "posibilidad de tormentas",
    "blowing snow": "viento con nieve",
    "blizzard": "ventisca",
    "patchy light drizzle": "llovizna ligera dispersa",
    "light drizzle": "llovizna ligera",
    "freezing drizzle": "llovizna helada",
    "heavy freezing drizzle": "llovizna helada fuerte",
    "patchy light rain": "lluvia ligera dispersa",
    "light rain": "lluvia ligera",
    "moderate rain at times": "lluvia moderada a intervalos",
    "moderate rain": "lluvia moderada",
    "heavy rain at times": "lluvia fuerte a intervalos",
    "heavy rain": "lluvia fuerte",
    "light freezing rain": "lluvia helada ligera",
    "moderate or heavy freezing rain": "lluvia helada fuerte",
    "light sleet": "aguanieve ligera",
    "moderate or heavy sleet": "aguanieve fuerte",
    "patchy light snow": "nieve ligera dispersa",
    "light snow": "nieve ligera",
    "patchy moderate snow": "nieve moderada dispersa",
    "moderate snow": "nieve moderada",
    "patchy heavy snow": "nieve fuerte dispersa",
    "heavy snow": "nieve fuerte",
    "ice pellets": "granizo fino",
    "light rain shower": "chubascos ligeros",
    "moderate or heavy rain shower": "chubascos fuertes",
    "torrential rain shower": "chubascos torrenciales",
    "light sleet showers": "chubascos de aguanieve ligeros",
    "moderate or heavy sleet showers": "chubascos de aguanieve fuertes",
    "light snow showers": "chubascos de nieve ligeros",
    "moderate or heavy snow showers": "chubascos de nieve fuertes",
    "light showers of ice pellets": "chubascos de granizo ligeros",
    "moderate or heavy showers of ice pellets": "chubascos de granizo fuertes",
    "patchy light rain with thunder": "lluvia ligera con tormenta",
    "moderate or heavy rain with thunder": "tormentas con lluvia fuerte",
    "patchy light snow with thunder": "nieve ligera con tormenta",
    "moderate or heavy snow with thunder": "tormentas con nieve fuerte",
    "haze": "calima",
    "rain": "lluvia",
    "snow": "nieve",
    "drizzle": "llovizna",
    "thunderstorm": "tormenta",
    "windy": "viento",
    "fair": "buen tiempo",
}

WEATHER_TRANSLATIONS_FR = {
    "sunny": "ensoleillé",
    "clear": "ciel dégagé",
    "partly cloudy": "partiellement nuageux",
    "cloudy": "nuageux",
    "overcast": "couvert",
    "mist": "brume",
    "fog": "brouillard",
    "light rain": "pluie légère",
    "heavy rain": "forte pluie",
    "rain": "pluie",
    "snow": "neige",
    "thunderstorm": "orage",
}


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
                raw_desc = curr["weatherDesc"][0]["value"]
                desc = raw_desc

                # Prefer description in the user's language if available in API response
                lang_key = f"lang_{lang}" if lang != "en" else "weatherDesc"
                if lang != "en" and lang_key in curr and curr[lang_key]:
                    api_val = curr[lang_key][0].get("value")
                    if api_val:
                        desc = api_val

                # Fallback to local translation dictionary
                if lang == "es":
                    desc = WEATHER_TRANSLATIONS_ES.get(raw_desc.strip().lower(), WEATHER_TRANSLATIONS_ES.get(desc.strip().lower(), desc))
                elif lang == "fr":
                    desc = WEATHER_TRANSLATIONS_FR.get(raw_desc.strip().lower(), WEATHER_TRANSLATIONS_FR.get(desc.strip().lower(), desc))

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
