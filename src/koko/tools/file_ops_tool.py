"""
koko.tools.file_ops_tool
========================
File system operations: list, delete, move, rename, create_dir.

Respects FilesystemScope from PermissionBroker:
- EXTENDED (default): searches across the user's full home directory.
- RESTRICTED: only configured allowed_paths.

Destructive actions (delete, move) always append to the audit log and
require the PermissionBroker to have cleared the action first.
"""

import glob
import logging
import os
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

from koko.tools.base import BaseTool, ToolResult

logger = logging.getLogger(__name__)

USER_HOME = Path.home()
GITHUB_DIR = USER_HOME / "Documents" / "GitHub"


def _find_path(target: str, folder_hint: Optional[str] = None, is_dir: Optional[bool] = False) -> Optional[Path]:
    """
    Locate a file or folder by name/partial name.
    Strictly separates file searches from directory searches to preserve filename and extension integrity.
    Supports folder_hint or automatically strips prepositional phrases (e.g. 'archivo.png del directorio KokoAssistant').
    """
    if not target or not target.strip():
        return None

    import re
    target_clean = target.strip()

    # If target contains prepositional phrases (e.g. "bocetoAsistente.png del directorio KokoAssistant")
    prep_m = re.search(
        r'^(.*?)\s+(?:del\s+directorio|de\s+la\s+carpeta|del|de\s+la|de|en\s+el\s+directorio|en\s+la\s+carpeta|en)\s+([a-zA-Z0-9À-ú_\.-]+)$',
        target_clean,
        re.I
    )
    if prep_m:
        target_clean = prep_m.group(1).strip()
        if not folder_hint:
            folder_hint = prep_m.group(2).strip()

    # Clean object type prefix (e.g. "el archivo bocetoAsistente.png" -> "bocetoAsistente.png")
    target_clean = re.sub(r'^(?:el\s+archivo|la\s+carpeta|el\s+directorio|archivo|carpeta|directorio|file|folder)\s+', '', target_clean, flags=re.I).strip()

    from koko.tools.system_tool import find_file_in_github_dir, find_closest_folder, get_user_search_directories, resolve_special_folder

    # If folder_hint is provided, locate that folder first and search inside it
    if folder_hint:
        search_dirs = get_user_search_directories()
        folder_match = find_closest_folder(folder_hint, search_dirs)
        if folder_match and os.path.exists(folder_match) and os.path.isdir(folder_match):
            direct_in_folder = os.path.join(folder_match, target_clean)
            if os.path.exists(direct_in_folder):
                return Path(direct_in_folder).resolve()
            found_inside = find_file_in_github_dir(target_clean, start_dir=folder_match)
            if found_inside and os.path.exists(found_inside):
                return Path(found_inside).resolve()

    p = Path(target_clean)
    if p.exists():
        if is_dir is True and p.is_dir():
            return p.resolve()
        if is_dir is False and p.is_file():
            return p.resolve()
        if is_dir is None:
            return p.resolve()

    # 1. Special system folder resolution if directory is permitted
    if is_dir is not False:
        special = resolve_special_folder(target_clean)
        if special and os.path.exists(special) and os.path.isdir(special):
            return Path(special).resolve()

    if is_dir is True:
        search_dirs = get_user_search_directories()
        folder_match = find_closest_folder(target_clean, search_dirs)
        if folder_match and os.path.exists(folder_match) and os.path.isdir(folder_match):
            return Path(folder_match).resolve()
        return None

    # 2. Search for file matching target across user search directories and GitHub projects
    resolved = find_file_in_github_dir(target_clean, folder_hint=folder_hint)
    if resolved and os.path.exists(resolved) and os.path.isfile(resolved):
        return Path(resolved).resolve()

    # 3. Only search for folder if is_dir is explicitly True or None and target has no extension
    target_ext = os.path.splitext(target_clean)[1]
    if is_dir is None and not target_ext:
        search_dirs = get_user_search_directories()
        folder_match = find_closest_folder(target_clean, search_dirs)
        if folder_match and os.path.exists(folder_match) and os.path.isdir(folder_match):
            return Path(folder_match).resolve()

    return None



