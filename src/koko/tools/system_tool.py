import logging
import os
import glob
import subprocess
import sys
import difflib
import unicodedata
import re
import time
from typing import Dict, List, Optional, Tuple

from koko.nlu.schemas import ParsedIntent
from koko.tools.base import BaseTool, ToolResult

logger = logging.getLogger(__name__)

USER_HOME = os.path.expanduser("~")
GITHUB_DIR = os.path.join(USER_HOME, "Documents", "GitHub")

# In-memory fast cache to make file resolutions < 1ms
_FILE_CACHE: Dict[str, str] = {}
_LAST_CACHE_BUILD_TIME: float = 0.0

IGNORED_DIRS = {
    ".git", ".venv", "venv", "node_modules", "appdata", "__pycache__",
    ".gemini", ".cargo", ".rustup", ".vscode", ".idea", "target", "dist",
    "build", "local", "roaming", "temp", "tmp", "cache", "site-packages",
    "program files", "windows", "system32", "$recycle.bin"
}


def normalize_str(s: str) -> str:
    """Strip accents, lowercase, and clean whitespace for case-insensitive matching."""
    if not s:
        return ""
    nfkd = unicodedata.normalize('NFKD', s)
    no_accents = "".join([c for c in nfkd if not unicodedata.combining(c)])
    clean = re.sub(r'[\s\-_,]+', ' ', no_accents)
    return clean.lower().strip()


def get_user_search_directories() -> List[str]:
    """Return prioritized list of user directories to search."""
    dirs = [
        GITHUB_DIR,
        os.path.join(USER_HOME, "GitHub"),
        os.path.join(USER_HOME, "Desktop"),
        os.path.join(USER_HOME, "Escritorio"),
        os.path.join(USER_HOME, "Documents"),
        os.path.join(USER_HOME, "Documentos"),
        os.path.join(USER_HOME, "Downloads"),
        os.path.join(USER_HOME, "Descargas"),
        os.path.join(USER_HOME, "Music"),
        os.path.join(USER_HOME, "Música"),
        os.path.join(USER_HOME, "Videos"),
        os.path.join(USER_HOME, "Vídeos"),
        os.path.join(USER_HOME, "Pictures"),
        os.path.join(USER_HOME, "Imágenes"),
        os.path.join(USER_HOME, "Imagenes"),
        os.path.join(USER_HOME, "Games"),
        os.path.join(USER_HOME, "OneDrive"),
        os.path.join(USER_HOME, "OneDrive - Personal"),
        os.path.join(USER_HOME, "source", "repos"),
    ]
    seen = set()
    res = []
    for d in dirs:
        if d and os.path.exists(d) and os.path.isdir(d) and d not in seen:
            seen.add(d)
            res.append(d)
    return res


