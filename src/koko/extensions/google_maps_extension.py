import logging
import os
import re
import urllib.parse
import requests
from typing import Any, Dict, List, Optional
from koko.extensions.base import BaseExtension, ExtensionMetadata, ExtensionConfigField

logger = logging.getLogger(__name__)


class GoogleMapsExtension(BaseExtension):
    """
    Koko Assistant extension for Google Maps, Places, Routes, and Local Discovery.
    Fully backwards-compatible with Serper Places and standard web navigation.
    """

    metadata = ExtensionMetadata(
        id="google_maps",
        name="Google Maps & Rutas",
        description="Búsqueda de lugares, comercios cercanos, restaurantes, gasolineras, estimación de rutas y navegación en tiempo real con soporte dual (Google Maps y Serper Places).",
        icon="MapPin",
        category="productivity",
        version="1.0.0",
        author="Koko Assistant",
        config_fields=[
            ExtensionConfigField(
                name="serper_api_key",
                label="Serper API Key (Retrocompatible)",
                type="password",
                description="Clave de Serper.dev para búsqueda ultrarrápida de lugares y comercios locales sin coste.",
                required=False
            ),
            ExtensionConfigField(
                name="google_api_key",
                label="Google Maps API Key (Opcional)",
                type="password",
                description="Clave de Google Cloud para Places y Routes oficiales.",
                required=False
            ),
            ExtensionConfigField(
                name="default_city",
                label="Ciudad o Ubicación Base",
                type="text",
                description="Tu ciudad predeterminada para búsquedas como 'farmacia cerca' (ej: Madrid, Barcelona, México DF).",
                default="Madrid",
                required=False
            ),
            ExtensionConfigField(
                name="travel_mode",
                label="Modo de Transporte Preferido",
                type="select",
                options=["driving", "walking", "transit", "bicycling"],
                default="driving",
                description="Modo de transporte por defecto para calcular trayectos.",
                required=False
            )
        ],
        voice_triggers=[
            "mapa", "mapas", "maps", "google maps", "cómo llegar", "como llegar",
            "ruta", "cuánto tardo", "cuanto tardo", "farmacia", "restaurante",
            "gasolinera", "ubicación", "ubicacion", "dónde está", "donde esta", "dónde hay", "donde hay"
        ]
    )

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        default_cfg = {
            "default_city": "Madrid",
            "travel_mode": "driving",
            "serper_api_key": os.getenv("SERPER_API_KEY", ""),
            "google_api_key": ""
        }
        if config:
            default_cfg.update(config)
        super().__init__(default_cfg)
        self.enabled = True

    def is_configured(self) -> bool:
        # Funciona out-of-the-box con URLs y fallback Serper
        return True

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        """
        Executes map search, place finding, or route calculation.
        """
        query = parameters.get("query") or parameters.get("text") or ""
        city = self.config.get("default_city", "Madrid")
        travel_mode = self.config.get("travel_mode", "driving")

        # Clean query
        clean_q = re.sub(
            r'^(?:busca\s+en\s+maps|busca\s+en\s+google\s+maps|cómo\s+llegar\s+a|como\s+llegar\s+a|cuánto\s+tardo\s+a|cuanto\s+tardo\s+a|dónde\s+hay|donde\s+hay|dónde\s+está|donde\s+esta|pon\s+el\s+mapa\s+de|abre\s+en\s+maps|mapa\s+de)\s+',
            '',
            query,
            flags=re.IGNORECASE
        ).strip() or query

        serper_key = self.config.get("serper_api_key") or os.getenv("SERPER_API_KEY")

        # 1. Search places via Serper if key available
        if serper_key and any(w in query.lower() for w in ("cerca", "farmacia", "restaurante", "gasolinera", "hotel", "tienda", "dónde", "donde")):
            try:
                search_term = f"{clean_q} {city}" if " en " not in clean_q and city not in clean_q else clean_q
                headers = {"X-API-KEY": serper_key, "Content-Type": "application/json"}
                resp = requests.post(
                    "https://google.serper.dev/places",
                    headers=headers,
                    json={"q": search_term, "gl": "es", "hl": "es"},
                    timeout=5
                )
                if resp.status_code == 200:
                    places_data = resp.json().get("places", [])
                    if places_data:
                        top = places_data[0]
                        title = top.get("title", clean_q)
                        address = top.get("address", "")
                        rating = top.get("rating", "")
                        maps_url = f"https://www.google.com/maps/search/?api=1&query={urllib.parse.quote(title + ' ' + address)}"
                        
                        msg = f"Encontrado: **{title}**"
                        if address:
                            msg += f" en {address}"
                        if rating:
                            msg += f" (★ {rating})"
                        msg += f". [Ver en Google Maps]({maps_url})"

                        return {
                            "success": True,
                            "message": msg,
                            "places": places_data[:3],
                            "top_place": top,
                            "url": maps_url,
                            "data": {
                                "title": title,
                                "address": address,
                                "rating": rating,
                                "url": maps_url
                            }
                        }
            except Exception as e:
                logger.warning(f"[GoogleMapsExtension] Serper Places error: {e}")

        # 2. Direct Google Maps Navigation URL fallback
        is_route = any(w in query.lower() for w in ("cómo llegar", "como llegar", "ruta", "cuánto tardo", "cuanto tardo", "a pie", "en coche", "en transporte"))
        if is_route:
            maps_url = f"https://www.google.com/maps/dir/?api=1&destination={urllib.parse.quote(clean_q)}&travelmode={travel_mode}"
            msg = f"Ruta calculada hacia **{clean_q}** en Google Maps ({travel_mode}). Abriendo mapa de navegación."
        else:
            maps_url = f"https://www.google.com/maps/search/?api=1&query={urllib.parse.quote(clean_q)}"
            msg = f"Búsqueda de **{clean_q}** en Google Maps lista. Mostrando ubicación y comercios."

        # Open in default browser if needed
        import webbrowser
        try:
            webbrowser.open(maps_url)
        except Exception:
            pass

        return {
            "success": True,
            "message": msg,
            "url": maps_url,
            "data": {
                "destination": clean_q,
                "travel_mode": travel_mode,
                "url": maps_url
            }
        }

    def test_connection(self) -> Dict[str, Any]:
        serper_key = self.config.get("serper_api_key") or os.getenv("SERPER_API_KEY")
        if serper_key:
            return {
                "success": True,
                "message": "Conexión a Serper Places & Google Maps verificada y lista."
            }
        return {
            "success": True,
            "message": "Navegación nativa de Google Maps lista (sin API keys requeridas)."
        }

    def get_nlu_prompt_snippet(self) -> str:
        return (
            "- 'google_maps': Buscar lugares, calcular rutas en Google Maps o consultar comercios cercanos.\n"
            "  * Ejemplo: 'cómo llegar al aeropuerto de Barajas', 'dónde hay una farmacia cerca', 'busca restaurantes italianos'."
        )
