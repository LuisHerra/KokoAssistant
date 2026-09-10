import logging
from typing import Any, Dict
import urllib.request
import json

from koko.extensions.base import BaseExtension, ExtensionConfigField, ExtensionMetadata

logger = logging.getLogger(__name__)


class NotionExtension(BaseExtension):
    metadata = ExtensionMetadata(
        id="notion_notes",
        name="Notion & Notas",
        description="Captura notas rápidas, ideas y tareas directamente en tu espacio de trabajo de Notion o archivo de notas.",
        icon="FileText",
        category="productivity",
        version="1.0.0",
        author="Koko Team",
        config_fields=[
            ExtensionConfigField(
                name="api_key",
                label="Notion Integration Token",
                type="password",
                description="Token de integración secreta de Notion (secret_...)",
                required=False,
            ),
            ExtensionConfigField(
                name="database_id",
                label="ID de Base de Datos",
                type="text",
                description="ID de la base de datos o página de Notion donde guardar las notas",
                required=False,
            ),
            ExtensionConfigField(
                name="local_notes_file",
                label="Ruta de Notas Locales (Fallback)",
                type="text",
                default="~/Documents/koko_notes.md",
                description="Archivo Markdown local donde guardar notas si no se usa API",
                required=False,
            ),
        ],
        voice_triggers=[
            "apunta en notion", "guarda esta nota", "nota rápida", "anota que",
            "crea una tarea en notion", "apunta que"
        ],
    )

    def test_connection(self) -> Dict[str, Any]:
        api_key = self.config.get("api_key")
        if not api_key:
            return {"success": True, "message": "Modo archivo local de notas activo (sin API de Notion)."}

        try:
            req = urllib.request.Request(
                "https://api.notion.com/v1/users/me",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Notion-Version": "2022-06-28",
                    "User-Agent": "KokoAssistant/2.0",
                },
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode())
                name = data.get("name", "Usuario Notion")
                return {"success": True, "message": f"Conectado a Notion como '{name}'."}
        except Exception as e:
            return {"success": False, "message": f"Error de conexión con Notion: {e}"}

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        content = parameters.get("content") or parameters.get("note") or parameters.get("text") or parameters.get("title")
        if not content:
            return {"success": False, "message": "No se indicó el contenido de la nota."}

        api_key = self.config.get("api_key")
        db_id = self.config.get("database_id")

        if api_key and db_id:
            return self._create_notion_page(api_key, db_id, content)

        # Local markdown notes fallback
        return self._append_local_note(content)

    def _create_notion_page(self, api_key: str, db_id: str, content: str) -> Dict[str, Any]:
        try:
            payload = {
                "parent": {"database_id": db_id},
                "properties": {
                    "Name": {
                        "title": [
                            {"text": {"content": content[:100]}}
                        ]
                    }
                },
            }
            req = urllib.request.Request(
                "https://api.notion.com/v1/pages",
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Notion-Version": "2022-06-28",
                    "Content-Type": "application/json",
                    "User-Agent": "KokoAssistant/2.0",
                },
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status in (200, 201):
                    return {"success": True, "message": f"Nota guardada en Notion: '{content[:60]}...'"}
            return {"success": False, "message": "Respuesta inesperada de Notion."}
        except Exception as e:
            logger.warning(f"[NotionExtension] Cloud note failed ({e}), falling back to local note.")
            return self._append_local_note(content)

    def _append_local_note(self, content: str) -> Dict[str, Any]:
        import datetime
        import os
        from pathlib import Path

        path_str = self.config.get("local_notes_file", "~/Documents/koko_notes.md")
        notes_path = Path(os.path.expanduser(path_str))
        try:
            notes_path.parent.mkdir(parents=True, exist_ok=True)
            now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            with open(notes_path, "a", encoding="utf-8") as f:
                f.write(f"\n- **[{now_str}]** {content}")
            return {
                "success": True,
                "message": f"Nota añadida a tus notas locales ({notes_path.name}): '{content}'.",
            }
        except Exception as e:
            return {"success": False, "message": f"Error al guardar nota local: {e}"}

    def get_nlu_prompt_snippet(self) -> str:
        return (
            "- 'notion_notes': Crear notas o tareas y consultar páginas en Notion.\n"
            "  * Crear nota: {\"action\": \"create\", \"content\": \"<texto_nota_o_$output>\"}\n"
            "  * Buscar notas: {\"action\": \"search\", \"query\": \"<termino>\"}"
        )