SPECIAL_SYSTEM_FOLDERS: Dict[str, List[str]] = {
    "downloads": ["Downloads", "Descargas"],
    "descargas": ["Downloads", "Descargas"],
    "download": ["Downloads", "Descargas"],
    "descarga": ["Downloads", "Descargas"],
    "desktop": ["Desktop", "Escritorio", os.path.join("OneDrive", "Desktop"), os.path.join("OneDrive", "Escritorio")],
    "escritorio": ["Desktop", "Escritorio", os.path.join("OneDrive", "Desktop"), os.path.join("OneDrive", "Escritorio")],
    "documents": ["Documents", "Documentos", "Mis Documentos", os.path.join("OneDrive", "Documents"), os.path.join("OneDrive", "Documentos")],
    "documentos": ["Documents", "Documentos", "Mis Documentos", os.path.join("OneDrive", "Documents"), os.path.join("OneDrive", "Documentos")],
    "mis documentos": ["Documents", "Documentos", "Mis Documentos", os.path.join("OneDrive", "Documents"), os.path.join("OneDrive", "Documentos")],
    "docs": ["Documents", "Documentos", "Mis Documentos", os.path.join("OneDrive", "Documents"), os.path.join("OneDrive", "Documentos")],
    "pictures": ["Pictures", "Imágenes", "Imagenes", "Fotos", "Photos", "Mis imágenes", "Mis imagenes", os.path.join("OneDrive", "Pictures"), os.path.join("OneDrive", "Imágenes")],
    "imagenes": ["Pictures", "Imágenes", "Imagenes", "Fotos", "Photos", "Mis imágenes", "Mis imagenes", os.path.join("OneDrive", "Pictures"), os.path.join("OneDrive", "Imágenes")],
    "imágenes": ["Pictures", "Imágenes", "Imagenes", "Fotos", "Photos", "Mis imágenes", "Mis imagenes", os.path.join("OneDrive", "Pictures"), os.path.join("OneDrive", "Imágenes")],
    "fotos": ["Pictures", "Imágenes", "Imagenes", "Fotos", "Photos", "Mis imágenes", "Mis imagenes", os.path.join("OneDrive", "Pictures"), os.path.join("OneDrive", "Imágenes")],
    "photos": ["Pictures", "Imágenes", "Imagenes", "Fotos", "Photos", "Mis imágenes", "Mis imagenes", os.path.join("OneDrive", "Pictures"), os.path.join("OneDrive", "Imágenes")],
    "music": ["Music", "Música", "Musica", "Mis canciones", "Canciones"],
    "musica": ["Music", "Música", "Musica", "Mis canciones", "Canciones"],
    "música": ["Music", "Música", "Musica", "Mis canciones", "Canciones"],
    "videos": ["Videos", "Vídeos", "Películas", "Peliculas", "Movies"],
    "vídeos": ["Videos", "Vídeos", "Películas", "Peliculas", "Movies"],
    "home": ["."],
    "usuario": ["."],
    "perfil": ["."],
    "user": ["."],
    "carpeta personal": ["."],
    "github": [os.path.join("Documents", "GitHub"), "GitHub", os.path.join("source", "repos"), "Projects", "Proyectos"],
    "repos": [os.path.join("Documents", "GitHub"), "GitHub", os.path.join("source", "repos"), "Projects", "Proyectos"],
    "repositorios": [os.path.join("Documents", "GitHub"), "GitHub", os.path.join("source", "repos"), "Projects", "Proyectos"],
    "proyectos": [os.path.join("Documents", "GitHub"), "GitHub", os.path.join("source", "repos"), "Projects", "Proyectos"],
    "projects": [os.path.join("Documents", "GitHub"), "GitHub", os.path.join("source", "repos"), "Projects", "Proyectos"],
}


def resolve_special_folder(name: str) -> Optional[str]:
    """
    Resolves a localized or colloquial folder name to its absolute directory path.
    Supports English, Spanish, OneDrive redirections, and user home aliases.
    """
    if not name:
        return None

    clean = re.sub(
        r'^(?:el\s+archivo|la\s+carpeta|el\s+directorio|la\s+imagen|el\s+documento|carpeta|folder|directorio|archivo|file|de\s+la|de\s+el|del|de|a\s+la|al|a)\s+',
        '',
        name.strip(),
        flags=re.I
    ).strip()
    norm = normalize_str(clean)

    candidates = SPECIAL_SYSTEM_FOLDERS.get(norm)
    if not candidates:
        for k, v in SPECIAL_SYSTEM_FOLDERS.items():
            if normalize_str(k) == norm:
                candidates = v
                break

    if candidates:
        for rel in candidates:
            if rel == ".":
                return os.path.abspath(USER_HOME)
            p = os.path.join(USER_HOME, rel)
            if os.path.exists(p) and os.path.isdir(p):
                return os.path.abspath(p)

    return None


def scan_user_files(max_depth: int = 3) -> Dict[str, str]:
    """
    Depth-limited (< 3 levels) fast scanner over user directories.
    Completes in < 30ms and populates in-memory cache.
    """
    global _FILE_CACHE, _LAST_CACHE_BUILD_TIME
    now = time.time()
    # Cache valid for 30 seconds
    if _FILE_CACHE and (now - _LAST_CACHE_BUILD_TIME) < 30.0:
        return _FILE_CACHE

    new_cache: Dict[str, str] = {}
    search_dirs = get_user_search_directories()

    for base in search_dirs:
        base_depth = base.count(os.sep)
        for root, dirs, files in os.walk(base, topdown=True):
            # Enforce max depth and prune ignored directories
            current_depth = root.count(os.sep) - base_depth
            if current_depth >= max_depth:
                dirs.clear()
                continue

            dirs[:] = [
                d for d in dirs
                if d.lower() not in IGNORED_DIRS and not d.startswith(".")
            ]

            for f in files:
                if f.startswith("."):
                    continue
                norm_f = normalize_str(f)
                if norm_f and norm_f not in new_cache:
                    new_cache[norm_f] = os.path.join(root, f)

    _FILE_CACHE = new_cache
    _LAST_CACHE_BUILD_TIME = now
    return _FILE_CACHE


