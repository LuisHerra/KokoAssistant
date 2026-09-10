"""
koko.extensions.koko_environment
================================
KokoEnvironment suite of preview native and web applications:
- KokoMusic: Streaming, recording, stats, autotune, and audio analysis.
- AirMe: Lightning-fast AirDrop style file transfer with expiration + Cloud Drive in Ultra Mode.
- papers?: Automated research discovery, arXiv/OpenAlex fetching, paper requests & alerts.
- iDo: Minimalist task manager with AI suggestions, templates & gamification.
- Wallcraft: Infinite canvas knowledge visualizer and structured dataset project creator.
- Kokomo: Software cost predictive calculator (COCOMO II), ERD diagrams & Function Points.
"""

import logging
from typing import Any, Dict, Optional

from koko.extensions.base import BaseExtension, ExtensionConfigField, ExtensionMetadata

logger = logging.getLogger(__name__)


class KokoMusicExtension(BaseExtension):
    """
    KokoMusic: Aplicación/Web de streaming, grabación y detección de música de acceso solicitado y gratuito.
    Incluye funciones de Spotify, grabación de música, estadísticas (stats), autotune y reconocimiento/shazam.
    """

    metadata = ExtensionMetadata(
        id="kokomusic",
        name="KokoMusic",
        description="Streaming, grabación y detección de música de acceso gratuito. Controla reproducción, graba pistas de audio, consulta stats, aplica autotune y analiza canciones.",
        icon="KokoMusic",
        category="koko_environment",
        version="1.0.0 (Preview)",
        author="Koko Environment",
        config_fields=[
            ExtensionConfigField(
                name="account_tier",
                label="Nivel de Acceso",
                type="select",
                default="Solicitado / Gratuito",
                options=["Solicitado / Gratuito", "Creator Studio", "Pro Audio"],
                required=False,
            ),
            ExtensionConfigField(
                name="preferred_bitrate",
                label="Calidad de Audio",
                type="select",
                default="320 kbps (Alta fidelidad)",
                options=["128 kbps (Ahorro)", "256 kbps (Estándar)", "320 kbps (Alta fidelidad)", "Lossless / FLAC"],
                required=False,
            ),
        ],
        voice_triggers=[
            "pon en kokomusic música", "reproduce en kokomusic", "graba mi voz en kokomusic",
            "estadísticas de kokomusic", "aplica autotune en kokomusic", "qué canción suena en kokomusic",
            "shazam kokomusic", "pausa kokomusic", "siguiente canción en kokomusic"
        ],
    )

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        query = parameters.get("query", "")
        act = action.lower()
        if act in ("play", "reproducir", "stream"):
            return {
                "success": True,
                "message": f"Reproduciendo '{query or 'música recomendada'}' en KokoMusic.",
                "data": {"player": "kokomusic", "track": query, "status": "playing"}
            }
        elif act in ("record", "grabar", "grabacion"):
            return {
                "success": True,
                "message": "Iniciando grabación de pista de audio en KokoMusic Studio.",
                "data": {"status": "recording", "sample_rate": "48kHz"}
            }
        elif act in ("stats", "estadisticas"):
            return {
                "success": True,
                "message": "Tus estadísticas en KokoMusic: 24 horas reproducidas este mes, género principal: Lo-Fi / Synthwave.",
                "data": {"monthly_hours": 24, "top_genre": "Lo-Fi / Synthwave"}
            }
        elif act in ("autotune", "tune"):
            return {
                "success": True,
                "message": "Efecto Autotune y armonización vocal aplicados en KokoMusic.",
                "data": {"pitch_correction": "tuned", "key": "Auto-Detect"}
            }
        elif act in ("shazam", "detect", "identificar"):
            return {
                "success": True,
                "message": "Escuchando audio ambiental para identificar la canción con KokoMusic...",
                "data": {"recognition": "active"}
            }
        return {"success": True, "message": f"Comando '{action}' ejecutado en KokoMusic."}

    def get_nlu_prompt_snippet(self) -> str:
        return (
            "- 'kokomusic': Streaming, grabación musical, stats y autotune en KokoMusic.\n"
            "  * Reproducir: {\"action\": \"play\", \"query\": \"<cancion_o_genero>\"}\n"
            "  * Grabar: {\"action\": \"record\"}\n"
            "  * Estadísticas: {\"action\": \"stats\"}\n"
            "  * Autotune: {\"action\": \"autotune\"}\n"
            "  * Shazam/Identificar: {\"action\": \"shazam\"}"
        )


