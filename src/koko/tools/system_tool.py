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
    """Strip accents, lowercase, and clean whitespace/punctuation for case-insensitive matching."""
    if not s:
        return ""
    nfkd = unicodedata.normalize('NFKD', s)
    no_accents = "".join([c for c in nfkd if not unicodedata.combining(c)])
    clean = re.sub(r'[\s\-_,;:\.!?]+', ' ', no_accents)
    return clean.lower().strip()


def get_user_search_directories() -> List[str]:
    """Return prioritized list of user directories to search."""
    dev_roots: List[str] = []

    # 1. Parent of current working directory / repo
    try:
        cur_file_dir = os.path.abspath(os.path.dirname(__file__))
        repo_parent = os.path.abspath(os.path.join(cur_file_dir, "..", "..", "..", ".."))
        if os.path.exists(repo_parent) and os.path.isdir(repo_parent):
            dev_roots.append(repo_parent)
    except Exception:
        pass

    # 2. Check common development locations across Windows drives (D:, C:, E:, etc.)
    drives = ["D:\\", "C:\\", "E:\\", "F:\\"]
    sub_dev_folders = ["Github", "GitHub", "Repos", "repos", "Projects", "projects", "Proyectos", "proyectos", "Workspace", "workspace", "Dev", "dev"]
    for drv in drives:
        if os.path.exists(drv):
            for sub in sub_dev_folders:
                p = os.path.join(drv, sub)
                if os.path.exists(p) and os.path.isdir(p):
                    dev_roots.append(p)

    dirs = [
        *dev_roots,
        GITHUB_DIR,
        os.path.join(USER_HOME, "GitHub"),
        os.path.join(USER_HOME, "Documents", "GitHub"),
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
        if d and os.path.exists(d) and os.path.isdir(d) and d.lower() not in seen:
            seen.add(d.lower())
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

    # Disallow singular generic file terms from resolving to special system folders
    if norm in ("imagen", "foto", "archivo", "fichero", "documento", "video", "cancion", "audio", "texto", "pdf"):
        return None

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
    filename_clean = re.sub(r'^(?:el\s+archivo|la\s+carpeta|la\s+imagen|el\s+documento|archivo|file|imagen|foto|documento)\s+', '', filename.strip(), flags=re.I).strip() or filename.strip()
    filename_norm = normalize_str(filename_clean)
    target_ext = os.path.splitext(filename_clean)[1].lower()
    has_ext = bool(target_ext)

    IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".ico"}
    DOC_EXTS = {".txt", ".pdf", ".docx", ".doc", ".xlsx", ".csv", ".md", ".json"}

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

    search_dirs = get_user_search_directories()

    # 1.5 If folder_hint is provided, check direct join or search inside folder_hint
    if folder_hint:
        best_folder = resolve_special_folder(folder_hint) or find_closest_folder(folder_hint, search_dirs, max_depth=3)
        if best_folder and os.path.isdir(best_folder):
            # Direct join with filename_clean
            direct_hint_path = os.path.join(best_folder, filename_clean)
            if os.path.exists(direct_hint_path) and os.path.isfile(direct_hint_path) and _matches_ext(direct_hint_path):
                return os.path.abspath(direct_hint_path)

            # Check generic image or file request inside folder_hint
            if filename_norm in ("imagen", "foto", "la imagen", "la foto"):
                cands = []
                for root, dirs, files in os.walk(best_folder, topdown=True):
                    dirs[:] = [d for d in dirs if d.lower() not in IGNORED_DIRS and not d.startswith(".")]
                    for f in files:
                        ext = os.path.splitext(f)[1].lower()
                        if ext in IMAGE_EXTS:
                            full_p = os.path.join(root, f)
                            cands.append((os.path.getmtime(full_p), full_p))
                if cands:
                    cands.sort(key=lambda x: x[0], reverse=True)
                    return cands[0][1]

            # Search filename inside folder_hint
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

    # 2. Check in-memory fast index (< 1ms)
    file_cache = scan_user_files(max_depth=3)

    if filename_norm in file_cache and os.path.exists(file_cache[filename_norm]) and _matches_ext(file_cache[filename_norm]):
        return file_cache[filename_norm]

    # If user omitted extension and no folder_hint, try common extensions
    if not has_ext and not folder_hint:
        common_exts = [".png", ".jpg", ".jpeg", ".txt", ".html", ".htm", ".md", ".pdf", ".py", ".cpp", ".json"]
        for ext in common_exts:
            cand = f"{filename_norm}{ext}"
            if cand in file_cache and os.path.exists(file_cache[cand]):
                return file_cache[cand]

    # 3. Fuzzy fallback match on cache keys strictly filtered by extension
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