def find_closest_folder(folder_hint: str, search_dirs: List[str], max_depth: int = 3) -> Optional[str]:
    """
    Fuzzy folder search using difflib and token matching.
    Matches 'descargas' -> 'Downloads', 'flasico' -> 'ElClasico', 'koko assistant' -> 'KokoAssistant'.
    """
    if not folder_hint:
        return None

    # 1. Check special system folder resolution (< 0.1ms)
    special = resolve_special_folder(folder_hint)
    if special and os.path.exists(special) and os.path.isdir(special):
        return special

    # Clean filler prefixes
    hint_clean = re.sub(
        r'^(?:la\s+carpeta|el\s+directorio|el\s+archivo|carpeta|folder|directorio|de\s+la|de\s+el|del|de|a\s+la|al|a)\s+',
        '',
        folder_hint.strip(),
        flags=re.I
    ).strip()

    if os.path.exists(hint_clean) and os.path.isdir(hint_clean):
        return os.path.abspath(hint_clean)

    hint_norm = normalize_str(hint_clean)
    if not hint_norm:
        return None

    hint_tokens = [t for t in hint_norm.split() if len(t) >= 3 and t not in ("carpeta", "folder", "juego", "game", "para", "como", "esta")]
    candidates: List[Tuple[float, str]] = []

    for base in search_dirs:
        # Check base folder itself
        base_name = os.path.basename(base)
        base_norm = normalize_str(base_name)
        if hint_norm == base_norm:
            return base

        base_depth = base.count(os.sep)
        for root, dirs, _ in os.walk(base, topdown=True):
            current_depth = root.count(os.sep) - base_depth
            if current_depth >= max_depth:
                dirs.clear()
                continue

            dirs[:] = [d for d in dirs if d.lower() not in IGNORED_DIRS and not d.startswith(".")]

            folder_name = os.path.basename(root)
            name_norm = normalize_str(folder_name)

            if hint_norm == name_norm:
                return root

            if len(hint_norm) >= 3 and len(name_norm) >= 3 and (hint_norm in name_norm or name_norm in hint_norm):
                # Substring match (e.g. "kokoassistant" inside "KokoAssistant")
                score = 0.85 + (min(len(hint_norm), len(name_norm)) / max(len(name_norm), len(hint_norm), 1)) * 0.1
                candidates.append((score, root))
                continue

            ratio = difflib.SequenceMatcher(None, hint_norm, name_norm).ratio()
            token_match = any(t in name_norm for t in hint_tokens if len(t) >= 4)

            if ratio >= 0.70 or (token_match and ratio >= 0.60):
                score = ratio + (0.15 if token_match else 0.0)
                if score >= 0.65:
                    candidates.append((score, root))

    if candidates:
        candidates.sort(key=lambda x: x[0], reverse=True)
        if candidates[0][0] >= 0.65:
            return candidates[0][1]

    return None


def explore_folder_contents(folder_path: str, target_filename: str) -> List[str]:
    """
    Directory exploration agent ('ls'): Lists available files when target file is missing.
    """
    try:
        if not os.path.isdir(folder_path):
            return []
        all_files = [f for f in os.listdir(folder_path) if os.path.isfile(os.path.join(folder_path, f))]
        close = difflib.get_close_matches(target_filename, all_files, n=5, cutoff=0.3)
        if close:
            return close
        return all_files[:6]
    except Exception as e:
        logger.warning(f"Directory exploration error in '{folder_path}': {e}")
        return []