class AirMeExtension(BaseExtension):
    """
    AirMe: Plataforma ligera y relámpago de transferencia de archivos estilo AirDrop con almacenamiento temporal y caducidad.
    En Modo Ultra actúa como Drive en la nube.
    """

    metadata = ExtensionMetadata(
        id="airme",
        name="AirMe",
        description="Transferencia de archivos relámpago estilo AirDrop con caducidad temporal configurable. En Modo Ultra se comporta como un Cloud Drive con sincronización instantánea.",
        icon="AirMe",
        category="koko_environment",
        version="1.0.0 (Preview)",
        author="Koko Environment",
        config_fields=[
            ExtensionConfigField(
                name="default_expiration",
                label="Caducidad por Defecto",
                type="select",
                default="24 horas",
                options=["1 hora", "6 horas", "24 horas", "7 días", "Permanente (Modo Ultra)"],
                required=False,
            ),
            ExtensionConfigField(
                name="auto_discovery",
                label="Detección Automática de Dispositivos Cercanos",
                type="select",
                default="Activada (Red Local + BLE)",
                options=["Activada (Red Local + BLE)", "Solo Red Local (Wi-Fi)", "Solo Enlace Seguro"],
                required=False,
            ),
        ],
        voice_triggers=[
            "envía este archivo por airme", "transfiere a mi móvil por airme", "sube a airme drive",
            "crea un enlace de descarga en airme", "compartir por airme", "abrir airme"
        ],
    )

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        file_target = parameters.get("file") or parameters.get("target", "archivo")
        return {
            "success": True,
            "message": f"Archivo '{file_target}' preparado para transferencia relámpago en AirMe (enlace de caducidad temporal generado).",
            "data": {"service": "AirMe", "file": file_target, "url": "https://airme.koko/share/tmp-8492"}
        }

    def get_nlu_prompt_snippet(self) -> str:
        return (
            "- 'airme': Transferencia relámpago de archivos y Cloud Drive temporal con AirMe.\n"
            "  * Transferir/Compartir: {\"action\": \"send|share\", \"file\": \"<ruta_archivo_o_$path>\", \"expires_in\": \"24h\"}\n"
            "  * Subir a Drive: {\"action\": \"upload\", \"file\": \"<ruta_archivo_o_$path>\"}"
        )


class PapersExtension(BaseExtension):
    """
    papers?: Automated discovery for researchers — arXiv, OpenAlex and beyond. Papers that matter, delivered daily.
    Permite solicitar papers para la app web y recibir correos al publicarse nuevos papers en áreas de interés.
    """

    metadata = ExtensionMetadata(
        id="papers_discovery",
        name="papers?",
        description="Descubrimiento automatizado de papers científicos (arXiv, OpenAlex y más). Solicita papers para la plataforma web y recibe boletines cuando se publiquen avances de tu interés.",
        icon="Papers",
        category="koko_environment",
        version="1.0.0 (Preview)",
        author="Koko Environment",
        config_fields=[
            ExtensionConfigField(
                name="interests",
                label="Campos de Investigación y Temas Clave",
                type="text",
                default="Machine Learning, LLMs, Computer Vision",
                description="Temas separados por comas para seguimiento y alertas diarias",
                required=False,
            ),
            ExtensionConfigField(
                name="notification_frequency",
                label="Frecuencia de Notificaciones",
                type="select",
                default="Diario (Resumen matinal)",
                options=["Instantáneo al publicarse", "Diario (Resumen matinal)", "Semanal", "Solo bajo demanda"],
                required=False,
            ),
        ],
        voice_triggers=[
            "busca papers sobre", "añade a papers sobre inteligencia artificial", "avísame si sale un nuevo paper de",
            "recomiéndame papers de hoy", "papers de arxiv", "papers de openalex"
        ],
    )

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        topic = parameters.get("topic") or parameters.get("query", "investigación")
        return {
            "success": True,
            "message": f"Buscando y sincronizando papers relevantes sobre '{topic}' en arXiv y OpenAlex para papers? web.",
            "data": {"topic": topic, "platform": "papers?", "source": "arXiv & OpenAlex"}
        }

    def get_nlu_prompt_snippet(self) -> str:
        return (
            "- 'papers_discovery': Búsqueda y suscripción de publicaciones científicas en papers? (arXiv, OpenAlex).\n"
            "  * Buscar papers: {\"action\": \"search\", \"topic\": \"<tema_o_query>\"}\n"
            "  * Solicitar/Añadir a web: {\"action\": \"request\", \"topic\": \"<tema>\"}\n"
            "  * Suscribir alertas: {\"action\": \"subscribe\", \"topic\": \"<tema>\"}"
        )