def find_windows_application(app_name: str) -> Optional[str]:
    """
    Locates installed Windows desktop applications, games (Epic Games, Steam),
    Start Menu shortcuts (.lnk), and registry App Paths.
    """
    if not app_name or sys.platform != "win32":
        return None

    import shutil
    import json
    norm = normalize_str(app_name).replace(".exe", "").strip()
    if not norm:
        return None

    # 0. Windows Built-in System Tools and Common Aliases
    SYSTEM_APP_ALIASES = {
        "recortes": "SnippingTool.exe",
        "herramienta de recortes": "SnippingTool.exe",
        "recorte": "SnippingTool.exe",
        "captura": "SnippingTool.exe",
        "capturas": "SnippingTool.exe",
        "snipping": "SnippingTool.exe",
        "snipping tool": "SnippingTool.exe",
        "calculadora": "calc.exe",
        "calc": "calc.exe",
        "bloc de notas": "notepad.exe",
        "notas": "notepad.exe",
        "notepad": "notepad.exe",
        "paint": "mspaint.exe",
        "dibujo": "mspaint.exe",
        "mspaint": "mspaint.exe",
        "administrador de tareas": "taskmgr.exe",
        "admin tareas": "taskmgr.exe",
        "taskmgr": "taskmgr.exe",
        "task manager": "taskmgr.exe",
        "explorador": "explorer.exe",
        "explorador de archivos": "explorer.exe",
        "terminal": "wt.exe",
        "windows terminal": "wt.exe",
        "cmd": "cmd.exe",
        "simbolo del sistema": "cmd.exe",
        "powershell": "powershell.exe",
        "panel de control": "control.exe",
        "control panel": "control.exe",
    }
    if norm in SYSTEM_APP_ALIASES:
        target_exe_name = SYSTEM_APP_ALIASES[norm]
        resolved_exe = shutil.which(target_exe_name)
        if resolved_exe:
            return resolved_exe
        sys32_cand = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", target_exe_name)
        if os.path.exists(sys32_cand):
            return sys32_cand

    # 1. Direct which on PATH
    which_p = shutil.which(app_name) or shutil.which(f"{norm}.exe")
    if which_p:
        return which_p

    # 2. Epic Games Manifests (Fortnite, Rocket League, Unreal Engine, Fall Guys, etc.)
    epic_manifests = glob.glob("C:/ProgramData/Epic/EpicGamesLauncher/Data/Manifests/*.item")
    for m in epic_manifests:
        try:
            with open(m, "r", encoding="utf-8") as f:
                d = json.load(f)
                disp = normalize_str(d.get("DisplayName") or d.get("AppName") or "")
                if norm == disp or norm in disp or disp in norm:
                    loc = d.get("InstallLocation")
                    exe = d.get("LaunchExecutable")
                    if loc and exe:
                        full_p = os.path.normpath(os.path.join(loc, exe))
                        if os.path.exists(full_p):
                            return full_p
        except Exception:
            pass

    # 3. Windows Start Menu Shortcuts (.lnk) and Desktop
    start_dirs = [
        os.path.expandvars(r"%PROGRAMDATA%\Microsoft\Windows\Start Menu\Programs"),
        os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"),
        os.path.expandvars(r"%USERPROFILE%\Desktop"),
        os.path.expandvars(r"%PUBLIC%\Desktop"),
    ]
    for sdir in start_dirs:
        if os.path.exists(sdir):
            for root, _, files in os.walk(sdir):
                for f in files:
                    if f.lower().endswith(".lnk"):
                        f_stem = normalize_str(f[:-4])
                        if norm == f_stem or norm in f_stem or f_stem in norm:
                            return os.path.normpath(os.path.join(root, f))

    # 4. Windows App Paths in Registry
    try:
        import winreg
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                key_path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
                with winreg.OpenKey(hive, key_path) as k:
                    num_subkeys = winreg.QueryInfoKey(k)[0]
                    for i in range(num_subkeys):
                        sk_name = winreg.EnumKey(k, i)
                        sk_norm = normalize_str(sk_name).replace(".exe", "")
                        if norm == sk_norm or norm in sk_norm or sk_norm in norm:
                            with winreg.OpenKey(k, sk_name) as sk:
                                val, _ = winreg.QueryValueEx(sk, "")
                                if val and os.path.exists(val):
                                    return os.path.normpath(val)
            except Exception:
                pass
    except Exception:
        pass

    # 5. Direct game directory scanning (D:\Fortnite\..., C:\Program Files\..., D:\Games\...)
    direct_candidates = [
        rf"D:\{norm}",
        rf"D:\Games\{norm}",
        rf"C:\Program Files\{norm}",
        rf"C:\Program Files (x86)\{norm}",
        rf"C:\Games\{norm}",
        rf"C:\Epic Games\{norm}",
        rf"D:\{app_name}",
    ]
    for dc in direct_candidates:
        if os.path.exists(dc) and os.path.isdir(dc):
            for r, _, fs in os.walk(dc):
                for f in fs:
                    if f.lower().endswith(".exe") and norm in normalize_str(f):
                        return os.path.normpath(os.path.join(r, f))

    return None