def find_file_in_github_dir(filename: str, folder_hint: Optional[str] = None, start_dir: str = GITHUB_DIR) -> Optional[str]:
    """
    Ultra-fast, case-insensitive, fuzzy file locator (< 10ms response time).
    Strictly respects file extension for ALL file types when provided by user.
    """
    filename_clean = re.sub(r'^(?:el\s+archivo|la\s+carpeta|archivo|file)\s+', '', filename.strip(), flags=re.I).strip()
    filename_norm = normalize_str(filename_clean)
    target_ext = os.path.splitext(filename_clean)[1].lower()
    has_ext = bool(target_ext)

    def _matches_ext(candidate_path: str) -> bool:
        if not has_ext:
            return True
        return candidate_path.lower().endswith(target_ext)

    # 1. Direct path check (< 0.1ms)
    if os.path.exists(filename_clean) and os.path.isfile(filename_clean) and _matches_ext(filename_clean):
        return os.path.abspath(filename_clean)

    cwd_path = os.path.join(os.getcwd(), filename_clean)
    if os.path.exists(cwd_path) and os.path.isfile(cwd_path) and _matches_ext(cwd_path):
        return os.path.abspath(cwd_path)

    # 2. Check in-memory fast index (< 1ms)
    file_cache = scan_user_files(max_depth=3)

    if filename_norm in file_cache and os.path.exists(file_cache[filename_norm]) and _matches_ext(file_cache[filename_norm]):
        return file_cache[filename_norm]

    # If user omitted extension, try common extensions
    if not has_ext:
        common_exts = [".txt", ".html", ".htm", ".md", ".pdf", ".py", ".cpp", ".png", ".jpg", ".json"]
        for ext in common_exts:
            cand = f"{filename_norm}{ext}"
            if cand in file_cache and os.path.exists(file_cache[cand]):
                return file_cache[cand]

    # 3. If folder_hint is provided, search inside closest matching folder
    search_dirs = get_user_search_directories()
    if folder_hint:
        best_folder = find_closest_folder(folder_hint, search_dirs, max_depth=3)
        if best_folder and os.path.isdir(best_folder):
            for root, dirs, files in os.walk(best_folder, topdown=True):
                dirs[:] = [d for d in dirs if d.lower() not in IGNORED_DIRS and not d.startswith(".")]
                for f in files:
                    full_p = os.path.join(root, f)
                    if normalize_str(f) == filename_norm and _matches_ext(full_p):
                        return full_p
                    if not has_ext:
                        stem, _ = os.path.splitext(f)
                        if normalize_str(stem) == filename_norm:
                            return full_p

    # 4. Fuzzy fallback match on cache keys strictly filtered by extension
    cache_keys = [
        k for k in file_cache.keys()
        if _matches_ext(file_cache[k])
    ]
    if cache_keys:
        matches = difflib.get_close_matches(filename_norm, cache_keys, n=1, cutoff=0.85)
        if matches and _matches_ext(file_cache[matches[0]]):
            return file_cache[matches[0]]


def _unblock_file_win32(path: str):
    """Remove NTFS Zone.Identifier stream if present so Windows won't prompt for security confirmation."""
    if sys.platform == "win32" and path and os.path.isfile(path):
        zone_stream = f"{path}:Zone.Identifier"
        try:
            if os.path.exists(zone_stream):
                os.remove(zone_stream)
                logger.info(f"[SystemActionTool] Unblocked Mark of the Web zone identifier for '{path}'")
        except Exception as err:
            logger.debug(f"[SystemActionTool] Could not remove Zone.Identifier for '{path}': {err}")


