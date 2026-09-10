import logging
from typing import Any, Callable, Dict, Optional

from koko.core.macro_manager import Macro, MacroManager
from koko.tools.base import BaseTool, ToolResult

logger = logging.getLogger(__name__)


class MacroTool(BaseTool):
    """
    Tool for managing and inspecting custom user macros in KokoAssistant.
    """

    name: str = "macro_control"
    description: str = "Crea, lista, elimina o ejecuta macros de comandos automatizados."

    def __init__(self, macro_manager: Optional[MacroManager] = None):
        self.macro_manager = macro_manager or MacroManager()

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        action = params.get("action", "list").lower().strip()
        lang = params.get("lang", "es")

        # ── 1. LIST MACROS ───────────────────────────────────────────────────
        if action in ("list", "listar", "show", "get_all"):
            macros = self.macro_manager.list_macros()
            if not macros:
                msg = "No tienes ningún macro configurado todavía." if lang != "en" else "You don't have any macros configured yet."
                return ToolResult(success=True, result_text=msg, data={"macros": []})

            lines = []
            for m in macros:
                status = "activo" if m.enabled else "desactivado"
                trig_str = ", ".join(f"'{t}'" for t in m.triggers[:3])
                lines.append(f"• {m.name} ({status}): al decir [{trig_str}] ejecuta {len(m.commands)} comandos.")

            if lang != "en":
                header = f"Tienes {len(macros)} macro{'s' if len(macros) > 1 else ''} disponible{'s' if len(macros) > 1 else ''}:\n"
            else:
                header = f"You have {len(macros)} macro{'s' if len(macros) > 1 else ''} available:\n"

            msg = header + "\n".join(lines)
            return ToolResult(
                success=True,
                result_text=msg,
                data={"macros": [m.model_dump() for m in macros]}
            )

        # ── 2. CREATE / ADD MACRO ────────────────────────────────────────────
        elif action in ("create", "add", "crear", "guardar"):
            name = params.get("name", "").strip()
            triggers = params.get("triggers", [])
            commands = params.get("commands", [])
            description = params.get("description", "")

            if isinstance(triggers, str):
                triggers = [t.strip() for t in triggers.split(",") if t.strip()]
            if isinstance(commands, str):
                commands = [c.strip() for c in commands.split(";") if c.strip()]

            if not name or not triggers or not commands:
                msg = "Faltan parámetros obligatorios (name, triggers, commands) para crear el macro." if lang != "en" else "Missing required parameters (name, triggers, commands) to create macro."
                return ToolResult(success=False, result_text=msg, error="Missing parameters")

            macro = self.macro_manager.add_macro(
                name=name,
                triggers=triggers,
                commands=commands,
                description=description
            )
            msg = f"Macro '{macro.name}' creado correctamente con {len(macro.commands)} comandos." if lang != "en" else f"Macro '{macro.name}' created successfully with {len(macro.commands)} commands."
            return ToolResult(success=True, result_text=msg, data=macro.model_dump())

        # ── 2.5 UPDATE / EDIT MACRO ──────────────────────────────────────────
        elif action in ("update", "edit", "modificar", "actualizar", "save"):
            name = params.get("name", "").strip()
            new_name = params.get("new_name")
            triggers = params.get("triggers")
            commands = params.get("commands")
            description = params.get("description")
            enabled = params.get("enabled")

            if isinstance(triggers, str):
                triggers = [t.strip() for t in triggers.split(",") if t.strip()]
            if isinstance(commands, str):
                commands = [c.strip() for c in commands.split(";") if c.strip()]

            if not name:
                msg = "Debes indicar el nombre del macro a actualizar." if lang != "en" else "You must specify the macro name to update."
                return ToolResult(success=False, result_text=msg, error="Missing macro name")

            macro = self.macro_manager.update_macro(
                name=name,
                new_name=new_name,
                triggers=triggers,
                commands=commands,
                description=description,
                enabled=enabled
            )
            if not macro:
                # If not exists, create it
                if triggers and commands:
                    macro = self.macro_manager.add_macro(
                        name=name,
                        triggers=triggers,
                        commands=commands,
                        description=description or ""
                    )
                else:
                    msg = f"No se encontró el macro '{name}' para actualizar." if lang != "en" else f"Macro '{name}' not found for update."
                    return ToolResult(success=False, result_text=msg, error="Macro not found")

            msg = f"Macro '{macro.name}' actualizado correctamente." if lang != "en" else f"Macro '{macro.name}' updated successfully."
            return ToolResult(success=True, result_text=msg, data=macro.model_dump())

        # ── 3. DELETE MACRO ──────────────────────────────────────────────────
        elif action in ("delete", "remove", "eliminar", "borrar"):
            name = params.get("name", "").strip()
            if not name:
                msg = "Debes indicar el nombre del macro a eliminar." if lang != "en" else "You must specify the macro name to delete."
                return ToolResult(success=False, result_text=msg, error="Missing macro name")

            deleted = self.macro_manager.delete_macro(name)
            if deleted:
                msg = f"Macro '{name}' eliminado con éxito." if lang != "en" else f"Macro '{name}' deleted successfully."
                return ToolResult(success=True, result_text=msg)
            else:
                msg = f"No se encontró ningún macro llamado '{name}'." if lang != "en" else f"No macro named '{name}' was found."
                return ToolResult(success=False, result_text=msg, error="Macro not found")

        # ── 4. RUN MACRO EXPLICITLY ──────────────────────────────────────────
        elif action in ("run", "execute", "ejecutar"):
            name = params.get("name", "").strip()
            macro = self.macro_manager.get_macro(name)
            if not macro:
                # Try finding by trigger
                macro = self.macro_manager.match_trigger(name)

            if not macro:
                msg = f"No se encontró el macro '{name}'." if lang != "en" else f"Macro '{name}' not found."
                return ToolResult(success=False, result_text=msg, error="Macro not found")

            msg = f"Ejecutando macro '{macro.name}' ({len(macro.commands)} acciones)." if lang != "en" else f"Executing macro '{macro.name}' ({len(macro.commands)} actions)."
            return ToolResult(
                success=True,
                result_text=msg,
                data={"macro": macro.model_dump(), "commands": macro.commands}
            )

        msg = f"Acción de macro desconocida: '{action}'." if lang != "en" else f"Unknown macro action: '{action}'."
        return ToolResult(success=False, result_text=msg, error="Invalid action")