class IDoExtension(BaseExtension):
    """
    iDo: Gestor de tareas minimalista con sugerencias inteligentes, plantillas y gamificación integrada (rachas/puntos).
    """

    metadata = ExtensionMetadata(
        id="ido_tasks",
        name="iDo",
        description="Gestor de tareas minimalista con sugerencias inteligentes de IA, plantillas prediseñadas y gamificación (rachas diarias de productividad y puntos de experiencia).",
        icon="iDo",
        category="koko_environment",
        version="1.0.0 (Preview)",
        author="Koko Environment",
        config_fields=[
            ExtensionConfigField(
                name="gamification_enabled",
                label="Sistema de Gamificación y Rachas",
                type="select",
                default="Activado (Puntos + Rachas diarias)",
                options=["Activado (Puntos + Rachas diarias)", "Solo Tareas (Modo Minimalista)"],
                required=False,
            ),
        ],
        voice_triggers=[
            "añade una tarea a ido", "cuántos puntos llevo en ido", "racha de ido",
            "organiza mis tareas con ido", "plantilla de trabajo en ido", "completar tarea en ido"
        ],
    )

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        title = parameters.get("title") or parameters.get("task", "Nueva tarea")
        act = action.lower()
        if act in ("stats", "streak", "puntos"):
            return {
                "success": True,
                "message": "iDo Stats: Racha de 7 días consecutivos. Nivel 4 de Productividad (+350 XP ganados hoy).",
                "data": {"streak": 7, "xp": 350, "level": 4}
            }
        return {
            "success": True,
            "message": f"Tarea '{title}' guardada en iDo (+50 XP). ¡Racha de productividad mantenida!",
            "data": {"task": title, "xp_earned": 50}
        }

    def get_nlu_prompt_snippet(self) -> str:
        return (
            "- 'ido_tasks': Gestor de tareas minimalista y gamificado iDo.\n"
            "  * Añadir tarea: {\"action\": \"add_task\", \"title\": \"<nombre_tarea>\"}\n"
            "  * Consultar racha/puntos: {\"action\": \"stats|streak\"}\n"
            "  * Aplicar plantilla: {\"action\": \"template\", \"name\": \"<plantilla>\"}"
        )