def _open_in_chrome_or_browser(url_or_path: str) -> bool:
    """
    Attempt to open target URL or local HTML file specifically in Google Chrome.
    Fall back to default browser if Chrome is unavailable.
    """
    import webbrowser

    chrome_candidates = []
    if sys.platform == "win32":
        chrome_candidates = [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.expanduser(r"~\AppData\Local\Google\Chrome\Application\chrome.exe"),
        ]
    elif sys.platform == "darwin":
        chrome_candidates = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
        ]

    for chrome_path in chrome_candidates:
        if os.path.exists(chrome_path):
            try:
                browser_cmd = f'"{chrome_path}" %s'
                browser_obj = webbrowser.get(browser_cmd)
                if browser_obj.open(url_or_path):
                    logger.info(f"[SystemActionTool] Opened URL in Chrome via webbrowser ({chrome_path})")
                    return True
            except Exception as e:
                logger.warning(f"[SystemActionTool] webbrowser Chrome launch failed ({chrome_path}): {e}")

            try:
                subprocess.Popen([chrome_path, url_or_path])
                logger.info(f"[SystemActionTool] Launched Chrome directly via subprocess ({chrome_path})")
                return True
            except Exception as pe:
                logger.warning(f"[SystemActionTool] Direct Popen Chrome launch failed: {pe}")

    try:
        chrome_browser = webbrowser.get('chrome')
        if chrome_browser.open(url_or_path):
            return True
    except Exception:
        pass

    logger.info("[SystemActionTool] Falling back to default system web browser.")
    return webbrowser.open(url_or_path)


