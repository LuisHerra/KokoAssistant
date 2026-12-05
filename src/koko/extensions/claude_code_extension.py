"""
Claude Code plugin: Koko hands programming tasks off to Claude Code.

"With Claude Code, in the KokoMusic repo fix the login" → Koko asks for
confirmation, launches Claude Code in that repo and shows progress in the island.
"""
from typing import Any, Dict

from koko.extensions.base import BaseExtension, ExtensionConfigField, ExtensionMetadata
from koko.integrations.claude_code import INSTALL_HINT, PERMISSION_MODES, default_projects_dir, find_claude


class ClaudeCodeExtension(BaseExtension):
    metadata = ExtensionMetadata(
        id="claude_code",
        name="Claude Code",
        description="Koko le pasa tareas de programación a Claude Code en tus repos y te enseña el progreso en la isla.",
        icon="Code",
        category="developer",
        version="1.0.0",
        author="Koko",
        config_fields=[
            ExtensionConfigField(name="projects_dir", label="Carpeta de proyectos", type="text",
                                 default=str(default_projects_dir()),
                                 description="Donde Koko busca el repo que nombras (ej. 'KokoMusic')"),
            ExtensionConfigField(name="permission_mode", label="Permisos de Claude Code", type="select",
                                 default="acceptEdits", options=list(PERMISSION_MODES),
                                 description="acceptEdits: edita archivos; plan: solo analiza y propone; default: lo más restrictivo"),
            ExtensionConfigField(name="model", label="Modelo (opcional)", type="text", default="",
                                 description="Vacío = el de tu Claude Code. Ej.: opus, sonnet"),
            ExtensionConfigField(name="claude_path", label="Ruta de claude (opcional)", type="text", default="",
                                 description="Solo si no está en el PATH"),
        ],
        voice_triggers=["con claude code, en el repo KokoMusic arregla el login", "dile a claude code que revise los tests"],
    )

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        return {"success": False, "message": "Pídeselo a Koko: «con Claude Code, en el repo X, haz Y»."}

    def test_connection(self) -> Dict[str, Any]:
        path = find_claude(self.config.get("claude_path", ""))
        if not path:
            return {"success": False, "message": INSTALL_HINT}
        import subprocess
        try:
            out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=20)
            ver = (out.stdout or out.stderr).strip().splitlines()[0] if (out.stdout or out.stderr) else "?"
            return {"success": out.returncode == 0, "message": f"Claude Code encontrado: {ver}"}
        except Exception as e:
            return {"success": False, "message": f"Claude Code no responde: {e}"}