APP_PROCESS_MAP: Dict[str, List[str]] = {
    "spotify": ["Spotify.exe", "spotify.exe", "Spotify"],
    "chrome": ["chrome.exe", "Google Chrome.exe", "Google Chrome"],
    "google chrome": ["chrome.exe", "Google Chrome.exe", "Google Chrome"],
    "discord": ["Discord.exe", "discord.exe", "Discord"],
    "visual studio code": ["Code.exe", "code.exe", "Code"],
    "vs code": ["Code.exe", "code.exe", "Code"],
    "vscode": ["Code.exe", "code.exe", "Code"],
    "code": ["Code.exe", "code.exe", "Code"],
    "bloc de notas": ["notepad.exe", "Notepad.exe", "notepad"],
    "notepad": ["notepad.exe", "Notepad.exe", "notepad"],
    "steam": ["steam.exe", "Steam.exe", "steam"],
    "edge": ["msedge.exe", "edge.exe", "msedge"],
    "microsoft edge": ["msedge.exe", "edge.exe", "msedge"],
    "firefox": ["firefox.exe", "Firefox.exe", "firefox"],
    "brave": ["brave.exe", "Brave.exe", "brave"],
    "opera": ["opera.exe", "launcher.exe", "opera"],
    "calculadora": ["CalculatorApp.exe", "Calculator.exe", "calc.exe"],
    "calculator": ["CalculatorApp.exe", "Calculator.exe", "calc.exe"],
    "calc": ["CalculatorApp.exe", "Calculator.exe", "calc.exe"],
    "word": ["WINWORD.EXE", "winword.exe"],
    "excel": ["EXCEL.EXE", "excel.exe"],
    "powerpoint": ["POWERPNT.EXE", "powerpnt.exe"],
    "telegram": ["Telegram.exe", "telegram.exe", "telegram"],
    "whatsapp": ["WhatsApp.exe", "whatsapp.exe", "WhatsApp"],
    "vlc": ["vlc.exe", "VLC.exe", "vlc"],
    "obs": ["obs64.exe", "obs32.exe", "obs.exe"],
    "obs studio": ["obs64.exe", "obs32.exe", "obs.exe"],
    "terminal": ["WindowsTerminal.exe", "cmd.exe", "powershell.exe"],
    "cmd": ["cmd.exe"],
    "powershell": ["powershell.exe"],
    "simbolo del sistema": ["cmd.exe"],
    "símbolo del sistema": ["cmd.exe"],
}