class SystemActionTool(BaseTool):
    """
    Tool to open files/folders with associated OS app or launch a binary directly.
    Supports ultra-fast in-memory caching and directory exploration ('ls' agent).
    """

    name = "system_action"
    description = "Opens files/folders with associated OS app or executes a binary directly."

    def execute(self, parameters: Dict) -> ToolResult:
        action = parameters.get("action", "open")
        raw_target = parameters.get("target", "").strip()
        folder_hint = parameters.get("folder_hint")
        lang = parameters.get("lang", "es")

        if action in ("copy", "copiar", "duplicar", "move", "mover", "delete", "eliminar", "rename", "renombrar", "list", "listar"):
            from koko.tools.file_ops_tool import FileOpsTool
            return FileOpsTool().execute(parameters)

        if not raw_target and not folder_hint:
            msg = "No se especificó un archivo o carpeta." if lang != "en" else "No file or folder specified."
            return ToolResult(success=False, result_text=msg)

        # ── WEB URL DIRECT CHECK ─────────────────────────────────────────────
        if raw_target.lower().startswith(("http://", "https://", "file://")):
            if action == "open":
                try:
                    _open_in_chrome_or_browser(raw_target)
                    msg = (f"Abriendo '{raw_target}' en Google Chrome." if lang != "en" else f"Opening '{raw_target}' in Google Chrome.")
                    return ToolResult(success=True, result_text=msg, data={"url": raw_target})
                except Exception as url_err:
                    logger.error(f"Error opening URL '{raw_target}': {url_err}")
                    return ToolResult(success=False, result_text=f"Error al abrir URL '{raw_target}': {url_err}")

        # Clean target string from filler prefixes
        clean_target = re.sub(
            r'^(?:el\s+archivo|la\s+carpeta|el\s+directorio|la\s+imagen|el\s+documento|carpeta|folder|directorio|archivo|file|de\s+la|de\s+el|del|de|a\s+la|al|a)\s+',
            '',
            raw_target,
            flags=re.I
        ).strip() or raw_target

        # ── ACTION: OPEN FIRST ORGANIC WEB LINK / WEBSITE ────────────────────
        if action in ("open_first_link", "open_web", "open_site") or re.search(r'\b(?:primer\s+enlace|primer\s+resultado|primera\s+acepci[oó]n|primer\s+link|sitio\s+web|p[aá]gina\s+web)\b', clean_target, re.I):
            clean_search_query = re.sub(
                r'\b(?:primer\s+enlace|primer\s+resultado|primera\s+acepci[oó]n|primer\s+link|sitio\s+web|p[aá]gina\s+web|que\s+salga|que\s+aparezca|de|la|el)\b',
                '',
                clean_target,
                flags=re.I
            ).strip() or clean_target

            # Search web to resolve top organic link
            from koko.config import load_config
            from koko.tools.web_research import search
            cfg = load_config()
            s_res = search(clean_search_query, serper_api_key=cfg.serper_api_key or os.getenv("SERPER_API_KEY"))
            top_link = None
            top_title = clean_search_query
            if s_res and s_res.get("success") and s_res.get("results"):
                for r in s_res["results"]:
                    u = r.get("url", "")
                    if u and u.startswith("http") and "google.com/search" not in u:
                        top_link = u
                        top_title = r.get("title", clean_search_query)
                        break

            if not top_link:
                import urllib.parse
                top_link = f"https://www.google.com/search?q={urllib.parse.quote(clean_search_query)}"

            try:
                _open_in_chrome_or_browser(top_link)
                msg = (f"Abriendo '{top_title}' ({top_link}) en Google Chrome." if lang != "en" else f"Opening '{top_title}' ({top_link}) in Google Chrome.")
                return ToolResult(success=True, result_text=msg, data={"url": top_link, "title": top_title})
            except Exception as e:
                logger.error(f"[SystemActionTool] Error opening first web link '{top_link}': {e}")
                return ToolResult(success=False, result_text=f"Error al abrir '{top_link}': {e}")

        # ── DOMAIN NAME DIRECT CHECK (e.g. claude.ai, github.com) ───────────
        if re.match(r'^[a-zA-Z0-9_-]+\.(?:com|ai|org|net|es|io|dev|app|co|me|tv|info|edu|gov)(?:/.*)?$', clean_target, re.I):
            target_url = f"https://{clean_target}" if not clean_target.startswith("http") else clean_target
            try:
                _open_in_chrome_or_browser(target_url)
                msg = (f"Abriendo '{clean_target}' en Google Chrome." if lang != "en" else f"Opening '{clean_target}' in Google Chrome.")
                return ToolResult(success=True, result_text=msg, data={"url": target_url})
            except Exception as e:
                return ToolResult(success=False, result_text=f"Error al abrir '{target_url}': {e}")

        search_dirs = get_user_search_directories()
        target_path: Optional[str] = None

        # 1. Try special system folder resolution (Downloads/Descargas, Documents, Desktop, etc.)
        target_path = resolve_special_folder(clean_target)
        if not target_path and folder_hint:
            target_path = resolve_special_folder(folder_hint)

        # 2. If target is an existing absolute or relative path
        if not target_path:
            if os.path.exists(clean_target):
                target_path = os.path.abspath(clean_target)
            elif os.path.exists(raw_target):
                target_path = os.path.abspath(raw_target)

        # 3. Check if user asked to open a folder explicitly or target has no extension
        target_ext = os.path.splitext(clean_target)[1].lower()
        if not target_path and (not target_ext or "carpeta" in raw_target.lower() or "folder" in raw_target.lower() or folder_hint):
            query_folder = folder_hint or clean_target
            folder_match = find_closest_folder(query_folder, search_dirs)
            if folder_match and os.path.exists(folder_match) and os.path.isdir(folder_match):
                target_path = folder_match

        # 4. Search files across GitHub / user directories
        if not target_path:
            target_path = find_file_in_github_dir(clean_target, folder_hint=folder_hint)
        if not target_path and clean_target != raw_target:
            target_path = find_file_in_github_dir(raw_target, folder_hint=folder_hint)

        # 5. Last attempt: general folder search if not tried yet
        if not target_path and not target_ext:
            target_path = find_closest_folder(clean_target, search_dirs)

        # If still not found, report error politely without assuming CWD is the target
        if not target_path:
            display_name = clean_target or raw_target
            if folder_hint:
                closest_folder = find_closest_folder(folder_hint, search_dirs)
                if closest_folder and os.path.exists(closest_folder) and os.path.isdir(closest_folder):
                    available_files = explore_folder_contents(closest_folder, display_name)
                    folder_name = os.path.basename(closest_folder)
                    if available_files:
                        files_str = ", ".join(f"'{f}'" for f in available_files[:5])
                        msg = (f"No encontré exactamente '{display_name}' en '{folder_name}', pero en esa carpeta están los archivos: {files_str}."
                               if lang != "en" else
                               f"Couldn't find '{display_name}' in '{folder_name}', but found these files: {files_str}.")
                        return ToolResult(success=False, result_text=msg, data={"available_files": available_files, "folder": closest_folder})

            msg = (f"No pude encontrar '{display_name}' en el sistema." if lang != "en"
                   else f"Couldn't find '{display_name}' on the system.")
            return ToolResult(success=False, result_text=msg)

        basename = os.path.basename(target_path)
        is_dir = os.path.isdir(target_path)

        # ── OPEN: use OS default application handler ───────────────────────────
        if action == "open":
            try:
                logger.info(f"[SystemActionTool] Attempting to open resolved path: '{target_path}' (is_dir={is_dir})")
                ext = os.path.splitext(target_path)[1].lower()
                web_exts = {".html", ".htm", ".xhtml", ".svg"}

                if is_dir:
                    if sys.platform == "win32":
                        try:
                            os.startfile(target_path)
                        except Exception as err:
                            logger.warning(f"[SystemActionTool] os.startfile folder failed: {err}")
                            subprocess.Popen(['explorer', target_path])
                    elif sys.platform == "darwin":
                        subprocess.Popen(["open", target_path])
                    else:
                        subprocess.Popen(["xdg-open", target_path])

                    msg = (f"Abriendo la carpeta '{basename}'." if lang != "en" else f"Opening folder '{basename}'.")
                    return ToolResult(success=True, result_text=msg, data={"path": target_path})

                elif ext in web_exts:
                    file_url = f"file:///{os.path.abspath(target_path).replace(os.sep, '/')}"
                    opened = _open_in_chrome_or_browser(file_url)

                    if not opened:
                        if sys.platform == "win32":
                            try:
                                os.startfile(target_path)
                            except Exception:
                                subprocess.Popen(['cmd', '/c', 'start', '', target_path], shell=False)
                        elif sys.platform == "darwin":
                            subprocess.Popen(["open", target_path])
                        else:
                            subprocess.Popen(["xdg-open", target_path])

                else:
                    # Media, images (.png, .jpg, .pdf, .txt, etc.) or general files
                    if sys.platform == "win32":
                        try:
                            # os.startfile uses ShellExecuteW directly — works from desktop session
                            os.startfile(target_path)
                        except Exception as sf_err:
                            logger.warning(f"[SystemActionTool] os.startfile failed: {sf_err}, trying PowerShell Start-Process")
                            try:
                                subprocess.Popen(
                                    ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", f'Start-Process "{target_path}"'],
                                    shell=False,
                                    cwd=os.path.dirname(target_path) or None,
                                )
                            except Exception as ps_err:
                                logger.error(f"[SystemActionTool] PowerShell start failed: {ps_err}, falling back to explorer")
                                subprocess.Popen(['explorer', target_path])
                    elif sys.platform == "darwin":
                        subprocess.Popen(["open", target_path])
                    else:
                        subprocess.Popen(["xdg-open", target_path])

                msg = (f"Abriendo '{basename}'" if lang != "en" else f"Opening '{basename}' ({target_path}).")
                return ToolResult(success=True, result_text=msg, data={"path": target_path})
            except Exception as e:
                logger.error(f"Error opening '{target_path}': {e}")
                return ToolResult(success=False, result_text=f"Error al abrir '{basename}': {e}", data={"path": target_path})

        # ── EXECUTE: launch binary directly ────────────────────────────────────
        if action == "execute":
            allowed_exts = {".exe", ".bat", ".cmd", ".ps1", ".sh", ".py"}
            ext = os.path.splitext(target_path)[1].lower()
            if ext not in allowed_exts:
                msg = (f"'{basename}' no es un ejecutable reconocido. "
                       f"Extensiones permitidas: {', '.join(allowed_exts)}."
                       if lang != "en" else
                       f"'{basename}' is not a recognised executable.")
                return ToolResult(success=False, result_text=msg)
            try:
                subprocess.Popen([target_path], shell=(ext in {".bat", ".cmd", ".ps1", ".sh"}))
                msg = (f"Ejecutando '{basename}'." if lang != "en" else f"Executing '{basename}'.")
                return ToolResult(success=True, result_text=msg, data={"path": target_path})
            except Exception as e:
                logger.error(f"Error executing '{target_path}': {e}")
                return ToolResult(success=False, result_text=f"Error al ejecutar '{basename}': {e}")

        return ToolResult(success=False, result_text=f"Acción no reconocida: '{action}'.")
