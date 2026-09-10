"""
koko.tools.notes_tool
=====================
Quick notes management tool for KokoAssistant.
Persists structured notes with tags, timestamps, and search in ~/.koko/notes.json.
Intent: 'note_control'
"""

import json
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from koko.tools.base import BaseTool, ToolResult

logger = logging.getLogger(__name__)

KOKO_DIR = Path.home() / ".koko"
NOTES_FILE = KOKO_DIR / "notes.json"


def _load_notes() -> List[Dict[str, Any]]:
    try:
        if NOTES_FILE.exists():
            with open(NOTES_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception as e:
        logger.warning(f"[NotesTool] Error loading notes: {e}")
    return []


def _save_notes(notes: List[Dict[str, Any]]) -> bool:
    try:
        KOKO_DIR.mkdir(parents=True, exist_ok=True)
        with open(NOTES_FILE, "w", encoding="utf-8") as f:
            json.dump(notes, f, indent=2, ensure_ascii=False)
        return True
    except Exception as e:
        logger.error(f"[NotesTool] Error saving notes: {e}")
        return False


class NotesTool(BaseTool):
    name = "note_control"
    description = "Manages quick personal notes: add, list, search, delete."

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        action = params.get("action", "list").lower().strip()
        text = params.get("text", "").strip()
        tag = params.get("tag", "general").strip()
        query = params.get("query", "").strip()

        notes = _load_notes()

        # ── 1. ADD ─────────────────────────────────────────────────────────────
        if action == "add":
            if not text:
                return ToolResult(
                    success=False,
                    result_text="No indicaste el contenido de la nota para guardar.",
                    error="Missing note text"
                )
            new_note = {
                "id": len(notes) + 1,
                "text": text,
                "tag": tag,
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            }
            notes.append(new_note)
            if _save_notes(notes):
                return ToolResult(
                    success=True,
                    result_text=f"Nota guardada: '{text}'.",
                    data=new_note
                )
            return ToolResult(success=False, result_text="Error al guardar la nota en disco.", error="Save error")

        # ── 2. LIST ────────────────────────────────────────────────────────────
        elif action == "list":
            if not notes:
                return ToolResult(success=True, result_text="No tienes ninguna nota guardada.")
            recent = notes[-5:]
            lines = [f"{i+1}. [{n.get('created_at', '')}] {n.get('text', '')}" for i, n in enumerate(recent)]
            total = len(notes)
            header = f"Tienes {total} nota(s). Últimas {len(recent)}:\n"
            return ToolResult(
                success=True,
                result_text=header + "\n".join(lines),
                data={"notes": notes}
            )

        # ── 3. SEARCH ──────────────────────────────────────────────────────────
        elif action == "search":
            search_term = query or text
            if not search_term:
                return ToolResult(success=False, result_text="Indica qué término buscar en tus notas.")
            matches = [
                n for n in notes
                if search_term.lower() in n.get("text", "").lower()
                or search_term.lower() in n.get("tag", "").lower()
            ]
            if not matches:
                return ToolResult(success=True, result_text=f"No encontré notas que contengan '{search_term}'.")
            lines = [f"• [{m.get('created_at', '')}] {m.get('text', '')}" for m in matches[:5]]
            return ToolResult(
                success=True,
                result_text=f"Encontré {len(matches)} nota(s) con '{search_term}':\n" + "\n".join(lines),
                data={"matches": matches}
            )

        # ── 4. DELETE ──────────────────────────────────────────────────────────
        elif action == "delete":
            del_term = query or text
            if not del_term or del_term.lower() in ("todas", "todo", "all"):
                _save_notes([])
                return ToolResult(success=True, result_text="Se han eliminado todas las notas.")
            orig_len = len(notes)
            notes = [n for n in notes if del_term.lower() not in n.get("text", "").lower()]
            deleted_count = orig_len - len(notes)
            _save_notes(notes)
            return ToolResult(
                success=True,
                result_text=f"Se eliminaron {deleted_count} nota(s) coincidentes con '{del_term}'."
            )

        return ToolResult(
            success=False,
            result_text=f"Acción de nota desconocida: '{action}'.",
            error="Unknown action"
        )