def close_application_process(target: str, lang: str = "es") -> ToolResult:
    """
    Terminates running application processes matching target name or process executable.
    Cross-platform support with psutil and OS-native command fallbacks (taskkill/pkill/killall).
    """
    if not target:
        msg = "No se especificó la aplicación a cerrar." if lang != "en" else "No application specified to close."
        return ToolResult(success=False, result_text=msg)

    # Clean target string from filler words
    target_clean = re.sub(
        r'^(?:el\s+programa|la\s+app|la\s+aplicaci[oó]n|el\s+proceso|el\s+juego|la\s+ventana|el|la|los|las|un|una|de)\s+',
        '',
        target.strip(),
        flags=re.I
    ).strip().rstrip(" .!?,;:") or target.strip()

    target_norm = normalize_str(target_clean)

    # 0. Graceful assistant shutdown if closing Koko itself
    if target_norm in ("koko", "koko assistant", "koko asistente", "asistente", "el asistente", "la app", "la aplicacion", "app", "aplicacion", "esta aplicacion"):
        msg = "Cerrando Koko Assistant. ¡Hasta pronto!" if lang != "en" else "Closing Koko Assistant. Goodbye!"
        import threading
        def _delayed_exit():
            time.sleep(1.2)
            if sys.platform == "win32":
                for exe_name in (
                    "KokoAssistant.exe", "koko-assistant-ui.exe", "koko.exe",
                    "koko-assistant.exe", "koko_assistant.exe", "koko-desktop.exe"
                ):
                    try:
                        subprocess.run(["taskkill", "/IM", exe_name, "/F"], capture_output=True, text=True)
                    except Exception:
                        pass
            os._exit(0)
        threading.Thread(target=_delayed_exit, daemon=True).start()
        return ToolResult(
            success=True,
            result_text=msg,
            data={"target": "koko", "action": "close_assistant", "killed_count": 1}
        )

    candidates = set(APP_PROCESS_MAP.get(target_norm, []))
    candidates.add(target_clean)
    candidates.add(target_norm)
    if not target_norm.endswith(".exe"):
        candidates.add(f"{target_norm}.exe")
        candidates.add(f"{target_clean}.exe")

    cand_lows = {c.lower() for c in candidates if c}
    killed_count = 0
    killed_names = set()

    # 1. Try psutil termination
    try:
        import psutil
        for p in psutil.process_iter(['pid', 'name']):
            try:
                pname = p.info.get('name') or ""
                pname_low = pname.lower()

                is_match = (
                    pname_low in cand_lows
                    or any(c in pname_low for c in cand_lows if len(c) >= 3 and c != "exe")
                    or (target_norm in normalize_str(pname) and len(target_norm) >= 3)
                )

                if is_match:
                    p.terminate()
                    killed_count += 1
                    killed_names.add(pname)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
    except Exception as ps_err:
        logger.debug(f"[SystemActionTool] psutil process search: {ps_err}")

    # 2. OS-native fallback (taskkill on Windows, killall on macOS/Linux)
    if sys.platform == "win32":
        for cand in candidates:
            if cand.lower().endswith(".exe"):
                try:
                    res = subprocess.run(["taskkill", "/IM", cand, "/F"], capture_output=True, text=True)
                    if res.returncode == 0:
                        killed_count += 1
                        killed_names.add(cand)
                except Exception:
                    pass
    elif sys.platform == "darwin":
        try:
            subprocess.run(["osascript", "-e", f'quit app "{target_clean}"'], capture_output=True)
            subprocess.run(["killall", target_clean], capture_output=True)
        except Exception:
            pass
    else:
        try:
            subprocess.run(["pkill", "-f", target_clean], capture_output=True)
        except Exception:
            pass

    display_name = target_clean.capitalize() if target_clean else target
    if killed_count > 0:
        msg = (f"Cerrando '{display_name}' ({killed_count} proceso{'s' if killed_count > 1 else ''} finalizado{'s' if killed_count > 1 else ''})."
               if lang != "en" else
               f"Closed '{display_name}' ({killed_count} process{'es' if killed_count > 1 else ''} terminated).")
        return ToolResult(success=True, result_text=msg, data={"target": target_clean, "killed_count": killed_count, "processes": list(killed_names)})
    else:
        msg = (f"No se encontró ningún proceso activo de '{display_name}' ejecutándose en el sistema."
               if lang != "en" else
               f"No active process found for '{display_name}' running on the system.")
        return ToolResult(success=True, result_text=msg, data={"target": target_clean, "killed_count": 0})