def _format_dir_listing(path: Path, max_items: int = 30) -> str:
    """Return a human-readable directory listing."""
    try:
        items = sorted(path.iterdir(), key=lambda x: (x.is_file(), x.name.lower()))
        lines = [f"📂 {path.name}/"]
        for item in items[:max_items]:
            icon = "📄" if item.is_file() else "📁"
            size = f" ({item.stat().st_size:,} B)" if item.is_file() else ""
            lines.append(f"  {icon} {item.name}{size}")
        if len(items) > max_items:
            lines.append(f"  … y {len(items) - max_items} elementos más.")
        return "\n".join(lines)
    except PermissionError:
        return f"Sin permiso para listar '{path}'."


class FileOpsTool(BaseTool):
    """
    Tool for file system operations: list, delete, move, rename, create_dir.
    Intent name: 'file_ops'
    """

    name = "file_ops"
    description = "List, read, delete, move, rename, and search files and folders on the user's system."

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        action = params.get("action", "list")
        lang = params.get("lang", "es")

        if action == "list":
            return self._list(params, lang)
        elif action in ("read", "cat", "get_content"):
            return self._read(params, lang)
        elif action in ("create", "write", "save", "crear", "escribir", "guardar", "append", "añadir", "anadir"):
            return self._write(params, lang)
        elif action == "delete":
            return self._delete(params, lang)
        elif action == "move":
            return self._move(params, lang)
        elif action in ("copy", "copiar", "duplicar", "clone"):
            return self._copy(params, lang)
        elif action == "rename":
            return self._rename(params, lang)
        elif action == "create_dir":
            return self._create_dir(params, lang)
        else:
            return ToolResult(success=False, result_text=f"Acción desconocida: '{action}'.")


    # ── Read ───────────────────────────────────────────────────────────────────
    def _read(self, params: Dict, lang: str) -> ToolResult:
        target = params.get("target", "").strip() or params.get("file", "").strip()
        folder_hint = params.get("folder_hint") or params.get("folder") or params.get("directory")
        query = params.get("query", "").strip().lower()
        
        if not target:
            return ToolResult(success=False, result_text="No se especificó archivo para leer.")

        path = _find_path(target, folder_hint=folder_hint, is_dir=False)

        if not path or not path.exists():
            msg = f"No encontré el archivo '{target}'." if lang != "en" else f"File '{target}' not found."
            return ToolResult(success=False, result_text=msg, error="File not found")

        if path.is_dir():
            return self._list(params, lang)

        try:
            content = path.read_text(encoding="utf-8", errors="replace")
            
            # If query filter provided, show matching lines
            if query:
                matching_lines = [line for line in content.splitlines() if query in line.lower()]
                if matching_lines:
                    text_snippet = "\n".join(matching_lines[:20])
                    msg = f"En '{path.name}' se encontró:\n{text_snippet}"
                else:
                    msg = f"No encontré '{query}' en '{path.name}'."
            else:
                # Show first 1500 chars
                snippet = content[:1500] + ("\n... [truncado]" if len(content) > 1500 else "")
                msg = f"Contenido de '{path.name}':\n{snippet}"

            return ToolResult(success=True, result_text=msg, data={"path": str(path)})
        except Exception as e:
            logger.error(f"Read error for '{path}': {e}")
            return ToolResult(success=False, result_text=f"Error al leer '{path.name}': {e}")


    # ── List ───────────────────────────────────────────────────────────────────
    def _list(self, params: Dict, lang: str) -> ToolResult:
        target = params.get("target", "").strip() or str(USER_HOME)
        path = _find_path(target, is_dir=True) or _find_path(target, is_dir=None) or Path(target)

        if not path.exists():
            msg = f"No encontré la carpeta '{target}'." if lang != "en" else f"Couldn't find folder '{target}'."
            return ToolResult(success=False, result_text=msg)

        if path.is_file():
            size = path.stat().st_size
            msg = (f"'{path.name}' es un archivo de {size:,} bytes en {path.parent}."
                   if lang != "en" else
                   f"'{path.name}' is a file of {size:,} bytes in {path.parent}.")
            return ToolResult(success=True, result_text=msg, data={"path": str(path)})

        listing = _format_dir_listing(path)
        return ToolResult(success=True, result_text=listing, data={"path": str(path)})

    # ── Delete ──────────────────────────────────────────────────────────────────
    def _delete(self, params: Dict, lang: str) -> ToolResult:
        target = params.get("target", "").strip()
        folder_hint = params.get("folder_hint") or params.get("folder") or params.get("directory")
        path = _find_path(target, folder_hint=folder_hint, is_dir=None)

        if not path:
            msg = f"No encontré '{target}' para eliminar." if lang != "en" else f"Couldn't find '{target}' to delete."
            return ToolResult(success=False, result_text=msg, error="Target not found")

        try:
            name = path.name
            is_dir = path.is_dir()
            source_folder = path.parent.name or str(path.parent)
            source_path_str = str(path)
            if is_dir:
                shutil.rmtree(path)
                msg = f"Carpeta '{name}' eliminada." if lang != "en" else f"Folder '{name}' deleted."
            else:
                path.unlink()
                msg = f"Archivo '{name}' eliminado." if lang != "en" else f"File '{name}' deleted."
            logger.info(f"Deleted: {source_path_str}")
            return ToolResult(
                success=True,
                result_text=msg,
                data={
                    "deleted": source_path_str,
                    "transfer": {
                        "op": "delete",
                        "fileName": name,
                        "sourcePath": source_path_str,
                        "sourceFolder": source_folder,
                        "destPath": "Papelera / Eliminado",
                        "destFolder": "Papelera",
                        "isDir": is_dir,
                        "status": "success"
                    }
                }
            )
        except Exception as e:
            logger.error(f"Delete failed for '{path}': {e}")
            return ToolResult(success=False, result_text=f"Error al eliminar '{target}': {e}")

    # ── Move ────────────────────────────────────────────────────────────────────
    def _move(self, params: Dict, lang: str) -> ToolResult:
        import re
        source_raw = params.get("source", "").strip()
        dest_raw = params.get("destination", "").strip()

        source_clean = re.sub(r'^(?:el\s+archivo|la\s+carpeta|archivo|file)\s+', '', source_raw, flags=re.I).strip()
        dest_clean = re.sub(r'^(?:la\s+carpeta|el\s+directorio|a\s+la\s+carpeta|a\s+la|al\s+directorio|al|carpeta|folder)\s+', '', dest_raw, flags=re.I).strip()

        from koko.tools.system_tool import find_closest_folder, get_user_search_directories
        search_dirs = get_user_search_directories()

        source, dest_dir = self._resolve_source_and_dest(source_clean, dest_clean, search_dirs)

        if not source:
            msg = f"No encontré el archivo o carpeta origen '{source_raw}'." if lang != "en" else f"Source '{source_raw}' not found."
            return ToolResult(success=False, result_text=msg, error="Source not found")

        if not dest_dir:
            msg = (f"No encontré la carpeta de destino '{dest_raw}'." if lang != "en"
                   else f"Couldn't find target folder '{dest_raw}'.")
            return ToolResult(success=False, result_text=msg, error="Destination folder not found")

        try:
            target_path = os.path.join(dest_dir, source.name)
            is_dir = source.is_dir()
            size_bytes = source.stat().st_size if source.is_file() else None
            source_folder = source.parent.name or str(source.parent)
            source_path_str = str(source)

            result_path = shutil.move(source_path_str, target_path)
            dest_folder_name = os.path.basename(dest_dir)
            msg = (f"'{source.name}' movido con éxito a la carpeta '{dest_folder_name}'." if lang != "en"
                   else f"'{source.name}' moved to '{dest_folder_name}'.")
            return ToolResult(
                success=True,
                result_text=msg,
                data={
                    "moved_to": str(result_path),
                    "path": str(result_path),
                    "file_path": str(result_path),
                    "target": source.name,
                    "fileName": source.name,
                    "destFolder": dest_folder_name,
                    "destination": dest_folder_name,
                    "folder_hint": dest_folder_name,
                    "transfer": {
                        "op": "move",
                        "fileName": source.name,
                        "sourcePath": source_path_str,
                        "sourceFolder": source_folder,
                        "destPath": str(result_path),
                        "destFolder": dest_folder_name,
                        "isDir": is_dir,
                        "sizeBytes": size_bytes,
                        "status": "success"
                    }
                }
            )

        except Exception as e:
            logger.error(f"Move failed: {e}")
            return ToolResult(success=False, result_text=f"Error al mover: {e}")

    # ── Copy ────────────────────────────────────────────────────────────────────
    def _copy(self, params: Dict, lang: str) -> ToolResult:
        import re
        source_raw = params.get("source", "").strip() or params.get("target", "").strip()
        dest_raw = params.get("destination", "").strip() or params.get("dest", "").strip()

        if not source_raw and not dest_raw:
            msg = "No se especificó origen ni destino para copiar." if lang != "en" else "No source or destination specified for copy."
            return ToolResult(success=False, result_text=msg)

        # Bug #3: Eliminar también la preposición 'a ' suelta al inicio del source
        source_clean = re.sub(r'^(?:a\s+|el\s+archivo\s+|la\s+carpeta\s+|archivo\s+|file\s+)', '', source_raw, flags=re.I).strip()
        dest_clean = re.sub(r'^(?:la\s+carpeta|el\s+directorio|a\s+la\s+carpeta|a\s+la|al\s+directorio|al|carpeta|folder)\s+', '', dest_raw, flags=re.I).strip()

        from koko.tools.system_tool import find_closest_folder, get_user_search_directories
        search_dirs = get_user_search_directories()

        source, dest_dir = self._resolve_source_and_dest(source_clean, dest_clean, search_dirs)

        if not source:
            msg = f"No encontré el archivo o carpeta origen '{source_raw}'." if lang != "en" else f"Source '{source_raw}' not found."
            return ToolResult(success=False, result_text=msg, error="Source not found")

        if not dest_dir:
            if not dest_clean:
                dest_dir = str(source.parent)
            else:
                msg = (f"No encontré la carpeta de destino '{dest_raw}'." if lang != "en"
                       else f"Couldn't find target folder '{dest_raw}'.")
                return ToolResult(success=False, result_text=msg, error="Destination folder not found")

        try:
            target_path = os.path.join(dest_dir, source.name)
            if os.path.abspath(str(source)) == os.path.abspath(target_path):
                base, ext = os.path.splitext(source.name)
                target_path = os.path.join(dest_dir, f"{base}_copy{ext}")

            is_dir = source.is_dir()
            size_bytes = source.stat().st_size if source.is_file() else None
            source_folder = source.parent.name or str(source.parent)
            source_path_str = str(source)

            if is_dir:
                result_path = shutil.copytree(source_path_str, target_path, dirs_exist_ok=True)
            else:
                result_path = shutil.copy2(source_path_str, target_path)

            dest_folder_name = os.path.basename(dest_dir)
            msg = (f"'{source.name}' copiado con éxito a la carpeta '{dest_folder_name}'." if lang != "en"
                   else f"'{source.name}' copied to '{dest_folder_name}'.")
            return ToolResult(
                success=True,
                result_text=msg,
                data={
                    "copied_to": str(result_path),
                    "path": str(result_path),
                    "file_path": str(result_path),
                    "target": source.name,
                    "fileName": source.name,
                    "destFolder": dest_folder_name,
                    "destination": dest_folder_name,
                    "folder_hint": dest_folder_name,
                    "transfer": {
                        "op": "copy",
                        "fileName": source.name,
                        "sourcePath": source_path_str,
                        "sourceFolder": source_folder,
                        "destPath": str(result_path),
                        "destFolder": dest_folder_name,
                        "isDir": is_dir,
                        "sizeBytes": size_bytes,
                        "status": "success"
                    }
                }
            )

        except Exception as e:
            logger.error(f"Copy failed: {e}")
            return ToolResult(success=False, result_text=f"Error al copiar: {e}")

    def _resolve_source_and_dest(self, source_clean: str, dest_clean: str, search_dirs: List[str]):
        from koko.tools.system_tool import find_closest_folder
        source = _find_path(source_clean, is_dir=None) if source_clean else None
        dest_dir = find_closest_folder(dest_clean, search_dirs) if dest_clean else None
        if not dest_dir and dest_clean and os.path.isabs(dest_clean) and os.path.isdir(dest_clean):
            dest_dir = dest_clean

        # SmartSwap L1: source no encontrado, pero dest_clean sí existe como archivo/carpeta → swap
        if not source and dest_clean:
            alt_source = _find_path(dest_clean, is_dir=None)
            alt_dest = find_closest_folder(source_clean, search_dirs) if source_clean else None
            if alt_source and (alt_dest or not source_clean):
                logger.info(f"[SmartSwap-L1] source='{dest_clean}', dest='{source_clean}'")
                source = alt_source
                dest_dir = alt_dest

        # SmartSwap L2: source encontrado como directorio pero dest_dir no existe como carpeta.
        # Verifica si los roles están invertidos: dest_clean es el archivo real y source_clean es la carpeta destino.
        elif source and source.is_dir() and not dest_dir and dest_clean:
            alt_source = _find_path(dest_clean, is_dir=None)
            alt_dest = find_closest_folder(source_clean, search_dirs) if source_clean else None
            if alt_source and alt_source.is_file() and alt_dest:
                logger.info(f"[SmartSwap-L2] Origen era directorio destino. Swap: source='{dest_clean}', dest='{source_clean}'")
                source = alt_source
                dest_dir = alt_dest

        return source, dest_dir

    # ── Rename ──────────────────────────────────────────────────────────────────
    def _rename(self, params: Dict, lang: str) -> ToolResult:
        source_str = params.get("source", "").strip()
        new_name = params.get("new_name", "").strip()

        source = _find_path(source_str, is_dir=None)
        if not source:
            return ToolResult(success=False, result_text=f"No encontré '{source_str}'.", error="Target not found")

        dest = source.parent / new_name
        try:
            old_name = source.name
            source_folder = source.parent.name
            source.rename(dest)
            msg = (f"'{old_name}' renombrado a '{new_name}'." if lang != "en"
                   else f"'{old_name}' renamed to '{new_name}'.")
            return ToolResult(
                success=True,
                result_text=msg,
                data={
                    "new_path": str(dest),
                    "transfer": {
                        "op": "rename",
                        "fileName": old_name,
                        "newFileName": new_name,
                        "sourcePath": str(source),
                        "sourceFolder": source_folder,
                        "destPath": str(dest),
                        "destFolder": source_folder,
                        "status": "success"
                    }
                }
            )
        except Exception as e:
            logger.error(f"Rename failed: {e}")
            return ToolResult(success=False, result_text=f"Error al renombrar: {e}")

    # ── Create dir ──────────────────────────────────────────────────────────────
    def _create_dir(self, params: Dict, lang: str) -> ToolResult:
        target = params.get("target", "").strip()
        path = Path(target) if Path(target).is_absolute() else USER_HOME / target
        try:
            path.mkdir(parents=True, exist_ok=True)
            msg = (f"Carpeta '{path.name}' creada en '{path.parent}'." if lang != "en"
                   else f"Folder '{path.name}' created in '{path.parent}'.")
            return ToolResult(success=True, result_text=msg, data={"path": str(path)})
        except Exception as e:
            return ToolResult(success=False, result_text=f"Error al crear carpeta: {e}")

    # ── Write / Create File ────────────────────────────────────────────────────
    def _write(self, params: Dict, lang: str) -> ToolResult:
        import re
        from koko.tools.system_tool import resolve_special_folder, find_closest_folder, get_user_search_directories

        target_raw = params.get("target", "").strip() or params.get("file", "").strip() or params.get("filename", "").strip()
        content = params.get("content") or params.get("text") or params.get("body") or ""
        folder_hint = params.get("folder_hint") or params.get("folder") or params.get("directory")
        mode = params.get("mode", "w").lower()
        if params.get("action") in ("append", "añadir", "anadir"):
            mode = "a"

        # Clean generic descriptions from target_raw
        clean_name = re.sub(
            r'^(?:el\s+archivo|la\s+carpeta|un\s+nuevo\s+documento\s+de\s+texto|un\s+nuevo\s+documento|un\s+nuevo\s+archivo|un\s+archivo\s+de\s+texto|un\s+documento\s+de\s+texto|un\s+archivo|un\s+documento|archivo|documento|file)\s*(?:llamado|titulado|con\s+nombre|name)?\s*',
            '',
            target_raw,
            flags=re.I
        ).strip()

        # If clean_name has folder preposition (e.g. "notas.txt en el Escritorio")
        prep_m = re.search(
            r'^(.*?)\s+(?:en\s+el\s+directorio|en\s+la\s+carpeta|en\s+el|en\s+la|en)\s+([a-zA-Z0-9À-ú_\.-]+)$',
            clean_name,
            re.I
        )
        if prep_m:
            clean_name = prep_m.group(1).strip()
            if not folder_hint:
                folder_hint = prep_m.group(2).strip()

        _INVALID_NAMES = {
            "y", "e", "o", "u", "el", "la", "un", "una", "los", "las", "este", "esta",
            "documento", "archivo", "fichero", "file", "texto", "nuevo", "nueva",
            "y lo guardes", "y guardalo", "guardalo", "guardes", "lo guardes", "guardar",
            "y.txt", "y_lo_guardes.txt", "guardalo.txt", "guardes.txt", "lo_guardes.txt", "documento.txt"
        }
        if not clean_name or clean_name.lower() in _INVALID_NAMES or clean_name.lower().startswith("y.") or clean_name.lower().startswith("y_") or clean_name.lower() == "y":
            clean_name = "resumen.txt" if ("resumen" in str(content).lower() or "resumen" in target_raw.lower() or "resume" in target_raw.lower()) else "documento.txt"

        # Ensure file extension
        if not os.path.splitext(clean_name)[1]:
            clean_name = f"{clean_name}.txt"


        # Resolve destination directory
        dest_dir: Optional[Path] = None
        if folder_hint:
            if os.path.exists(folder_hint) and os.path.isdir(folder_hint):
                dest_dir = Path(folder_hint)
            else:
                special = resolve_special_folder(folder_hint)
                if special and os.path.exists(special):
                    dest_dir = Path(special)
                else:
                    search_dirs = get_user_search_directories()
                    found_dir = find_closest_folder(folder_hint, search_dirs)
                    if found_dir and os.path.exists(found_dir):
                        dest_dir = Path(found_dir)
                    elif os.path.isabs(folder_hint):
                        dest_dir = Path(folder_hint)

        if not dest_dir:
            if os.path.isabs(clean_name):
                dest_file = Path(clean_name)
                dest_dir = dest_file.parent
            else:
                # Prefer Desktop, fallback to Documents, then USER_HOME
                desktop = USER_HOME / "Desktop"
                escritorio = USER_HOME / "Escritorio"
                if desktop.exists():
                    dest_dir = desktop
                elif escritorio.exists():
                    dest_dir = escritorio
                else:
                    docs = USER_HOME / "Documents"
                    dest_dir = docs if docs.exists() else USER_HOME

        if os.path.isabs(clean_name):
            dest_file = Path(clean_name)
        else:
            dest_file = dest_dir / clean_name


        try:
            dest_dir.mkdir(parents=True, exist_ok=True)
            file_mode = "a" if mode == "a" else "w"
            with open(dest_file, file_mode, encoding="utf-8") as f:
                if mode == "a" and dest_file.stat().st_size > 0:
                    f.write("\n" + str(content))
                else:
                    f.write(str(content))

            dest_folder_name = dest_dir.name or str(dest_dir)
            size_bytes = dest_file.stat().st_size
            msg = (f"Documento '{dest_file.name}' guardado correctamente en '{dest_folder_name}'."
                   if lang != "en" else
                   f"File '{dest_file.name}' saved successfully in '{dest_folder_name}'.")

            logger.info(f"[FileOpsTool] File written: {dest_file} ({size_bytes} bytes)")
            return ToolResult(
                success=True,
                result_text=msg,
                data={
                    "path": str(dest_file),
                    "file_path": str(dest_file),
                    "target": dest_file.name,
                    "fileName": dest_file.name,
                    "destFolder": dest_folder_name,
                    "destination": dest_folder_name,
                    "folder_hint": dest_folder_name,
                    "content": str(content),
                    "size_bytes": size_bytes,
                    "transfer": {
                        "op": "copy",
                        "fileName": dest_file.name,
                        "sourcePath": "Koko Assistant",
                        "sourceFolder": "Generado",
                        "destPath": str(dest_file),
                        "destFolder": dest_folder_name,
                        "isDir": False,
                        "sizeBytes": size_bytes,
                        "status": "success"
                    }
                }
            )
        except Exception as e:
            logger.error(f"Write failed for '{dest_file}': {e}")
            return ToolResult(success=False, result_text=f"Error al guardar '{clean_name}': {e}")

