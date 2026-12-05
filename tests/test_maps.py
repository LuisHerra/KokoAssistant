from unittest.mock import patch

import pytest

from koko.integrations import maps


@pytest.mark.parametrize("text,expected", [
    ("¿Cómo llego a Atocha desde Sol?", {"kind": "route", "dest": "Atocha", "origin": "Sol", "mode": "car"}),
    ("como voy al Retiro andando", {"kind": "route", "dest": "Retiro", "origin": "", "mode": "foot"}),
    ("¿dónde hay una farmacia cerca?", {"kind": "near", "what": "farmacia"}),
    ("dónde está el Museo del Prado", {"kind": "place", "place": "Museo del Prado"}),
    ("qué tiempo hace", None),
])
def test_parse(text, expected):
    assert maps.parse_map_request(text) == expected


def test_google_url_route():
    url = maps.google_maps_url({"lat": 1.0, "lon": 2.0}, {"lat": 3.0, "lon": 4.0}, "foot")
    assert "dir/" in url and "travelmode=walking" in url and "origin=3.0%2C4.0" in url


def test_build_route_offline():
    sol = {"lat": 40.4169, "lon": -3.7035, "name": "Sol", "address": ""}
    atocha = {"lat": 40.4074, "lon": -3.6902, "name": "Atocha", "address": ""}
    rt = {"geometry": {"type": "LineString", "coordinates": [[-3.7035, 40.4169], [-3.6902, 40.4074]]},
          "distance_m": 3400, "duration_s": 2520, "mode": "foot"}
    with patch.object(maps, "geocode", side_effect=[sol, atocha]), \
         patch.object(maps, "ip_location", return_value=None), \
         patch.object(maps, "route", return_value=rt):
        out = maps.build_map({"kind": "route", "dest": "Atocha", "origin": "Sol", "mode": "foot"})
    assert "42 min andando" in out["text"]
    assert out["map"]["route"] == rt
    assert [m["kind"] for m in out["map"]["markers"]] == ["origin", "dest"]


def test_near_without_location_is_clear_error():
    with patch.object(maps, "ip_location", return_value=None):
        with pytest.raises(ValueError, match="ubicación base"):
            maps.build_map({"kind": "near", "what": "farmacia"})


def test_formatting():
    assert maps.fmt_distance(850) == "850 m"
    assert maps.fmt_distance(3400) == "3,4 km"
    assert maps.fmt_duration(2520) == "42 min"
    assert maps.fmt_duration(5400) == "1 h 30 min"