class SystemActionTool(BaseTool):
    """
    Tool to open files/folders with associated OS app, execute terminal commands, or close running apps.
    Supports ultra-fast in-memory caching and directory exploration ('ls' agent).
    """

    name = "system_action"
    description = "Opens files/folders, executes terminal commands, or closes running applications."

    def execute(self, parameters: Dict) -> ToolResult:
        action = parameters.get("action", "open")
        raw_target = parameters.get("target", "").strip()
        folder_hint = parameters.get("folder_hint")
        lang = parameters.get("lang", "es")

        if action in ("copy", "copiar", "duplicar", "move", "mover", "delete", "eliminar", "rename", "renombrar", "list", "listar"):
            from koko.tools.file_ops_tool import FileOpsTool
            return FileOpsTool().execute(parameters)

        # ── CLOSE / TERMINATE RUNNING APPLICATION PROCESS ────────────────────
        if action in ("close", "cerrar", "kill", "terminate", "finalizar", "stop", "detener", "quit", "exit"):
            target_to_close = raw_target or parameters.get("app") or parameters.get("process") or folder_hint or ""
            return close_application_process(target_to_close, lang=lang)

        # ── EXECUTE COMMAND IN CMD / TERMINAL / POWERSHELL ───────────────────
        command_to_run = parameters.get("command")
        if not command_to_run and action in ("execute_command", "run_command", "cmd", "terminal", "powershell"):
            command_to_run = raw_target
        elif not command_to_run and action == "execute" and not os.path.splitext(raw_target)[1].lower() in {".exe", ".bat", ".cmd", ".ps1", ".sh", ".py"} and not os.path.exists(raw_target):
            command_to_run = raw_target

        if command_to_run or action in ("execute_command", "run_command", "cmd", "terminal", "powershell"):
            cmd_clean = (command_to_run or raw_target).strip()
            # Strip common prompt filler prefixes
            cmd_clean = re.sub(r'^(?:ejecuta|ejecutar|corre|correr|lanza|lanzar|en\s+cmd|en\s+consola|en\s+terminal|en\s+powershell|cmd|terminal)[:\s]+', '', cmd_clean, flags=re.I).strip()
            cmd_clean = cmd_clean.strip("\"'`")

            if not cmd_clean or cmd_clean in ("$last_command", "$clipboard_or_last_command", "$output"):
                msg = "No se encontró ningún comando para ejecutar en la consola." if lang != "en" else "No command found to execute in the console."
                return ToolResult(success=False, result_text=msg)

            search_dirs = get_user_search_directories()
            target_cwd = os.getcwd()
            if folder_hint:
                resolved_folder = find_closest_folder(folder_hint, search_dirs, max_depth=4)
                if resolved_folder and os.path.exists(resolved_folder) and os.path.isdir(resolved_folder):
                    target_cwd = resolved_folder

            terminal_type = parameters.get("terminal", "cmd").lower()
            logger.info(f"[SystemActionTool] Launching CLI command '{cmd_clean}' in '{target_cwd}' ({terminal_type})")

            try:
                if sys.platform == "win32":
                    if terminal_type == "powershell":
                        subprocess.Popen(
                            ['powershell.exe', '-NoExit', '-Command', f'Set-Location -Path "{target_cwd}"; {cmd_clean}'],
                            shell=False,
                            cwd=target_cwd
                        )
                    else:
                        subprocess.Popen(
                            ['cmd.exe', '/c', 'start', 'cmd.exe', '/k', f'cd /d "{target_cwd}" && {cmd_clean}'],
                            shell=False,
                            cwd=target_cwd
                        )
                elif sys.platform == "darwin":
                    subprocess.Popen(["osascript", "-e", f'tell application "Terminal" to do script "cd {target_cwd} && {cmd_clean}"'])
                else:
                    subprocess.Popen(["x-terminal-emulator", "-e", f'bash -c "cd {target_cwd} && {cmd_clean}; exec bash"'])

                folder_name = os.path.basename(target_cwd)
                msg = (f"Ejecutando `{cmd_clean}` en la carpeta `{folder_name}` ({target_cwd}) en el Símbolo del sistema."
                       if lang != "en" else
                       f"Executing `{cmd_clean}` in folder `{folder_name}` ({target_cwd}) in Command Prompt.")
                return ToolResult(success=True, result_text=msg, data={"command": cmd_clean, "cwd": target_cwd, "terminal": terminal_type})
            except Exception as cmd_err:
                logger.error(f"[SystemActionTool] Error executing command '{cmd_clean}': {cmd_err}")
                return ToolResult(success=False, result_text=f"Error al ejecutar el comando en la consola: {cmd_err}")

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
            r'^(?:el\s+juego|el\s+programa|la\s+app|la\s+aplicaci[oó]n|el\s+archivo|la\s+carpeta|el\s+directorio|el\s+repositorio|el\s+repo|el\s+proyecto|la\s+imagen|el\s+documento|carpeta|folder|directorio|repositorio|repo|proyecto|archivo|file|de\s+la|de\s+el|del|de|a\s+la|al|a)\s+',
            '',
            raw_target,
            flags=re.I
        ).strip().rstrip(" .!?,;:") or raw_target.rstrip(" .!?,;:")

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

        # 0. Check Windows Application / Game resolver first (e.g. Fortnite, Discord, Steam, Spotify, Chrome)
        if not folder_hint and not any(w in raw_target.lower() for w in ["carpeta", "folder", "directorio"]):
            target_path = find_windows_application(clean_target)

        target_ext = os.path.splitext(clean_target)[1].lower()
        is_folder_request = any(w in raw_target.lower() for w in ["carpeta", "folder", "directorio", "repositorio", "repo", "proyecto", "project"])

        # 1. Try special system folder resolution (Downloads/Descargas, Documents, Desktop, etc.) only if requested
        if not target_path and (is_folder_request or not target_ext):
            target_path = resolve_special_folder(clean_target)

        # 2. If target is an existing absolute or relative path
        if not target_path:
            if os.path.exists(clean_target):
                target_path = os.path.abspath(clean_target)
            elif os.path.exists(raw_target):
                target_path = os.path.abspath(raw_target)

        # 3. Check if clean_target is a subfolder inside folder_hint or explicit folder request
        if not target_path and (is_folder_request or bool(folder_hint)):
            # A. If clean_target contains a sub-path / repository pattern (e.g. "KokoMusic en KokoWorks" -> sub="KokoMusic", parent="KokoWorks")
            if re.search(r'\s+(?:en|de|del|dentro\s+de)\s+', clean_target, re.I):
                parts = re.split(r'\s+(?:en|de|del|dentro\s+de)\s+', clean_target, maxsplit=1, flags=re.I)
                if len(parts) == 2 and parts[0].strip() and parts[1].strip():
                    clean_sub = parts[0].strip()
                    hint_sub = parts[1].strip()
                    parent_match = find_closest_folder(hint_sub, search_dirs, max_depth=3)
                    if parent_match and os.path.exists(parent_match) and os.path.isdir(parent_match):
                        sub_match = find_closest_folder(clean_sub, [parent_match], max_depth=3)
                        if sub_match and os.path.exists(sub_match) and os.path.isdir(sub_match):
                            target_path = sub_match

            # B. If both folder_hint and clean_target are provided and different (e.g. folder_hint='KokoWorks', clean_target='KokoMusic')
            if not target_path and folder_hint and clean_target and normalize_str(clean_target) != normalize_str(folder_hint):
                parent_match = resolve_special_folder(folder_hint) or find_closest_folder(folder_hint, search_dirs, max_depth=3)
                if parent_match and os.path.exists(parent_match) and os.path.isdir(parent_match):
                    sub_match = find_closest_folder(clean_target, [parent_match], max_depth=3)
                    if sub_match and os.path.exists(sub_match) and os.path.isdir(sub_match):
                        target_path = sub_match

            # C. Try finding clean_target directly across search directories if folder requested
            if not target_path and clean_target and is_folder_request:
                folder_match = find_closest_folder(clean_target, search_dirs, max_depth=4)
                if folder_match and os.path.exists(folder_match) and os.path.isdir(folder_match):
                    target_path = folder_match

        # 4. Search files across GitHub / user directories / inside folder_hint
        if not target_path:
            target_path = find_file_in_github_dir(clean_target, folder_hint=folder_hint)
        if not target_path and clean_target != raw_target:
            target_path = find_file_in_github_dir(raw_target, folder_hint=folder_hint)

        # 5. Try finding folder_hint across search directories as fallback
        if not target_path and folder_hint:
            folder_match = resolve_special_folder(folder_hint) or find_closest_folder(folder_hint, search_dirs, max_depth=4)
            if folder_match and os.path.exists(folder_match) and os.path.isdir(folder_match):
                target_path = folder_match

        # 5. Last attempt: general folder search if not tried yet
        if not target_path and not target_ext:
            target_path = find_closest_folder(clean_target, search_dirs, max_depth=4)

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
