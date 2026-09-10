import datetime
import json
import logging
from typing import Any, Dict, List
from pathlib import Path

from koko.extensions.base import BaseExtension, ExtensionConfigField, ExtensionMetadata

logger = logging.getLogger(__name__)

CALENDAR_STORE_PATH = Path.home() / ".koko" / "calendar.json"


class CalendarExtension(BaseExtension):
    metadata = ExtensionMetadata(
        id="calendar_agenda",
        name="Calendario y Agenda",
        description="Gestiona tu agenda, añade reuniones y consulta tus eventos del día por voz.",
        icon="Calendar",
        category="productivity",
        version="1.0.0",
        author="Koko Team",
        config_fields=[
            ExtensionConfigField(
                name="default_reminder_minutes",
                label="Minutos de Recordatorio por Defecto",
                type="number",
                default=15,
                required=False,
            ),
            ExtensionConfigField(
                name="ics_sync_url",
                label="URL de Sincronización iCal / ICS",
                type="url",
                description="Enlace público de tu calendario de Google / Outlook / Apple para sincronización",
                required=False,
            ),
        ],
        voice_triggers=[
            "qué tengo hoy", "agenda de hoy", "mis reuniones", "añade al calendario",
            "programa una reunión", "agenda para mañana", "eventos de hoy"
        ],
    )

    def _load_events(self) -> List[Dict[str, Any]]:
        try:
            if CALENDAR_STORE_PATH.exists():
                with open(CALENDAR_STORE_PATH, "r", encoding="utf-8") as f:
                    return json.load(f).get("events", [])
        except Exception:
            pass
        return []

    def _save_events(self, events: List[Dict[str, Any]]):
        try:
            CALENDAR_STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
            with open(CALENDAR_STORE_PATH, "w", encoding="utf-8") as f:
                json.dump({"events": events}, f, indent=2)
        except Exception as e:
            logger.warning(f"Failed to save calendar events: {e}")

    def test_connection(self) -> Dict[str, Any]:
        events = self._load_events()
        return {"success": True, "message": f"Calendario activo con {len(events)} eventos registrados."}

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        act = action.lower()
        if act in ("add", "crear", "schedule", "programar"):
            title = parameters.get("title") or parameters.get("event") or parameters.get("name")
            date_str = parameters.get("date") or parameters.get("when") or "hoy"
            time_str = parameters.get("time", "12:00")
            if not title:
                return {"success": False, "message": "Falta el título del evento a agendar."}

            events = self._load_events()
            new_event = {
                "id": str(len(events) + 1),
                "title": title,
                "date": date_str,
                "time": time_str,
                "created_at": datetime.datetime.now().isoformat(),
            }
            events.append(new_event)
            self._save_events(events)

            return {
                "success": True,
                "message": f"Evento '{title}' programado para {date_str} a las {time_str}.",
                "data": new_event,
            }

        elif act in ("list", "get", "agenda", "consultar", "hoy"):
            events = self._load_events()
            if not events:
                return {"success": True, "message": "No tienes eventos programados en tu agenda.", "data": {"events": []}}

            summary = [f"• {e.get('title')} ({e.get('date')} a las {e.get('time', 'todo el día')})" for e in events[-5:]]
            return {
                "success": True,
                "message": "Eventos en tu agenda:\n" + "\n".join(summary),
                "data": {"events": events},
            }

        return {"success": False, "message": f"Acción '{action}' no soportada en Calendario"}

    def get_nlu_prompt_snippet(self) -> str:
        return (
            "- 'calendar_agenda': Consultar agenda, reuniones y programar eventos.\n"
            "  * Consultar: {\"action\": \"list\", \"query\": \"hoy|mañana|semana\"}\n"
            "  * Añadir evento: {\"action\": \"add\", \"title\": \"<nombre_evento>\", \"date\": \"<fecha>\", \"time\": \"<hora>\"}"
        )
