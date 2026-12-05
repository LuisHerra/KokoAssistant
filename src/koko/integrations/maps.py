"""
Maps in the island (no API key): OpenStreetMap (Nominatim) to search and OSRM for routes.

parse_map_request("¿cómo llego a Atocha desde Sol?") → {"kind": "route", "dest": "Atocha", "origin": "Sol", ...}
build_map(req, home="Madrid") → MapData (center, markers, route) that the island draws.

Usage limits for public services: Nominatim ≤ 1 req/s with an identifiable User-Agent;
the OSRM demo is for light use. Queries go out to those services.
"""
from __future__ import annotations

import logging
import math
import re
import time
import urllib.parse
from typing import Any, Dict, List, Optional

import requests

logger = logging.getLogger(__name__)

UA = {"User-Agent": "KokoAssistant/2.0 (desktop assistant; github.com/LuisHerra/KokoAssistant)"}
NOMINATIM = "https://nominatim.openstreetmap.org/search"
OSRM = "https://router.project-osrm.org/route/v1"

_last_nominatim = 0.0


# ---------------------------------------------------------------- parsing
_MODE = [
    (r"\b(andando|a pie|caminando|paseando)\b", "foot"),
    (r"\b(en bici|bicicleta)\b", "bike"),
    (r"\b(en coche|conduciendo|en carro)\b", "car"),
]
_ROUTE = re.compile(
    r"(?:c[oó]mo\s+(?:llego|voy|ir|se\s+va|puedo\s+ir)|ruta|ll[eé]vame|indicaciones|direcciones)\s+(?:hasta|a|al|a\s+la|para)\s+(?P<dest>.+?)"
    r"(?:\s+desde\s+(?P<origin>.+?))?(?:\s+(?:andando|a pie|caminando|en bici|en bicicleta|en coche|conduciendo))?\s*[?.!]*$",
    re.I,
)
_NEAR = re.compile(r"(?:d[oó]nde\s+hay|busca(?:me)?|encuentra(?:me)?)\s+(?:unos|unas|una|un|alg[uú]n|alguna)?\s*(?P<what>.+?)\s+(?:cerca|por\s+aqu[ií]|cercan[oa]s?)\b", re.I)
_PLACE = re.compile(r"(?:d[oó]nde\s+(?:est[aá]|queda)|ens[eé][nñ]ame|mu[eé]strame|mapa\s+de|ver\s+en\s+el\s+mapa)\s+(?:el\s+|la\s+|los\s+|las\s+)?(?P<place>.+?)(?:\s+en\s+el\s+mapa)?\s*[?.!]*$", re.I)


def _mode(text: str) -> str:
    for pat, m in _MODE:
        if re.search(pat, text, re.I):
            return m
    return "car"


def parse_map_request(text: str) -> Optional[Dict[str, str]]:
    t = (text or "").strip()
    if not t:
        return None
    m = _ROUTE.search(t)
    if m:
        return {"kind": "route", "dest": m.group("dest").strip(" ,"), "origin": (m.group("origin") or "").strip(" ,"), "mode": _mode(t)}
    m = _NEAR.search(t)
    if m:
        return {"kind": "near", "what": m.group("what").strip(" ,")}
    m = _PLACE.search(t)
    if m and len(m.group("place")) > 1:
        return {"kind": "place", "place": m.group("place").strip(" ,")}
    return None


# ---------------------------------------------------------------- services
def _nominatim(params: Dict[str, Any]) -> List[Dict[str, Any]]:
    global _last_nominatim
    wait = 1.05 - (time.time() - _last_nominatim)
    if wait > 0:
        time.sleep(wait)  # usage policy: ≤ 1 req/s
    _last_nominatim = time.time()
    p = {"format": "jsonv2", "limit": 5, "accept-language": "es", **params}
    r = requests.get(NOMINATIM, params=p, headers=UA, timeout=10)
    r.raise_for_status()
    return r.json()


def geocode(query: str, near: Optional[Dict[str, float]] = None) -> Optional[Dict[str, Any]]:
    params: Dict[str, Any] = {"q": query}
    if near:  # prefer results close to the origin
        d = 0.35
        params.update(viewbox=f"{near['lon']-d},{near['lat']+d},{near['lon']+d},{near['lat']-d}")
    res = _nominatim(params)
    if not res:
        return None
    x = res[0]
    return {"lat": float(x["lat"]), "lon": float(x["lon"]), "name": x.get("name") or x.get("display_name", query).split(",")[0],
            "address": x.get("display_name", "")}


def search_near(what: str, center: Dict[str, float], radius_deg: float = 0.03) -> List[Dict[str, Any]]:
    d = radius_deg
    res = _nominatim({"q": what, "viewbox": f"{center['lon']-d},{center['lat']+d},{center['lon']+d},{center['lat']-d}", "bounded": 1, "limit": 8})
    out = []
    for x in res:
        lat, lon = float(x["lat"]), float(x["lon"])
        out.append({"lat": lat, "lon": lon, "name": x.get("name") or x.get("display_name", "").split(",")[0],
                    "address": x.get("display_name", ""), "distance_m": round(haversine(center["lat"], center["lon"], lat, lon))})
    return sorted(out, key=lambda m: m["distance_m"])


