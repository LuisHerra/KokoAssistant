"""
"Maps" plugin: map, places and routes inside the island (OpenStreetMap + OSRM, no API key).
On by default; it can be turned off in Plugins. Queries go out to OpenStreetMap and OSRM.
"""
from typing import Any, Dict, Optional

from koko.extensions.base import BaseExtension, ExtensionConfigField, ExtensionMetadata


class MapsExtension(BaseExtension):
    metadata = ExtensionMetadata(
        id="maps_island",
        name="Mapas",
        description="Mapas, sitios cercanos y rutas dentro de la isla. Usa OpenStreetMap y OSRM (sin clave); "
                    "las búsquedas se envían a esos servicios.",
        icon="Map",
        category="productivity",
        version="1.0.0",
        author="Koko",
        config_fields=[
            ExtensionConfigField(name="home", label="Ubicación base", type="text", default="",
                                 description="Ciudad o dirección desde la que calcular rutas y 'cerca'. Vacío = aproximada por tu IP"),
        ],
        voice_triggers=["¿cómo llego a Atocha?", "¿dónde hay una farmacia cerca?", "enséñame el Retiro en el mapa"],
    )

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        super().__init__(config)
        self.enabled = True  # built in: on unless the user turns it off

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        return {"success": False, "message": "Pregúntale a Koko: «¿cómo llego a …?»"}

    def test_connection(self) -> Dict[str, Any]:
        from koko.integrations.maps import geocode
        try:
            p = geocode(self.config.get("home") or "Puerta del Sol, Madrid")
            return {"success": bool(p), "message": f"OpenStreetMap responde: {p['name']}" if p else "Sin resultados."}
        except Exception as e:
            return {"success": False, "message": f"No hay conexión con OpenStreetMap: {e}"}