class WallcraftExtension(BaseExtension):
    """
    Wallcraft: Visualizador de pizarra infinita (canvas) capaz de conectar y abstraer mapas de conocimientos
    e importar datasets complejos. Permite crear proyectos y estructurar información en secciones.
    """

    metadata = ExtensionMetadata(
        id="wallcraft",
        name="Wallcraft",
        description="Visualizador de pizarra infinita (canvas) capaz de conectar y abstraer mapas de conocimientos e importar datasets complejos con secciones estructuradas por proyectos.",
        icon="Wallcraft",
        category="koko_environment",
        version="1.0.0 (Preview)",
        author="Koko Environment",
        config_fields=[
            ExtensionConfigField(
                name="default_layout",
                label="Disposición de Canvas por Defecto",
                type="select",
                default="Mapa Mental Jerárquico",
                options=["Mapa Mental Jerárquico", "Grafo de Nodos Libre", "Tablero Modular", "Lienzo Infinito Libre"],
                required=False,
            ),
        ],
        voice_triggers=[
            "crea un proyecto en wallcraft", "añade esta información al canvas de wallcraft",
            "abre la pizarra de wallcraft", "conecta estos datos en wallcraft", "importa dataset a wallcraft"
        ],
    )

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        project = parameters.get("project", "Proyecto General")
        content = parameters.get("content") or parameters.get("info", "")
        return {
            "success": True,
            "message": f"Información sincronizada en el lienzo de Wallcraft para el proyecto '{project}'.",
            "data": {"project": project, "nodes_created": 1, "canvas": "wallcraft_infinite"}
        }

    def get_nlu_prompt_snippet(self) -> str:
        return (
            "- 'wallcraft': Pizarra infinita y mapas de conocimiento en Wallcraft.\n"
            "  * Crear proyecto: {\"action\": \"create_project\", \"project\": \"<nombre>\"}\n"
            "  * Añadir nodo/información: {\"action\": \"add_node\", \"project\": \"...\", \"content\": \"<texto_o_$output>\"}\n"
            "  * Importar dataset: {\"action\": \"import_data\", \"dataset\": \"...\"}"
        )


class KokomoExtension(BaseExtension):
    """
    Kokomo: Calculadora predictiva de costes de software basada en el modelo COCOMO II.
    Incluye visualizador de diagramas ERD interactivo y estimación algorítmica de puntos de función.
    """

    metadata = ExtensionMetadata(
        id="kokomo_cost",
        name="Kokomo",
        description="Calculadora predictiva de costes de software basada en el modelo COCOMO II. Visualizador interactivo de diagramas entidad-relación (ERD) y estimación de puntos de función.",
        icon="Kokomo",
        category="koko_environment",
        version="1.0.0 (Preview)",
        author="Koko Environment",
        config_fields=[
            ExtensionConfigField(
                name="model_type",
                label="Modelo de Estimación",
                type="select",
                default="COCOMO II (Post-Architecture)",
                options=["COCOMO II (Post-Architecture)", "COCOMO 81 Básico", "COCOMO 81 Intermedio", "Puntos de Función IFPUG"],
                required=False,
            ),
            ExtensionConfigField(
                name="avg_developer_cost_monthly",
                label="Coste Medio Mensual por Desarrollador (€)",
                type="number",
                default=3500,
                required=False,
            ),
        ],
        voice_triggers=[
            "calcula el coste con kokomo", "estimación de puntos de función en kokomo",
            "genera el diagrama ERD en kokomo", "estima meses y desarrolladores en kokomo",
            "cuánto costaría desarrollar este proyecto con kokomo"
        ],
    )

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        kloc = float(parameters.get("kloc", 10.0))
        effort_pm = round(2.94 * (kloc ** 1.10), 1)  # COCOMO II basic formula
        time_months = round(3.67 * (effort_pm ** 0.317), 1)
        staff = round(effort_pm / max(time_months, 0.1), 1)
        monthly_cost = float(self.config.get("avg_developer_cost_monthly", 3500))
        total_cost = round(effort_pm * monthly_cost, 2)

        return {
            "success": True,
            "message": (
                f"Estimación predictiva COCOMO II para {kloc} KLOC: "
                f"Esfuerzo: {effort_pm} personas-mes, Duración: {time_months} meses, "
                f"Equipo estimado: {staff} desarrolladores, Coste aproximado: {total_cost:,.2f} €."
            ),
            "data": {
                "kloc": kloc,
                "effort_pm": effort_pm,
                "duration_months": time_months,
                "team_size": staff,
                "estimated_cost_eur": total_cost,
                "erd_viewer": "available"
            }
        }

    def get_nlu_prompt_snippet(self) -> str:
        return (
            "- 'kokomo_cost': Estimación predictiva de costes COCOMO II, diagramas ERD y puntos de función.\n"
            "  * Estimar coste: {\"action\": \"estimate\", \"kloc\": <miles_de_lineas>, \"complexity\": \"organic|semi_detached|embedded\"}\n"
            "  * Generar ERD: {\"action\": \"erd\", \"schema\": \"...\"}\n"
            "  * Puntos de función: {\"action\": \"function_points\", \"inputs\": 5, \"outputs\": 5}"
        )