def route(a: Dict[str, float], b: Dict[str, float], mode: str = "car") -> Optional[Dict[str, Any]]:
    profile = {"car": "driving", "foot": "foot", "bike": "bike"}.get(mode, "driving")
    url = f"{OSRM}/{profile}/{a['lon']},{a['lat']};{b['lon']},{b['lat']}"
    r = requests.get(url, params={"overview": "full", "geometries": "geojson"}, headers=UA, timeout=12)
    if r.status_code != 200:
        return None
    data = r.json()
    if data.get("code") != "Ok" or not data.get("routes"):
        return None
    rt = data["routes"][0]
    dur = float(rt["duration"])
    # the public OSRM demo only has the car profile: estimate on foot/by bike from the distance
    if mode == "foot":
        dur = rt["distance"] / 1.35
    elif mode == "bike":
        dur = rt["distance"] / 4.2
    return {"geometry": rt["geometry"], "distance_m": round(rt["distance"]), "duration_s": round(dur), "mode": mode}


def haversine(lat1, lon1, lat2, lon2) -> float:
    R = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def ip_location() -> Optional[Dict[str, Any]]:
    """Approximate location from the IP (only if the user didn't set a base location)."""
    try:
        r = requests.get("https://ipapi.co/json/", headers=UA, timeout=6)
        j = r.json()
        if "latitude" in j:
            return {"lat": float(j["latitude"]), "lon": float(j["longitude"]), "name": j.get("city") or "Tu ubicación"}
    except Exception:
        pass
    return None


def google_maps_url(dest: Dict[str, Any], origin: Optional[Dict[str, Any]] = None, mode: str = "car") -> str:
    travel = {"car": "driving", "foot": "walking", "bike": "bicycling"}.get(mode, "driving")
    q = {"api": "1", "destination": f"{dest['lat']},{dest['lon']}", "travelmode": travel}
    if origin:
        q["origin"] = f"{origin['lat']},{origin['lon']}"
        return "https://www.google.com/maps/dir/?" + urllib.parse.urlencode(q)
    return "https://www.google.com/maps/search/?" + urllib.parse.urlencode({"api": "1", "query": f"{dest['lat']},{dest['lon']}"})


def fmt_distance(m: float) -> str:
    return f"{m/1000:.1f} km".replace(".", ",") if m >= 1000 else f"{int(m)} m"


def fmt_duration(s: float) -> str:
    mins = round(s / 60)
    return f"{mins // 60} h {mins % 60} min" if mins >= 60 else f"{max(1, mins)} min"


# ---------------------------------------------------------------- build the map
def build_map(req: Dict[str, str], home: str = "") -> Dict[str, Any]:
    """Returns {map: MapData, text: summary} or raises ValueError with a clear message."""
    base = geocode(home) if home else None
    base = base or ip_location()

    if req["kind"] == "place":
        p = geocode(req["place"], near=base)
        if not p:
            raise ValueError(f"No encuentro «{req['place']}» en el mapa.")
        return {"text": f"**{p['name']}**\n\n{p['address']}",
                "map": {"center": p, "zoom": 15, "markers": [{**p, "kind": "dest"}], "title": p["name"],
                        "url": google_maps_url(p)}}

    if req["kind"] == "near":
        if not base:
            raise ValueError("No sé dónde estás. Pon tu ubicación base en Ajustes → Plugins → Mapas.")
        found = search_near(req["what"], base)
        if not found:
            raise ValueError(f"No encuentro {req['what']} cerca.")
        lines = [f"- **{f['name']}** · {fmt_distance(f['distance_m'])}" for f in found[:5]]
        return {"text": f"Cerca de ti:\n\n" + "\n".join(lines),
                "map": {"center": base, "zoom": 15, "title": req["what"].capitalize(),
                        "markers": [{**base, "kind": "origin", "name": "Tú"}] + [{**f, "kind": "result"} for f in found[:8]],
                        "url": google_maps_url(found[0], base, "foot")}}

    # route
    origin = geocode(req["origin"], near=base) if req.get("origin") else base
    if not origin:
        raise ValueError("¿Desde dónde? Dime «… desde X» o pon tu ubicación base en el plugin Mapas.")
    dest = geocode(req["dest"], near=origin)
    if not dest:
        raise ValueError(f"No encuentro «{req['dest']}».")
    rt = route(origin, dest, req.get("mode", "car"))
    mode_txt = {"car": "en coche", "foot": "andando", "bike": "en bici"}[req.get("mode", "car")]
    text = (f"**{dest['name']}** · {fmt_duration(rt['duration_s'])} {mode_txt} ({fmt_distance(rt['distance_m'])})"
            if rt else f"**{dest['name']}**: no he podido calcular la ruta, te enseño dónde está.")
    return {"text": text,
            "map": {"center": dest, "zoom": 13, "title": dest["name"],
                    "markers": [{**origin, "kind": "origin"}, {**dest, "kind": "dest"}],
                    "route": rt, "url": google_maps_url(dest, origin, req.get("mode", "car"))}}
