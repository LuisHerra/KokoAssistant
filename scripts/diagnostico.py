"""
scripts/diagnostico.py
======================
Herramienta de diagnostico y comprobacion de salud para testers de KokoAssistant.
Verifica entorno, librerias, dispositivos de audio, claves de API y conectividad.
Genera un informe visual y lo guarda en ~/.koko/diagnostico.txt.
"""

import os
import sys
import socket
import datetime
from pathlib import Path

# Anadir src/ al path
SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

OK = "[OK]"
WARN = "[AVISO]"
ERR = "[ERROR]"
INFO = "[INFO]"

report_lines = []

def log(msg, symbol=None):
    if symbol:
        formatted = f"{symbol:<8} {msg}"
    else:
        formatted = msg
    print(formatted)
    report_lines.append(formatted)

def main():
    print("=" * 65)
    print("       KOKOASSISTANT v2 - DIAGNOSTICO DE SALUD DEL SISTEMA")
    print("=" * 65)
    report_lines.append("Diagnostico KokoAssistant - " + datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    report_lines.append("=" * 65)

    errors = 0
    warnings = 0

    # -- 1. Entorno Python y Sistema Operativo ----------------------------------
    log("--- 1. ENTORNO Y SISTEMA OPERATIVO ---")
    py_ver = sys.version.split()[0]
    major, minor = sys.version_info[:2]
    if major == 3 and minor >= 9:
        log(f"Python {py_ver} detectado ({sys.executable})", OK)
    else:
        log(f"Python {py_ver} detectado. Se recomienda Python 3.9 o superior.", WARN)
        warnings += 1

    in_venv = sys.prefix != sys.base_prefix
    if in_venv:
        log(f"Entorno virtual (.venv) activo: {sys.prefix}", OK)
    else:
        log("Ejecutando en Python global (se recomienda usar el entorno virtual .venv)", WARN)
        warnings += 1

    log(f"Sistema Operativo: {sys.platform} ({os.name})", OK)

    # -- 2. Dependencias de Python -----------------------------------------------
    log("\n--- 2. LIBRERIAS Y DEPENDENCIAS ---")
    required_pkgs = [
        ("pydantic", "pydantic"),
        ("yaml", "pyyaml"),
        ("dotenv", "python-dotenv"),
        ("requests", "requests"),
        ("sounddevice", "sounddevice"),
        ("numpy", "numpy"),
        ("edge_tts", "edge-tts"),
        ("pyttsx3", "pyttsx3"),
        ("openai", "openai"),
        ("psutil", "psutil"),
        ("pyautogui", "pyautogui"),
        ("pyperclip", "pyperclip"),
        ("keyboard", "keyboard"),
    ]

    optional_pkgs = [
        ("groq", "groq (Groq API oficial)"),
        ("yt_dlp", "yt-dlp (Descarga multimedia)"),
        ("anthropic", "anthropic (Claude)"),
        ("openwakeword", "openwakeword (Wakeword local)"),
        ("pycaw", "pycaw (Control de volumen Windows)"),
        ("mss", "mss (Captura de pantalla visual)"),
        ("PIL", "pillow (Procesamiento de imagenes)"),
        ("soundfile", "soundfile (Procesamiento de audio WAV)"),
    ]

    import importlib.util
    for mod, label in required_pkgs:
        try:
            spec = importlib.util.find_spec(mod)
            if spec is not None:
                log(f"Libreria requerida '{label}': Instalada", OK)
            else:
                log(f"Libreria requerida '{label}': NO INSTALADA (ejecuta: pip install -r requirements.txt)", ERR)
                errors += 1
        except Exception:
            log(f"Libreria requerida '{label}': NO INSTALADA (ejecuta: pip install -r requirements.txt)", ERR)
            errors += 1

    for mod, label in optional_pkgs:
        try:
            spec = importlib.util.find_spec(mod)
            if spec is not None:
                log(f"Libreria opcional '{label}': Instalada", OK)
            else:
                log(f"Libreria opcional '{label}': No instalada (funcionalidad limitada)", WARN)
                warnings += 1
        except Exception:
            log(f"Libreria opcional '{label}': No instalada (funcionalidad limitada)", WARN)
            warnings += 1

    # -- 3. Dispositivos de Audio (Microfono y Altavoces) -----------------------
    log("\n--- 3. HARDWARE DE AUDIO ---")
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        input_devices = [d for d in devices if d.get("max_input_channels", 0) > 0]
        output_devices = [d for d in devices if d.get("max_output_channels", 0) > 0]

        if input_devices:
            default_in = sd.default.device[0]
            default_in_name = devices[default_in]["name"] if default_in >= 0 else "Desconocido"
            log(f"Microfono detectado: {len(input_devices)} disponibles. Principal: '{default_in_name}'", OK)
        else:
            log("No se detecto ningun microfono de entrada conectado.", ERR)
            errors += 1

        if output_devices:
            default_out = sd.default.device[1]
            default_out_name = devices[default_out]["name"] if default_out >= 0 else "Desconocido"
            log(f"Salida de audio detectada: {len(output_devices)} disponibles. Principal: '{default_out_name}'", OK)
        else:
            log("No se detecto ningun altavoz/auricular de salida conectado.", WARN)
            warnings += 1
    except Exception as e:
        log(f"No se pudo consultar el subsistema de audio (sounddevice): {e}", ERR)
        errors += 1

    # -- 4. Archivos de Configuracion y Claves de API ----------------------------
    log("\n--- 4. CONFIGURACION Y CLAVES DE API (BYOK) ---")
    try:
        from koko.config import load_config
        cfg = load_config()
        log("Archivo de configuracion cargado correctamente", OK)

        keys_status = [
            ("Groq (Llama / Whisper)", cfg.groq_api_key, True),
            ("Google Gemini", cfg.gemini_api_key, True),
            ("Anthropic (Claude)", cfg.anthropic_api_key, False),
            ("OpenAI (ChatGPT)", cfg.openai_api_key, False),
            ("Perplexity (Busqueda IA)", cfg.perplexity_api_key, False),
            ("DeepSeek", cfg.deepseek_api_key, False),
            ("Serper (Google Search)", cfg.serper_api_key, False),
        ]

        has_any_primary = False
        for name, val, is_primary in keys_status:
            if val and len(val) > 8:
                masked = val[:4] + "..." + val[-4:]
                log(f"Clave {name}: Configurada ({masked})", OK)
                if is_primary:
                    has_any_primary = True
            else:
                tag = WARN if is_primary else INFO
                log(f"Clave {name}: No configurada", tag)

        if not has_any_primary and not cfg.groq_api_key and not cfg.gemini_api_key:
            log("AVISO: No se detecto clave de Groq ni de Gemini. Anade al menos una clave gratuita en .env", WARN)
            warnings += 1
    except Exception as e:
        log(f"Error al leer configuracion (config.yaml / .env): {e}", ERR)
        errors += 1

    # -- 5. Red y Puertos Locales ------------------------------------------------
    log("\n--- 5. CONECTIVIDAD Y PUERTOS ---")
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 8765))
        s.close()
        log("Puerto 8765 (Daemon de Koko): Libre y disponible", OK)
    except OSError:
        log("Puerto 8765: Ocupado (Koko ya podria estar en ejecucion en segundo plano)", INFO)

    try:
        socket.create_connection(("8.8.8.8", 53), timeout=2.0)
        log("Conexion a Internet activa", OK)
    except OSError:
        log("Sin conexion a Internet. Las funciones en la nube no estaran disponibles.", ERR)
        errors += 1

    # -- 6. Resumen y Guardado de Informe ---------------------------------------
    print("\n" + "=" * 65)
    if errors == 0 and warnings == 0:
        log("ESTADO PERFECTO: KokoAssistant esta 100% listo para utilizar.", OK)
    elif errors == 0:
        log(f"ESTADO OPERATIVO con {warnings} aviso(s). KokoAssistant funcionara normalmente.", OK)
    else:
        log(f"SE ENCONTRARON {errors} ERROR(ES) y {warnings} aviso(s). Revisa los mensajes arriba.", ERR)
    print("=" * 65)

    try:
        koko_dir = Path.home() / ".koko"
        koko_dir.mkdir(parents=True, exist_ok=True)
        report_file = koko_dir / "diagnostico.txt"
        with open(report_file, "w", encoding="utf-8") as f:
            f.write("\n".join(report_lines) + "\n")
        print(f"\nInforme de diagnostico guardado en: {report_file}")
        print("Puedes adjuntar este archivo al reportar cualquier incidencia a los desarrolladores.")
    except Exception as e:
        print(f"No se pudo guardar el archivo de diagnostico: {e}")

if __name__ == "__main__":
    main()
