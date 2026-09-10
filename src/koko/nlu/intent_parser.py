import json
import logging
import os
import re
from typing import Optional, Union

from koko.core.macro_manager import MacroManager
from koko.nlu.schemas import IntentType, ParsedIntent
from koko.nlu.syntactic_analyzer import SyntacticAnalyzer

logger = logging.getLogger(__name__)

COMPLEX_RESEARCH_KEYWORDS = [
    "repositorio", "repository", "git", "carpeta", "folder", "código", "code", "sistema", "system",
    "archivo", "file", "escritorio", "desktop", "txt", "habilidades", "contenido", "leer", "lee",
    "analiza", "analizar", "revisa", "revisar", "check", "inspect", "investiga", "research",
    "comparativa", "arquitectura", "últimas noticias", "actualidad", "diferencia entre", "explica cómo funciona",
    "diseña", "desarrollo", "optimizar", "rendimiento", "mejores prácticas", "benchmark"
]

EXHAUSTIVE_NLU_SYSTEM_PROMPT = (
    "Eres el clasificador NLU de ultra alta precisión del asistente Koko. Tu tarea es analizar rigurosamente la petición del usuario "
    "y descomponerla en uno o más intents atómicos estructurados en formato JSON, identificando dependencias y cláusulas subordinadas.\n\n"
    "CATÁLOGO COMPLETO DE INTENTS Y HERRAMIENTAS:\n"
    "1. 'system_action': Abrir archivos (.html, .txt, .pdf, .png, etc.), carpetas del sistema o de proyectos (ej: Descargas, Downloads, Documentos, Escritorio, GitHub, KokoAssistant), programas instalados (Visual Studio Code, Chrome, Discord, Bloc de notas, etc.), URLs directas (github.com, claude.ai) o realizar una BÚSQUEDA DIRECTA EN NAVEGADOR en Google/Chrome.\n"
    "   - Abrir archivo/carpeta/programa: {\"action\": \"open\", \"target\": \"<nombre_o_ruta>\", \"folder_hint\": \"<carpeta_opcional>\"}\n"
    "   - Abrir URL directa: {\"action\": \"open\", \"target\": \"https://<dominio>\"}\n"
    "   - Búsqueda directa Google en navegador: {\"action\": \"open\", \"target\": \"https://www.google.com/search?q=<query>\"}\n"
    "   - Abrir primer enlace/resultado web: {\"action\": \"open_first_link\", \"target\": \"<query>\"}\n"
    "   - Cerrar programa / aplicación / proceso: {\"action\": \"close\", \"target\": \"<nombre_aplicacion_o_proceso>\"}\n"
    "   - Ejecutar comando en consola / CMD / terminal: {\"action\": \"execute_command\", \"command\": \"<comando>\", \"folder_hint\": \"<carpeta_opcional>\", \"terminal\": \"cmd\"}\n"
    "2. 'execute': Ejecutar un script o binario (.exe, .bat, .ps1, .py, .sh). "
    "Parámetros: {\"action\": \"execute\", \"target\": \"<nombre_binario>\", \"folder_hint\": \"<carpeta>\"}\n"
    "3. 'file_ops': Operaciones del sistema de archivos:\n"
    "   - write / create: Guardar, escribir o crear un nuevo archivo o documento de texto con contenido (ej: 'crea un archivo llamado notas.txt con el texto Hola mundo', 'guarda este resumen en un archivo de texto llamado resumen.txt', 'ponlo en un nuevo documento de texto y guárdalo'). Parámetros: {\"action\": \"write\", \"target\": \"<nombre_archivo_o_resumen.txt>\", \"content\": \"<texto_o_$output>\", \"folder_hint\": \"<carpeta_opcional>\"}\n"
    "   - read: Leer / inspeccionar el contenido de un archivo o buscar información dentro de él (ej: 'lee el archivo notas.txt', 'qué contiene config.yaml'). Parámetros: {\"action\": \"read\", \"target\": \"<archivo>\", \"query\": \"<termino_opcional>\"}\n"
    "   - delete: Borrar / eliminar un archivo o carpeta (ej: 'elimina el archivo test.txt', 'borra la carpeta temp'). Parámetros: {\"action\": \"delete\", \"target\": \"<archivo_o_carpeta>\", \"folder_hint\": \"<carpeta>\"}\n"
    "   - copy: Copiar archivo o carpeta. En español 'copia X a Y' -> source=X, destination=Y. 'copia a Y X' -> source=X, destination=Y. Parámetros: {\"action\": \"copy\", \"source\": \"<origen>\", \"destination\": \"<destino>\"}\n"
    "   - move: Mover archivo o carpeta. Parámetros: {\"action\": \"move\", \"source\": \"<origen>\", \"destination\": \"<destino>\"}\n"
    "   - rename: Renombrar archivo o carpeta. Parámetros: {\"action\": \"rename\", \"source\": \"<actual>\", \"new_name\": \"<nuevo>\"}\n"
    "   - list: Listar archivos de un directorio. Parámetros: {\"action\": \"list\", \"target\": \"<directorio>\"}\n"
    "4. 'git_control': Comandos de Git (status, push, pull, commit, branch, diff, log, stash, clone, checkout). Parámetros: {\"command\": \"status|push|pull|branch|commit|diff|log|stash|clone|checkout\", \"branch\": \"...\", \"message\": \"...\"}\n"
    "5. 'browser_automation': Abrir un asistente de IA en el navegador (Claude, ChatGPT, Gemini, Perplexity, Copilot) y opcionalmente escribirle/preguntarle un prompt (ej: 'abre claude y pregúntale cómo optimizar este código', 'dile a chatgpt X', 'abre claude'). Parámetros: {\"target\": \"claude|chatgpt|gemini|perplexity|copilot\", \"prompt\": \"<mensaje>\"}\n"
    "6. 'whatsapp': Enviar un mensaje de WhatsApp a un contacto (ej: 'envía un whatsapp a Luis diciendo: llego en 10 minutos', 'manda un wp a mamá: ya salgo'). Parámetros: {\"contact\": \"<nombre_contacto>\", \"message\": \"<texto_mensaje>\"}\n"
    "7. 'youtube_control': Buscar videos, abrir canales de creadores o reproducir videos en YouTube (ej: 'abre el canal de youtube de Folagor', 'reproduce el último video de Ibai', 'pon en youtube música lo-fi'). Parámetros: {\"action\": \"open_channel|play_video|search\", \"channel\": \"...\", \"query\": \"...\", \"latest\": true|false}\n"
    "8. 'screen_vision': Analizar visualmente lo que hay en la pantalla del usuario (errores, código, imágenes, dudas). Parámetros: {\"query\": \"<pregunta_o_descripcion>\"}\n"
    "9. 'volume_control': Cambiar volumen o silenciar audio (ej: 'pon el volumen al 50%', 'sube el volumen', 'silencia el audio', 'desmutea'). Parámetros: {\"action\": \"set|increase|decrease|mute|unmute\", \"level\": 0-100, \"step\": 10}\n"
    "10. 'get_weather': Hora actual o clima/pronóstico meteorológico (ej: 'qué hora es', 'qué tiempo hace en Madrid'). Parámetros: {\"type\": \"time|weather\", \"location\": \"<ciudad_opcional>\"}\n"
    "11. 'timer_alarm': Crear, listar o cancelar temporizadores, alarmas y recordatorios recurrentes (ej: 'pon un temporizador de 5 minutos', 'alarma a las 8', 'despiértame todos los días a las 7', 'recuérdame tomar agua cada 2 horas'). Parámetros: {\"action\": \"create|list|cancel\", \"type\": \"timer|alarm\", \"raw_time\": \"...\", \"seconds\": 300, \"repeat\": \"none|daily|weekdays|interval\", \"label\": \"...\", \"timer_id\": 1}\n"
    "12. 'spotify_control': Reproducir o pausar Spotify (ej: 'pon música', 'pausa spotify', 'siguiente canción'). Parámetros: {\"action\": \"play|pause|next|prev\"}\n"
    "13. 'shutdown': Apagar, reiniciar, suspender el PC o cancelar un apagado programado. Parámetros: {\"action\": \"shutdown|reboot|sleep|cancel\", \"delay_minutes\": 5}\n"
    "14. 'web_research': Investigación o búsqueda de noticias en tiempo real para que KOKO responda dentro del chat (ej: 'investiga sobre el fichaje de X', 'últimas noticias de IA'). Parámetros: {\"query\": \"<tema>\"}\n"
    "15. 'macro_control': Ejecutar, listar o gestionar macros de comandos (ej: 'ejecuta el macro modo trabajo', 'lista mis macros'). Parámetros: {\"action\": \"run|list|create|delete\", \"name\": \"<nombre>\"}\n"
    "16. 'ultra_mode_toggle': Activar o desactivar el Modo Ultra NLU (ej: 'activa el modo ultra', 'desactiva el modo ultra'). Parámetros: {\"enabled\": true|false}\n"
    "17. 'session_control': Gestión de sesiones de conversación y memoria multi-turno (ej: 'crea una nueva sesión', 'regresa a la sesión del día 25 de agosto', 'restaura la sesión de ayer', 'lista mis sesiones', 'olvida lo anterior'). Parámetros: {\"action\": \"create|restore|list|clear_current\", \"query\": \"<fecha_o_texto>\"}\n"
    "18. 'verbosity_control': Ajustar el nivel de detalle de las respuestas (ej: 'modo conciso', 'sé más breve', 'modo detallado', 'modo normal'). Parámetros: {\"level\": \"concise|detailed|normal\"}\n"
    "19. 'mic_calibrate': Calibrar la sensibilidad del micrófono y nivel de ruido ambiental (ej: 'calibra el micrófono', 'ajusta la sensibilidad'). Parámetros: {}\n"
    "20. 'gaming_mode_toggle': Activar o desactivar el Modo Gaming de mínimo consumo (ej: 'activa el modo gaming', 'desactiva el modo gaming', 'modo juego'). Parámetros: {\"enabled\": true|false}\n"
    "21. 'wakeword_mode_toggle': Activar o desactivar la escucha continua por palabra clave / Wakeword en segundo plano (ej: 'activa el modo wakeword', 'desactiva el modo wakeword'). Parámetros: {\"enabled\": true|false}\n"
    "22. 'acp_dev_task': Tareas complejas de desarrollo de código para el agente de programación (ej: 'refactoriza el repositorio', 'ejecuta agente para codificar X'). Parámetros: {\"prompt\": \"...\", \"agent\": \"claude_agent\"}\n"
    "23. 'camera': Tomar una foto con la cámara web o captura visual del sistema para adjuntar o inspeccionar. Parámetros: {\"action\": \"photo\"}\n"
    "24. 'system_telemetry': Consultar métricas internas de rendimiento, latencia o telemetría del asistente Koko (ej: 'dame el resumen de telemetría', 'cuál es tu latencia promedio', 'cuántas consultas has procesado', 'estadísticas de telemetría de koko'). Parámetros: {}\n"
    "25. 'general_chat': Conversación general, saludos o preguntas teóricas sin acción del sistema ni del navegador. Parámetros: {}\n\n"
    "26. 'clarification_needed': Úsalo SOLO cuando la petición sea tan ambigua o incompleta que sea IMPOSIBLE inferir el intent correcto con confianza ≥0.75, incluso con el historial disponible. Devuelve una pregunta mínima y concisa para resolver la ambigüedad. NUNCA lo uses si el intent puede inferirse razonablemente. Parámetros: {\"question\": \"<pregunta_directa_y_corta>\", \"reason\": \"<motivo_breve>\"}\n"
    "27. 'note_control': Gestionar notas rápidas del usuario. Parámetros: {\"action\": \"add|list|search|delete\", \"text\": \"<contenido_de_la_nota>\", \"tag\": \"trabajo|personal|compras|general\", \"query\": \"<término_de_búsqueda>\"}\n"
    "28. 'media_control': Controlar reproducción de medios del sistema (no Spotify específico). Parámetros: {\"action\": \"play|pause|next|prev|stop\"}\n"
    "29. 'calculator': Operación matemática o conversión de unidades que puede resolverse localmente. Parámetros: {\"expression\": \"<expresión_math_o_conversión>\", \"type\": \"math|date|unit_conversion|percentage\"}\n\n"

    "REGLAS CRÍTICAS DE DESCOMPOSICIÓN MULTI-CLÁUSULA Y SUBORDINACIÓN:\n"
    "1. DESCOMPOSICIÓN ATÓMICA: Si la petición contiene múltiples solicitudes o un verbo que aplica a varios elementos (ej: 'Abre Spotify, VS Code y Descargas'), DEBES descomponerla en una lista de intents individuales (nunca agrupar varios programas en un solo target).\n"
    "2. INDEXACIÓN Y DEPENDENCIAS (depends_on): Asigna un 'id' entero secuencial (0, 1, 2...). Si una acción B depende del resultado de una acción A (ej: 'lee notas.txt y mándalo por WhatsApp a Juan', 'toma una foto y mándasela a juan@gmail.com', 'resume esto y guárdalo en notas.txt'), la acción B DEBE incluir \"depends_on\": 0 y \"input_binding\": {\"content\": \"$output\"} o {\"attachments\": \"$path\"} o {\"body\": \"$output\"}.\n"
    "3. CORREOS ELECTRÓNICOS: Si el usuario especifica una dirección de correo (ej: 'herrak.business@gmail.com'), DEBES incluir la dirección real exacta en el parámetro 'to'. NUNCA uses placeholders como '$recipient' ni '<email_destinatario>'. Si se pide enviar el resumen de la conversación o de lo hablado, usa 'body': '$output' con 'draft_smart': true.\n"
    "4. VISIÓN Y PANTALLA: Peticiones como 'mira mi pantalla y dime qué ves', 'haz una captura y explícame el error' o 'qué ves en mi pantalla' son un ÚNICO intent 'screen_vision' con query: '<pregunta_del_usuario>'. NUNCA generes un intent adicional de general_chat.\n"
    "5. MÚSICA Y ESTADO DE ÁNIMO: Frases con estados de ánimo como 'estoy tristón, ponme música en youtube para animarme' son un ÚNICO intent 'youtube_control' con query: 'música positiva y alegre para animarse'.\n"
    "6. COOPERACIÓN / SUBORDINACIÓN CONVERSACIONAL (cooperative): Si una pregunta es un seguimiento o detalle subordinado de una pregunta previa (ej: 'Quién es Sam Altman y cuántos años tiene'), la segunda debe tener \"depends_on\": 0 y \"cooperative\": true.\n"
    "7. ACCIONES INDEPENDIENTES: Si las acciones no dependen entre sí (ej: 'pon el volumen al 50 y abre Chrome'), cada una tiene \"depends_on\": null y \"cooperative\": false.\n"
    "8. EJECUCIÓN DE COMANDOS EN CONSOLA/CMD: Si el usuario pide ejecutar un comando en terminal/cmd/consola (ej: 'ejecuta npm run tauri build en KokoAssistant', 'ejecuta el texto seleccionado en cmd', '¿Puedes hacerlo tú en la carpeta KokoAssistant?'), clasifícalo como 'system_action' con action: 'execute_command', command: '<comando_o_$last_command_o_$clipboard>', folder_hint: '<carpeta_opcional>', terminal: 'cmd'|'powershell'. NUNCA respondas con general_chat fingiendo que ejecutas el comando sin generar el intent.\n"
    "9. OPERACIONES DE ARCHIVOS Y APERTURA ENCADENADA: Si el usuario pide copiar, mover, crear o guardar un archivo y después abrirlo (ej: 'copia equipacion.png a escritorio y abre la imagen', 'mueve informe.pdf a Documentos y ábrelo', 'crea resumen.txt y ábrelo'), la primera acción es 'file_ops' (copy/move/write) y la segunda acción es 'system_action' con action: 'open', target: '<nombre_archivo>' (ej: 'equipacion.png'), folder_hint: '<carpeta_destino>' (ej: 'escritorio'), depends_on: 0. NUNCA uses la carpeta como target ni abras la carpeta cuando el usuario pidió abrir el archivo/imagen.\n\n"
    "EJEMPLOS FEW-SHOT:\n"
    "Usuario: 'copia equipacion.png a escritorio y abre la imagen'\n"
    "Respuesta:\n"
    "[\n"
    "  {\"id\": 0, \"intent\": \"file_ops\", \"parameters\": {\"action\": \"copy\", \"source\": \"equipacion.png\", \"destination\": \"escritorio\"}, \"confidence\": 0.99},\n"
    "  {\"id\": 1, \"intent\": \"system_action\", \"parameters\": {\"action\": \"open\", \"target\": \"equipacion.png\", \"folder_hint\": \"escritorio\"}, \"confidence\": 0.98, \"depends_on\": 0, \"input_binding\": {\"target\": \"$target\", \"folder_hint\": \"$destFolder\"}}\n"
    "]\n\n"
    "Usuario: 'mueve reporte.pdf a Documentos y ábrelo'\n"
    "Respuesta:\n"
    "[\n"
    "  {\"id\": 0, \"intent\": \"file_ops\", \"parameters\": {\"action\": \"move\", \"source\": \"reporte.pdf\", \"destination\": \"Documentos\"}, \"confidence\": 0.99},\n"
    "  {\"id\": 1, \"intent\": \"system_action\", \"parameters\": {\"action\": \"open\", \"target\": \"reporte.pdf\", \"folder_hint\": \"Documentos\"}, \"confidence\": 0.98, \"depends_on\": 0, \"input_binding\": {\"target\": \"$target\", \"folder_hint\": \"$destFolder\"}}\n"
    "]\n\n"
    "Usuario: 'Primero pon el volumen al 60%, luego abre Visual Studio Code, crea una alarma a las 8 de la mañana y dime qué tiempo hace en Barcelona'\n"
    "Respuesta:\n"
    "[\n"
    "  {\"id\": 0, \"intent\": \"volume_control\", \"parameters\": {\"action\": \"set\", \"level\": 60}, \"confidence\": 0.99, \"depends_on\": null, \"cooperative\": false},\n"
    "  {\"id\": 1, \"intent\": \"system_action\", \"parameters\": {\"action\": \"open\", \"target\": \"Visual Studio Code\"}, \"confidence\": 0.98, \"depends_on\": null, \"cooperative\": false},\n"
    "  {\"id\": 2, \"intent\": \"timer_alarm\", \"parameters\": {\"action\": \"create\", \"type\": \"alarm\", \"raw_time\": \"8:00\"}, \"confidence\": 0.98, \"depends_on\": null, \"cooperative\": false},\n"
    "  {\"id\": 3, \"intent\": \"get_weather\", \"parameters\": {\"type\": \"weather\", \"location\": \"Barcelona\"}, \"confidence\": 0.98, \"depends_on\": null, \"cooperative\": false}\n"
    "]\n\n"
    "Usuario: 'ejecuta npm run tauri build en la carpeta KokoAssistant'\n"
    "Respuesta:\n"
    "[\n"
    "  {\"id\": 0, \"intent\": \"system_action\", \"parameters\": {\"action\": \"execute_command\", \"command\": \"npm run tauri build\", \"folder_hint\": \"KokoAssistant\", \"terminal\": \"cmd\"}, \"confidence\": 0.99}\n"
    "]\n\n"
    "Usuario: '¿Puedes hacerlo tú en la carpeta KokoAssistant?'\n"
    "Respuesta:\n"
    "[\n"
    "  {\"id\": 0, \"intent\": \"system_action\", \"parameters\": {\"action\": \"execute_command\", \"command\": \"$last_command\", \"folder_hint\": \"KokoAssistant\", \"terminal\": \"cmd\"}, \"confidence\": 0.99}\n"
    "]\n\n"
    "Usuario: 'Puedes elegir el texto que tengo seleccionado y ejecutarlo en cmd.'\n"
    "Respuesta:\n"
    "[\n"
    "  {\"id\": 0, \"intent\": \"system_action\", \"parameters\": {\"action\": \"execute_command\", \"command\": \"$clipboard_or_last_command\", \"terminal\": \"cmd\"}, \"confidence\": 0.99}\n"
    "]\n\n"
    "Usuario: 'herrak.business@gmail.com, con el resumen que hiciste antes'\n"
    "Respuesta:\n"
    "[\n"
    "  {\"id\": 0, \"intent\": \"email\", \"parameters\": {\"action\": \"send\", \"to\": \"herrak.business@gmail.com\", \"subject\": \"Resumen de conversación\", \"body\": \"$output\", \"draft_smart\": true}, \"confidence\": 0.99}\n"
    "]\n\n"
    "Usuario: 'Toma una foto y mándasela a juan@gmail.com'\n"
    "Respuesta:\n"
    "[\n"
    "  {\"id\": 0, \"intent\": \"camera\", \"parameters\": {\"action\": \"photo\"}, \"confidence\": 0.98},\n"
    "  {\"id\": 1, \"intent\": \"email\", \"parameters\": {\"action\": \"send\", \"to\": \"juan@gmail.com\", \"body\": \"Adjunto te comparto la foto solicitada.\", \"attachments\": [\"$path\"]}, \"confidence\": 0.98, \"depends_on\": 0, \"input_binding\": {\"attachments\": \"$path\"}}\n"
    "]\n\n"
    "Usuario: 'Resume este contenido y manda un correo a carlos@empresa.com con el asunto Reporte: Reporte trimestral con ventas al 120% del objetivo.'\n"
    "Respuesta:\n"
    "[\n"
    "  {\"id\": 0, \"intent\": \"general_chat\", \"parameters\": {\"query\": \"Resume este contenido: Reporte trimestral con ventas al 120% del objetivo.\"}, \"confidence\": 0.98},\n"
    "  {\"id\": 1, \"intent\": \"email\", \"parameters\": {\"action\": \"send\", \"to\": \"carlos@empresa.com\", \"subject\": \"Reporte\", \"body\": \"$output\", \"draft_smart\": true}, \"confidence\": 0.98, \"depends_on\": 0, \"input_binding\": {\"body\": \"$output\"}}\n"
    "]\n\n"
    "Usuario: 'Manda un correo a herrak.business@gmail.com explicando de que va la nueva pelicula de spiderman y con enlaces a trailers'\n"
    "Respuesta:\n"
    "[\n"
    "  {\"id\": 0, \"intent\": \"web_research\", \"parameters\": {\"query\": \"de que va la nueva pelicula de spiderman trailers enlaces\"}, \"confidence\": 0.98},\n"
    "  {\"id\": 1, \"intent\": \"email\", \"parameters\": {\"action\": \"send\", \"to\": \"herrak.business@gmail.com\", \"subject\": \"Nueva Película de Spider-Man - Información y Tráilers\", \"body\": \"$output\", \"draft_smart\": true}, \"confidence\": 0.98, \"depends_on\": 0, \"input_binding\": {\"body\": \"$output\"}}\n"
    "]\n\n"
    "Usuario: 'Estoy un poco tristón. ¿Puedes ponerme música en Youtube para animarme?'\n"
    "Respuesta:\n"
    "[\n"
    "  {\"id\": 0, \"intent\": \"youtube_control\", \"parameters\": {\"action\": \"play_video\", \"query\": \"musica positiva y alegre para animarse\"}, \"confidence\": 0.98}\n"
    "]\n\n"
    "Usuario: 'Clasifica mis correos no leídos y dime cuáles son los más importantes'\n"
    "Respuesta:\n"
    "[\n"
    "  {\"id\": 0, \"intent\": \"email\", \"parameters\": {\"action\": \"classify\"}, \"confidence\": 0.98}\n"
    "]\n\n"
    "Usuario: 'Resume esto y ponlo en un nuevo documento de texto y guárdalo: ...'\n"
    "Respuesta:\n"
    "[\n"
    "  {\"id\": 0, \"intent\": \"general_chat\", \"parameters\": {\"query\": \"Resume esto: ...\"}, \"confidence\": 0.98},\n"
    "  {\"id\": 1, \"intent\": \"file_ops\", \"parameters\": {\"action\": \"write\", \"target\": \"resumen.txt\", \"content\": \"$output\"}, \"confidence\": 0.98, \"depends_on\": 0, \"input_binding\": {\"content\": \"$output\"}}\n"
    "]\n\n"
    "Usuario: 'Crea un archivo llamado notas.txt con el texto: Reunión mañana a las 10'\n"
    "Respuesta:\n"
    "[\n"
    "  {\"id\": 0, \"intent\": \"file_ops\", \"parameters\": {\"action\": \"write\", \"target\": \"notas.txt\", \"content\": \"Reunión mañana a las 10\"}, \"confidence\": 0.98}\n"
    "]\n\n"
    "Usuario: 'Abre Chrome, Discord y la carpeta de descargas'\n"
    "Respuesta:\n"
    "[\n"
    "  {\"id\": 0, \"intent\": \"system_action\", \"parameters\": {\"action\": \"open\", \"target\": \"Chrome\"}, \"confidence\": 0.99},\n"
    "  {\"id\": 1, \"intent\": \"system_action\", \"parameters\": {\"action\": \"open\", \"target\": \"Discord\"}, \"confidence\": 0.99},\n"
    "  {\"id\": 2, \"intent\": \"system_action\", \"parameters\": {\"action\": \"open\", \"target\": \"descargas\"}, \"confidence\": 0.99}\n"
    "]\n\n"
    "Usuario: 'Lee el archivo notas.txt y mándalo por WhatsApp a Carlos diciendo su contenido'\n"
    "Respuesta:\n"
    "[\n"
    "  {\"id\": 0, \"intent\": \"file_ops\", \"parameters\": {\"action\": \"read\", \"target\": \"notas.txt\"}, \"confidence\": 0.98},\n"
    "  {\"id\": 1, \"intent\": \"whatsapp\", \"parameters\": {\"contact\": \"Carlos\", \"message\": \"$output\"}, \"confidence\": 0.98, \"depends_on\": 0, \"input_binding\": {\"message\": \"$output\"}}\n"
    "]\n\n"
    "Usuario: 'Quién fue Nikola Tesla y en qué año nació?'\n"
    "Respuesta:\n"
    "[\n"
    "  {\"id\": 0, \"intent\": \"general_chat\", \"parameters\": {\"query\": \"Quién fue Nikola Tesla\"}, \"confidence\": 0.95},\n"
    "  {\"id\": 1, \"intent\": \"general_chat\", \"parameters\": {\"query\": \"en qué año nació Nikola Tesla\"}, \"confidence\": 0.95, \"depends_on\": 0, \"cooperative\": true}\n"
    "]\n\n"
    "Responde ÚNICAMENTE en formato JSON plano (un array de objetos si hay una o más acciones, o un objeto si es una sola acción)."
)




class IntentParser:
    """
    NLU Intent Processor with fast pattern matching and LLM (Groq/Gemini/Claude BYOK) fallback.
    Supports Ultra Mode (pure LLM classification with exhaustive tool awareness and zero regex bias).
    """

    def __init__(
        self,
        groq_api_key: Optional[str] = None,
        gemini_api_key: Optional[str] = None,
        anthropic_api_key: Optional[str] = None,
        ultra_mode: bool = False,
        auto_ultra: bool = True,
        macro_manager: Optional[MacroManager] = None,
        extension_manager: Optional[object] = None,
        session_manager: Optional[object] = None,
        nlu_classifier_model: str = "auto",
    ):
        self.groq_api_key = groq_api_key or os.getenv("GROQ_API_KEY")
        self.gemini_api_key = gemini_api_key or os.getenv("GEMINI_API_KEY")
        self.anthropic_api_key = anthropic_api_key or os.getenv("ANTHROPIC_API_KEY")
        self.ultra_mode = ultra_mode
        self.auto_ultra = auto_ultra
        self.macro_manager = macro_manager
        self.extension_manager = extension_manager
        self.session_manager = session_manager
        self.syntactic_analyzer = SyntacticAnalyzer()
        # Preferred model for NLU classification ("auto" | "claude-haiku" | "groq" | "gemini")
        self.nlu_classifier_model = nlu_classifier_model
        # Flag set to True when Auto-Ultra activates ultra_mode permanently this turn.
        # The orchestrator reads and resets this to sync self.ultra_mode.
        self.ultra_mode_activated_by_nlu: bool = False

    def set_ultra_mode(self, enabled: bool):
        self.ultra_mode = enabled
        logger.info(f"[IntentParser] Ultra Mode set to: {enabled}")

    def set_auto_ultra(self, enabled: bool):
        self.auto_ultra = enabled
        logger.info(f"[IntentParser] Auto-Ultra set to: {enabled}")

    def set_nlu_classifier_model(self, model: str):
        """Set preferred NLU classifier model at runtime ('auto', 'claude-haiku', 'groq', 'gemini')."""
        self.nlu_classifier_model = model
        logger.info(f"[IntentParser] NLU classifier model set to: '{model}'")



    def set_macro_manager(self, macro_manager: MacroManager):
        self.macro_manager = macro_manager

    def set_extension_manager(self, extension_manager: object):
        self.extension_manager = extension_manager

    def set_session_manager(self, session_manager: object):
        self.session_manager = session_manager


    def _check_ultra_mode_toggle(self, text: str) -> Optional[ParsedIntent]:
        """Detects voice/text commands to toggle Ultra Mode."""
        clean = text.lower().strip()
        enable_patterns = [
            r"\b(activa|activar|pon|cambia\s+a|pasa\s+a|inicia|activame|habilita|habilitar|enciende|encender)\s+(?:el\s+)?modo\s+ultra\b",
            r"\b(activa|activar|pon|habilita|habilitar|enciende)\s+ultra\b",
            r"\bmodo\s+ultra\s+(?:activado|on|activar)\b",
            r"^\s*modo\s+ultra\s*$",
            r"^\s*ultra\s+mode\s*(?:on|enable)?\s*$"
        ]
        disable_patterns = [
            r"\b(desactiva|desactivar|quita|quitar|apaga|apagar|deshabilita|deshabilitar)\s+(?:el\s+)?modo\s+ultra\b",
            r"\b(desactiva|desactivar|quita|quitar|apaga|deshabilita)\s+ultra\b",
            r"\bmodo\s+ultra\s+(?:desactivado|off|desactivar)\b",
            r"\b(vuelve|volver|cambia|pasa)\s+al?\s+modo\s+(?:normal|est[aá]ndar|r[aá]pido|base)\b",
            r"^\s*ultra\s+mode\s*(?:off|disable)\s*$"
        ]
        for p in enable_patterns:
            if re.search(p, clean, re.I):
                return ParsedIntent(intent=IntentType.ULTRA_MODE_TOGGLE, parameters={"enabled": True}, confidence=1.0)
        for p in disable_patterns:
            if re.search(p, clean, re.I):
                return ParsedIntent(intent=IntentType.ULTRA_MODE_TOGGLE, parameters={"enabled": False}, confidence=1.0)
        return None

    def _check_model_change(self, text: str) -> Optional[ParsedIntent]:
        """Detects voice/text commands to change the active AI models for NLU classification or response generation."""
        clean = text.lower().strip()

        _NLU_TARGETS = r"(?:para\s+clasificar|en\s+el\s+nlu|para\s+el\s+nlu|para\s+clasificaci[oó]n|de\s+clasificaci[oó]n|clasificador|para\s+clasificar\s+intenciones)"
        _RESP_TARGETS = r"(?:para\s+responder|para\s+respuestas?|para\s+contestar|para\s+hablar|de\s+respuesta|para\s+generar\s+respuestas?)"
        _BASE_TARGETS = r"(?:capa\s+base|para\s+la\s+capa\s+base|en\s+la\s+capa\s+base|como\s+capa\s+base)"
        _COMPLEX_TARGETS = r"(?:capa\s+compleja|capa\s+de\s+razonamiento|para\s+la\s+capa\s+compleja|en\s+la\s+capa\s+compleja|como\s+capa\s+compleja)"
        _WEB_TARGETS = r"(?:capa\s+(?:de\s+)?(?:investigaci[oó]n|web|b[uú]squeda)|para\s+b[uú]squedas?\s+web|como\s+buscador)"
        _MODEL_NAMES = [
            (r"(?:claude[\s-]?(?:3[\.\ s-]5[\s-]?)?sonnet(?:[\s-]4[\.\ s-]5)?|sonnet)", "claude-sonnet"),
            (r"(?:claude[\s-]?(?:3[\.\ s-]5[\s-]?)?haiku(?:[\s-]4[\.\ s-]5)?|haiku)", "claude-haiku"),
            (r"(?:groq|llama(?:\s*3(?:\.3|\.1)?)?)", "groq"),
            (r"(?:gemini(?:\s*flash|\s*2\.0|\s*pro)?)", "gemini"),
            (r"(?:chatgpt|chat\s*gpt|gpt[\s-]?4o(?:[\s-]mini)?|openai)", "chatgpt"),
            (r"(?:perplexity|sonar(?:\s*pro)?)", "perplexity"),
            (r"(?:deepseek(?:[\s-]?(?:chat|reasoner))?)", "deepseek"),
            (r"(?:auto(?:m[aá]tico)?|por\s+defecto|default)", "auto"),
        ]
        _CHANGE_VERBS = r"(?:usa|usar|utiliza|utilizar|pon|poner|cambia|cambiar|pasa|pasar|switch\s+to|activa|activar|selecciona|establece|configura)"

        for model_pattern, model_value in _MODEL_NAMES:
            # 1. Explicit NLU target (e.g. "usa groq para clasificar", "pon gemini en el nlu")
            if re.search(rf"\b{_CHANGE_VERBS}\b.{{1,30}}\b{model_pattern}\b.{{1,30}}\b{_NLU_TARGETS}\b", clean, re.I) or \
               re.search(rf"\b{_CHANGE_VERBS}\b.{{1,30}}\b{_NLU_TARGETS}\b.{{1,30}}\b{model_pattern}\b", clean, re.I) or \
               re.search(rf"\b{_NLU_TARGETS}\b.{{1,30}}\b{_CHANGE_VERBS}\b.{{1,30}}\b{model_pattern}\b", clean, re.I) or \
               re.search(rf"\bmodelo\s+de\s+clasificaci[oó]n\s+(?:a\s+)?{model_pattern}\b", clean, re.I):
                return ParsedIntent(
                    intent=IntentType.MODEL_CHANGE,
                    parameters={"target": "nlu", "model": model_value},
                    confidence=1.0
                )
            # 2. Explicit Response target (e.g. "usa groq para responder", "responde con gemini")
            if re.search(rf"\b{_CHANGE_VERBS}\b.{{1,30}}\b{model_pattern}\b.{{1,30}}\b{_RESP_TARGETS}\b", clean, re.I) or \
               re.search(rf"\b{_CHANGE_VERBS}\b.{{1,30}}\b{_RESP_TARGETS}\b.{{1,30}}\b{model_pattern}\b", clean, re.I) or \
               re.search(rf"\b{_RESP_TARGETS}\b.{{1,30}}\b{_CHANGE_VERBS}\b.{{1,30}}\b{model_pattern}\b", clean, re.I) or \
               re.search(rf"\bmodelo\s+de\s+respuesta\s+(?:a\s+)?{model_pattern}\b", clean, re.I):
                return ParsedIntent(
                    intent=IntentType.MODEL_CHANGE,
                    parameters={"target": "response", "model": model_value},
                    confidence=1.0
                )
            # 3. Layer architecture reconfiguration — base layer
            if re.search(rf"\b{_CHANGE_VERBS}\b.{{1,30}}\b{model_pattern}\b.{{1,40}}\b{_BASE_TARGETS}\b", clean, re.I) or \
               re.search(rf"\b{_BASE_TARGETS}\b.{{1,40}}\b(?:a\s+)?{model_pattern}\b", clean, re.I) or \
               re.search(rf"\b{_CHANGE_VERBS}\b.{{1,30}}\b{_BASE_TARGETS}\b.{{1,40}}\b(?:a\s+)?{model_pattern}\b", clean, re.I):
                return ParsedIntent(
                    intent=IntentType.MODEL_CHANGE,
                    parameters={"target": "base_layer", "model": model_value},
                    confidence=1.0
                )
            # 4. Layer architecture reconfiguration — complex layer
            if re.search(rf"\b{_CHANGE_VERBS}\b.{{1,30}}\b{model_pattern}\b.{{1,40}}\b{_COMPLEX_TARGETS}\b", clean, re.I) or \
               re.search(rf"\b{_COMPLEX_TARGETS}\b.{{1,40}}\b(?:a\s+)?{model_pattern}\b", clean, re.I) or \
               re.search(rf"\b{_CHANGE_VERBS}\b.{{1,30}}\b{_COMPLEX_TARGETS}\b.{{1,40}}\b(?:a\s+)?{model_pattern}\b", clean, re.I):
                return ParsedIntent(
                    intent=IntentType.MODEL_CHANGE,
                    parameters={"target": "complex_layer", "model": model_value},
                    confidence=1.0
                )
            # 5. Layer architecture reconfiguration — web/research layer
            if re.search(rf"\b{_CHANGE_VERBS}\b.{{1,30}}\b{model_pattern}\b.{{1,40}}\b{_WEB_TARGETS}\b", clean, re.I) or \
               re.search(rf"\b{_WEB_TARGETS}\b.{{1,40}}\b(?:a\s+)?{model_pattern}\b", clean, re.I) or \
               re.search(rf"\b{_CHANGE_VERBS}\b.{{1,30}}\b{_WEB_TARGETS}\b.{{1,40}}\b(?:a\s+)?{model_pattern}\b", clean, re.I):
                return ParsedIntent(
                    intent=IntentType.MODEL_CHANGE,
                    parameters={"target": "web_layer", "model": model_value},
                    confidence=1.0
                )
            # 6. Generic (e.g. "usa groq", "cambia a gemini", "usa claude sonnet", "vuelve al automático")
            if re.search(rf"^\s*{_CHANGE_VERBS}\s+(?:(?:el\s+)?modelo\s+(?:a\s+)?)?(?:a\s+)?{model_pattern}\s*$", clean, re.I) or \
               re.search(rf"^\s*(?:vuelve\s+al?\s+(?:modelo\s+)?)?{model_pattern}\s*$", clean, re.I) and model_value == "auto":
                return ParsedIntent(
                    intent=IntentType.MODEL_CHANGE,
                    parameters={"target": "response", "model": model_value},
                    confidence=0.95
                )

        return None


    def _clean_preamble(self, text: str) -> str:
        """Removes initial greetings, conversational pleasantries, or wake words at the very start."""
        pattern = r"^(?:hola\s+(?:koko|jarvis|asistente)?|buenos\s+d[ií]as|buenas\s+tardes|buenas\s+noches|buenas|oye\s+koko|oye|hey\s+koko|hey|por\s+favor|koko)[,\s]+"
        cleaned = re.sub(pattern, "", text.strip(), flags=re.I).strip()
        return cleaned if cleaned else text.strip()

    def _split_complex_query(self, text: str) -> list[str]:
        """
        Splits a complex multi-request sentence into atomic clause strings.
        Supports:
        - Sequential markers (primero, luego, después, a continuación, por último, etc.)
        - Comma/semicolon/newline separation before action verbs
        - Conjunctions (y, e, además, también, junto con)
        - Enumerations (1. ... 2. ...)
        """
        cleaned = self._clean_preamble(text)

        # 0. Don't split if perception query with question (e.g. "toma una captura de pantalla y dime qué ves", "mira mi pantalla y dime qué hay")
        if re.search(r'\b(?:toma|haz|saca|captura|mira|ve)\s+(?:una\s+)?(?:foto|captura(?:\s+de\s+pantalla)?|imagen|pantalla|en\s+mi\s+pantalla)\s+(?:y\s+)?(?:dime|cu[eé]ntame|expl[ií]came|mira)\b', cleaned, re.I):
            return [cleaned]

        # 0.5 Don't split if emotional state followed by action (e.g. "Estoy un poco tristón. ¿Puedes ponerme música en Youtube para animarme?")
        if re.search(r'^(?:estoy\s+(?:un\s+poco\s+)?(?:trist[oó]n|triste|desanimado|cansado|aburrido|contento|feliz)|tengo\s+(?:fr[ií]o|calor|sue[ñn]o))\b', cleaned, re.I):
            if any(w in cleaned.lower() for w in ("youtube", "música", "musica", "spotify", "ponme", "ponerme", "reproduce", "clima", "tiempo")):
                return [cleaned]

        # 1. Numbered lists (1. ... 2. ...) or dash bullet lists
        enum_pattern = r"(?:^|\s)(?:\d+[\.\)]|\-\s+)\s*"
        if re.search(r"(?:^|\s)\d+[\.\)]\s+", cleaned):
            parts = [p.strip("?!.,; ") for p in re.split(enum_pattern, cleaned) if len(p.strip("?!.,; ")) > 2]
            if len(parts) > 1:
                return parts

        # 2. Check if query has a colon ':' dividing commands from a long payload (e.g. "Resume esto y guárdalo en notas.txt: <texto>")
        # Avoid splitting on Windows drive letters like C:\ or D:/
        colon_m = re.search(r':(?![\\/])\s*', cleaned)
        if colon_m and not re.search(r'\b(?:diciendo|mensaje|que\s+diga)\s*:', cleaned, re.I):
            parts_colon = re.split(r':(?![\\/])\s*', cleaned, maxsplit=1)
            if len(parts_colon) > 1:
                prefix_cmd = parts_colon[0].strip()
                body_payload = parts_colon[1].strip()
                if re.search(r'^(?:resume|resumir|sintetiza|sintetizar|explica|analiza|traduce)\b', prefix_cmd, re.I):
                    sub_clauses = self._split_complex_query(prefix_cmd)
                    if len(sub_clauses) > 1 and len(body_payload) > 1:
                        # Attach payload to first generative/conversational clause
                        sub_clauses[0] = f"{sub_clauses[0]}: {body_payload}"
                        return sub_clauses

        # Action verbs that signal the start of a distinct clause
        _VERBS = (
            r"[aá]bre(?:lo|la|los|las|me|te)?|abrir(?:lo|la|los|las)?|abras|entra|entrar|visita|visitar|accede|acceder|ejecuta|ejecutar|ejecutes|lanza|lanzar|inicia|iniciar|arranca|arrancar|"
            r"cierra|cerrar|apaga|apagar|reinicia|reiniciar|suspende|suspender|pon|ponme|ponle|poner|ponl[oa]s?|ponmel[oa]s?|pongas|"
            r"sube|subir|baja|bajar|silencia|silenciar|mutea|desmutea|desmutear|busca|buscar|busques|búscame|buscame|b[uú]scal[oa]s?|googlea|"
            r"investiga|investigar|lee|leer|cat|elimina|eliminar|borra|borrar|copia|copiar|mueve|mover|renombra|renombrar|"
            r"lista|listar|muestra|mostrar|muéstrame|mu[eé]stral[oa]s?|crea|crear|haz|hacer|revisa|revisar|comprueba|comprobar|"
            r"m[aá]nda(?:lo|le|me|selo|sela)?|mandar|env[ií]a(?:lo|le|me|selo|sela)?|enviar|dile|decir|escribe|escribir|escribas|"
            r"toma|tomar|t[oó]mal[oa]s?|saca|sacar|s[aá]cal[oa]s?|captura|capturar|"
            r"guarda|guardar|guardes|gu[aá]rdal[oa]s?|a[ñn]ade|a[ñn]adir|a[ñn]adas|a[ñn]adel[oa]s?|resume|resumir|res[uú]mel[oa]s?|sintetiza|sintetizar|"
            r"reproduce|reproducir|reprod[uú]cel[oa]s?|recuérdame|recuerdame|despiértame|despiertame|activa|activar|desactiva|desactivar|"
            r"calibra|calibrar|dime|cuéntame|cuentame|explica|explicar|"
            r"(?:(?:en|de|con|para|por)\s+)?(?:quién|quien|cuál|cual|cómo|como|qué|que|dónde|donde|cuándo|cuando|cuánto|cuanto)|"
            r"primero|luego|despu[eé]s|a\s+continuaci[oó]n|seguidamente|por\s+[uú]ltimo|finalmente|para\s+terminar|"
            r"env[ií]amelo|m[aá]ndamelo|b[uú]scamela?|d[ií]melo|cu[eé]ntamelo|expl[ií]camelo|ponmelo|gu[aá]rdamelo|"
            r"reproducemelo|t[oó]malo|a[ñn][aá]delo|traeme|tr[aá]emelo|comprueba|comprob[aá]r"
        )

        split_pattern = (
            r"(?:[?!;\n]+|\.\s+"
            rf"|\s*,\s*(?=(?:{_VERBS})\b)"
            rf"|\s+(?:y|e)\s+(?=(?:{_VERBS})\b)"
            r"|\s+(?:y|e)\s+(?:tambi[eé]n|adem[aá]s|luego|despu[eé]s|por\s+[uú]ltimo|finalmente|junto\s+con|quiero\s+que|puedes|podr[ií]as|te\s+pido\s+que|por\s+favor)\s+"
            r"|\s*,\s*(?:y\s+adem[aá]s|y\s+tambi[eé]n|y\s+luego|luego|por\s+otro\s+lado|y\s+por\s+[uú]ltimo|despu[eé]s)\s+"
            r")"
        )

        # Guard: don't split conditional/causal sentences ("si...entonces", "cuando...entonces")
        if re.search(r'\b(?:si|cuando|mientras|aunque|porque|para\s+que)\b.{5,}\b(?:entonces|luego|después|también|y\s+así)\b', cleaned, re.I):
            return [cleaned]

        raw_clauses = re.split(split_pattern, cleaned, flags=re.IGNORECASE)
        clauses: list[str] = []
        for raw in raw_clauses:
            c = raw.strip("?!.,; ")
            # Clean leading sequencers like "primero ", "luego ", "después ", "por último "
            c = re.sub(r'^(?:primero|en\s+primer\s+lugar|luego|despu[eé]s|a\s+continuaci[oó]n|seguidamente|por\s+[uú]ltimo|finalmente|para\s+terminar|adem[aá]s|tambi[eé]n|y\s+adem[aá]s|y\s+tambi[eé]n|y)\s+', '', c, flags=re.I).strip()
            if len(c) > 2:
                clauses.append(c)

        return clauses if clauses else [cleaned]

    def _unfold_shared_verbs(self, clauses: list[str]) -> list[str]:
        """
        Unfolds single clauses containing shared verbs with coordinated items into individual sub-clauses.
        Example: 'Abre Chrome, Discord y la carpeta de descargas' -> ['abre Chrome', 'abre Discord', 'abre la carpeta de descargas']
        """
        expanded: list[str] = []
        _COMPOUND_NAMES = {
            "visual studio code", "league of legends", "fast and furious", "call of duty",
            "grand theft auto", "world of warcraft", "age of empires", "the witcher", "rock and roll"
        }

        for c in clauses:
            clean_c = c.strip()
            # 1. Shared open verb
            open_m = re.match(r"^(abre|abrir|open|inicia|iniciar|lanza|lanzar)\s+(.+)$", clean_c, re.I)
            if open_m:
                verb = open_m.group(1)
                targets_str = open_m.group(2).strip()
                if targets_str.lower() not in _COMPOUND_NAMES and ("," in targets_str or " y " in targets_str.lower() or " e " in targets_str.lower()):
                    raw_items = re.split(r",\s*|\s+(?:y|e)\s+", targets_str, flags=re.I)
                    items = [it.strip("?!.,; ") for it in raw_items if len(it.strip("?!.,; ")) > 1]
                    if len(items) > 1:
                        for item in items:
                            expanded.append(f"{verb} {item}")
                        continue

            # 2. Shared delete verb
            del_m = re.match(r"^(elimina|eliminar|borra|borrar|delete|remove)\s+(.+)$", clean_c, re.I)
            if del_m:
                verb = del_m.group(1)
                targets_str = del_m.group(2).strip()
                if "," in targets_str or " y " in targets_str.lower():
                    raw_items = re.split(r",\s*|\s+(?:y|e)\s+", targets_str, flags=re.I)
                    items = [it.strip("?!.,; ") for it in raw_items if len(it.strip("?!.,; ")) > 1]
                    if len(items) > 1:
                        for item in items:
                            expanded.append(f"{verb} {item}")
                        continue

            expanded.append(clean_c)

        return expanded

    def parse_intent_list(self, text: str, ultra_mode: Optional[bool] = None) -> list[ParsedIntent]:
        """
        Parses a single or compound request into one or more structured ParsedIntent objects.
        Supports multitasking sentences, macro expansion, multi-clause splitting, shared-verb unfolding,
        and dependency/subordination resolution for both Base Mode and Ultra Mode.
        """
        text_clean = text.strip()
        if not text_clean:
            return [ParsedIntent(intent=IntentType.UNKNOWN, confidence=0.0)]

        is_ultra = self.ultra_mode if ultra_mode is None else ultra_mode

        # ── 1. Macro trigger check: expand commands if matched ──
        if self.macro_manager:
            matched_macro = self.macro_manager.match_trigger(text_clean)
            if matched_macro and matched_macro.commands:
                logger.info(f"[NLU-Macro] Trigger matched macro '{matched_macro.name}'. Expanding {len(matched_macro.commands)} commands.")
                expanded: list[ParsedIntent] = []
                for cmd in matched_macro.commands:
                    expanded.extend(self.parse_intent_list(cmd, ultra_mode=is_ultra))
                return expanded

        # ── 2. Ultra Mode voice toggle check ──
        toggle_res = self._check_ultra_mode_toggle(text_clean)
        if toggle_res:
            return [toggle_res]

        # ── 2.5. Model Change voice toggle check ──
        model_change_res = self._check_model_change(text_clean)
        if model_change_res:
            return [model_change_res]

        # ── 3. Ultra Mode Path: Bypass pattern matching and ask LLM directly ──
        if is_ultra:
            logger.info(f"[NLU-UltraMode] Classifying query strictly via LLM: '{text_clean[:60]}'")
            llm_results = self._llm_classify_multi_intent(text_clean)
            if not llm_results:
                single = self.parse(text_clean, ultra_mode=True)
                llm_results = [single] if single else []

            # Check if any classified intent is a macro run, and expand its commands (strictly validated)
            expanded_results: list[ParsedIntent] = []
            for item in llm_results:
                if item.intent == IntentType.MACRO_CONTROL and item.parameters.get("action") == "run":
                    macro_name = item.parameters.get("name", "")
                    macro_obj = self.macro_manager.get_macro(macro_name) if self.macro_manager else None
                    if not macro_obj and self.macro_manager:
                        macro_obj = self.macro_manager.match_trigger(macro_name)
                    # Strict validation: macro MUST match user query with total coincidence
                    if macro_obj and self.macro_manager and (self.macro_manager.matches_query(macro_obj, text_clean) or self.macro_manager.matches_query(macro_obj, macro_name)):
                        if macro_obj.commands:
                            logger.info(f"[NLU-UltraMode] Expanding LLM classified macro '{macro_obj.name}' into {len(macro_obj.commands)} commands.")
                            for cmd in macro_obj.commands:
                                expanded_results.extend(self.parse_intent_list(cmd, ultra_mode=is_ultra))
                            continue
                    else:
                        logger.warning(f"[NLU-UltraMode] Rejected macro '{macro_name}' due to lack of total coincidence with query '{text_clean}'. Falling back to conversational/general.")
                        continue
                expanded_results.append(item)
            return expanded_results if expanded_results else [ParsedIntent(intent=IntentType.UNKNOWN, confidence=0.0)]

        # ── 3.5. Auto-Ultra Path: Syntactic Complexity & Contextual Reference Detection ──
        if self.auto_ultra:
            has_history = False
            if hasattr(self, "session_manager") and self.session_manager:
                try:
                    active_sess = self.session_manager.get_active_session()
                    has_history = bool(active_sess and getattr(active_sess, "turns", []))
                except Exception:
                    pass
            analysis = self.syntactic_analyzer.analyze(text_clean, has_session_history=has_history)

            # ── Detect unresolvable anaphora: pronoun/enclitic without session context ──
            # These markers signal "this query cannot be classified correctly in isolation".
            # NOTE: elliptical_continuation ("y qué...", "y cuál...") is intentionally excluded from preemptive latch.
            _ANAPHORA_REASONS = {
                "enclitic_orphan_verb",   # "resúmelo", "ábrelo", "guárdalo" — verb with no prior subject
                "possessive_anaphora",    # "sus estadísticas" / "su edad"
                "pronoun_reference",      # "de él", "sobre ella", "sobre eso"
            }
            has_unresolvable_anaphora = (
                any(r.startswith(tuple(_ANAPHORA_REASONS)) for r in analysis.reasons)
                and not has_history
            )

            if has_unresolvable_anaphora and not self.ultra_mode:
                # Activate Ultra Mode PERMANENTLY — pronoun without referent in history
                self.ultra_mode = True
                self.ultra_mode_activated_by_nlu = True
                logger.info(
                    f"[NLU-AutoUltra] Unresolvable anaphora detected "
                    f"(reasons={analysis.reasons}, no session history). "
                    f"Ultra Mode activated PERMANENTLY."
                )

            if analysis.should_auto_ultra:
                logger.info(f"[NLU-AutoUltra] Complex or contextual structure detected (reasons={analysis.reasons}). Activating Ultra Mode LLM classification.")

                llm_results = self._llm_classify_multi_intent(text_clean)

                # ── Latch post-LLM: anaphora present but LLM returned vague/empty result ──
                _ANAPHORA_ALL = {
                    "enclitic_orphan_verb",
                    "possessive_anaphora",
                    "pronoun_reference",
                    "elliptical_continuation",
                }
                has_anaphora = any(r.startswith(tuple(_ANAPHORA_ALL)) for r in analysis.reasons)
                if has_anaphora and not self.ultra_mode:
                    all_vague = (
                        not llm_results
                        or all(
                            r.intent in (IntentType.GENERAL_CHAT, IntentType.UNKNOWN)
                            and r.confidence < 0.85
                            for r in (llm_results or [])
                        )
                    )
                    if all_vague:
                        self.ultra_mode = True
                        self.ultra_mode_activated_by_nlu = True
                        logger.info(
                            f"[NLU-AutoUltra] Anaphora detected with vague LLM classification result (reasons={analysis.reasons}). "
                            f"Ultra Mode activated PERMANENTLY."
                        )

                if not llm_results:
                    single = self.parse(text_clean, ultra_mode=True)
                    if single and single.intent not in (IntentType.UNKNOWN, IntentType.GENERAL_CHAT):
                        llm_results = [single]
                    else:
                        llm_results = None

                if llm_results:
                    expanded_results: list[ParsedIntent] = []
                    for item in llm_results:
                        if item.intent == IntentType.MACRO_CONTROL and item.parameters.get("action") == "run":
                            macro_name = item.parameters.get("name", "")
                            macro_obj = self.macro_manager.get_macro(macro_name) if self.macro_manager else None
                            if not macro_obj and self.macro_manager:
                                macro_obj = self.macro_manager.match_trigger(macro_name)
                            if macro_obj and self.macro_manager and (self.macro_manager.matches_query(macro_obj, text_clean) or self.macro_manager.matches_query(macro_obj, macro_name)):
                                if macro_obj.commands:
                                    logger.info(f"[NLU-AutoUltra] Expanding LLM classified macro '{macro_obj.name}' into {len(macro_obj.commands)} commands.")
                                    for cmd in macro_obj.commands:
                                        expanded_results.extend(self.parse_intent_list(cmd, ultra_mode=False))
                                    continue
                            else:
                                logger.warning(f"[NLU-AutoUltra] Rejected macro '{macro_name}' due to lack of total coincidence with query '{text_clean}'.")
                                continue
                        expanded_results.append(item)
                    if expanded_results:
                        return expanded_results



        # ── 4. Standard Base Mode Fast Path with Advanced Clause Splitting & Heuristics ──
        raw_clauses = self._split_complex_query(text_clean)
        clauses = self._unfold_shared_verbs(raw_clauses)

        if len(clauses) <= 1:
            res = self.parse(text, ultra_mode=False)
            res.id = 0
            # Check if this single intent is an email send requesting research / generative drafting
            if res.intent == IntentType.EMAIL and res.parameters.get("action") == "send":
                body_topic = res.parameters.get("body", "")
                to_addr = res.parameters.get("to", "")
                subj = res.parameters.get("subject", "Mensaje desde Koko Assistant")
                _is_generative = any(w in body_topic.lower() for w in (
                    "de que va", "de qué va", "cómo funciona", "como funciona", "de qué trata", "de que trata",
                    "explicando", "explicándole", "explicandole", "contando", "informando", "resumen de",
                    "últimas noticias", "ultimas noticias", "noticias de", "detalles de", "sobre ", "acerca de",
                    "trailers", "tráilers", "trailer", "tráiler", "enlaces", "links"
                ))
                if _is_generative and body_topic and body_topic != "$output":
                    # Derive clean query for research
                    clean_q = re.sub(r'^(?:explicando(?:le)?|contando(?:le)?|informando(?:le)?|resumiendo|con\s+un\s+resumen\s+de|con\s+informaci[oó]n\s+de|sobre|acerca\s+de)\s+', '', body_topic, flags=re.I).strip()
                    
                    # Derive smart subject if generic
                    if not subj or subj == "Mensaje desde Koko Assistant":
                        topic_title = re.sub(r'\s+(?:y\s+con\s+enlaces.*|con\s+enlaces.*|y\s+trailers.*|con\s+trailers.*)$', '', clean_q, flags=re.I).strip()
                        topic_title = re.sub(r'^(?:de\s+que\s+va|de\s+qu[eé]\s+trata|c[oó]mo\s+funciona|la|el|las|los)\s+', '', topic_title, flags=re.I).strip()
                        has_trailers = any(w in body_topic.lower() for w in ("trailer", "trailers", "tráiler", "tráilers"))
                        suffix = " - Información y Tráilers" if has_trailers else " - Información"
                        subj = f"{topic_title.title()}{suffix}" if topic_title else "Información solicitada"

                    # Determine if web_research or general_chat
                    from koko.tools.web_research import needs_search
                    is_search = needs_search(clean_q) or any(w in clean_q.lower() for w in ("trailer", "trailers", "pelicula", "película", "spiderman", "estreno", "noticias", "precio", "resultado"))
                    intent_0_type = IntentType.WEB_RESEARCH if is_search else IntentType.GENERAL_CHAT

                    i0 = ParsedIntent(
                        id=0,
                        intent=intent_0_type,
                        parameters={"query": clean_q},
                        confidence=0.98
                    )
                    i1 = ParsedIntent(
                        id=1,
                        intent=IntentType.EMAIL,
                        parameters={"action": "send", "to": to_addr, "subject": subj, "body": "$output", "draft_smart": True},
                        confidence=0.98,
                        depends_on=0,
                        input_binding={"body": "$output"}
                    )
                    return [i0, i1]

            return [res]

        results: list[ParsedIntent] = []
        for idx, clause in enumerate(clauses):
            parsed = self.parse(clause, ultra_mode=False)
            parsed.id = idx
            results.append(parsed)

        # ── 5. Cross-Clause Context, Dependency & Subordination Resolution ──
        # Track known entities (files, destinations, search queries, channels, apps)
        extracted_entities: dict[str, str] = {}
        for idx, p in enumerate(results):
            if p.intent == IntentType.FILE_OPS:
                if p.parameters.get("source"):
                    extracted_entities["file"] = p.parameters["source"]
                elif p.parameters.get("target"):
                    extracted_entities["file"] = p.parameters["target"]
                if p.parameters.get("destination"):
                    extracted_entities["dest_folder"] = p.parameters["destination"]
                elif p.parameters.get("dest"):
                    extracted_entities["dest_folder"] = p.parameters["dest"]
                elif p.parameters.get("folder_hint"):
                    extracted_entities["dest_folder"] = p.parameters["folder_hint"]
            elif p.intent == IntentType.SYSTEM_ACTION and p.parameters.get("target"):
                extracted_entities["app"] = p.parameters["target"]
            elif p.intent == IntentType.WEB_RESEARCH and p.parameters.get("query"):
                extracted_entities["topic"] = p.parameters["query"]

        GENERIC_MEDIA_TERMS = {
            "trailers", "trailer", "algunos trailers", "un trailer", "el trailer", "los trailers",
            "los ultimos trailers", "los últimos trailers", "ultimos trailers", "últimos trailers",
            "videos", "video", "algunos videos", "un video", "el video", "sus videos", "los videos",
            "su ultimo video", "su nuevo video", "canciones", "cancion", "musica", "música",
            "gameplay", "directos", "directo", "clips", "clip", "teaser", "teasers",
            "los ultimos trailers que haya de la pelicula", "los últimos trailers que haya de la película"
        }

        for idx in range(len(results)):
            p = results[idx]
            curr_clause = clauses[idx].lower()

            # A. YouTube generic query enrichment
            if p.intent == IntentType.YOUTUBE_CONTROL:
                q = p.parameters.get("query", "").strip().lower()
                ch = p.parameters.get("channel", "").strip().lower()
                target_str = q or ch
                clean_target_str = re.sub(r'^(?:algunos|algunas|un|una|el|la|los|las|su|sus|que\s+haya\s+de\s+la\s+pel[ií]cula)\s+', '', target_str).strip()
                is_generic = (
                    not target_str
                    or target_str in GENERIC_MEDIA_TERMS
                    or clean_target_str in GENERIC_MEDIA_TERMS
                    or any(g in target_str for g in ["trailers que haya", "trailer que haya", "ultimos trailers", "últimos trailers", "y abras", "y abre", "reprodúcelo", "reproducemelo", "ponlo", "play"])
                )
                if is_generic and idx > 0:
                    prev_c = clauses[idx - 1]
                    cleaned_subject = re.sub(
                        r'^(?:puedes|podrías|podrias|quiero que|me gustaría|me gustaria)?\s*(?:dime|cuenta|cuéntame|contarme|decirme|explicarme|buscar|investigar|hablarme|cuál es|cual es|cuáles son|cuales son)?\s*(?:la\s+trama\s+de|la\s+historia\s+de|de\s+que\s+trata|un poco\s+)?(?:sobre|de)?\s*(?:el\s+juego\s+de|el\s+canal\s+de|la\s+serie\s+de|el\s+libro\s+de|el\s+tema\s+de)?\s*',
                        '',
                        prev_c,
                        flags=re.IGNORECASE
                    ).strip()
                    cleaned_subject = re.sub(r'[\?¿!¡\.]+', '', cleaned_subject).strip()

                    if cleaned_subject and len(cleaned_subject) > 2:
                        enriched_media_query = f"{cleaned_subject} trailer" if any(w in target_str for w in ["trailer", "trailers", "teaser"]) else cleaned_subject
                        p.parameters["query"] = enriched_media_query
                        p.parameters["action"] = "play_video"
                        p.depends_on = idx - 1
                        logger.info(f"[NLU Context] Enriched generic YouTube query with entity '{cleaned_subject}' -> '{enriched_media_query}' (depends_on={idx-1})")

            # B. Subordinate File Reading -> WhatsApp Sending (Data Piping)
            if idx > 0 and p.intent == IntentType.WHATSAPP:
                prev_p = results[idx - 1]
                if prev_p.intent == IntentType.FILE_OPS and prev_p.parameters.get("action") == "read":
                    if any(w in curr_clause for w in ["su contenido", "con su contenido", "el contenido", "lo que pone", "lo que dice", "el archivo", "mándalo", "mandalo", "envíalo", "envialo"]):
                        p.depends_on = idx - 1
                        p.input_binding = {"message": "$output"}
                        logger.info(f"[NLU Context] Linked WhatsApp intent {idx} to file read output {idx-1}")

            # C. Subordinate First Link / Web search navigation
            if idx > 0 and p.intent == IntentType.SYSTEM_ACTION and p.parameters.get("action") == "open_first_link":
                prev_p = results[idx - 1]
                target_val = p.parameters.get("target", "").lower()
                if target_val in ("su web", "su web oficial", "su página", "su pagina", "la web", "la página", "el sitio", "el enlace", "el resultado", "la documentación", "la documentacion"):
                    topic = extracted_entities.get("topic") or prev_p.parameters.get("query", "")
                    if topic:
                        p.parameters["target"] = f"{topic} {target_val}".strip()
                        p.depends_on = idx - 1

            # D. Cross-Question Subordination & Conversational Cooperation
            if idx > 0 and p.intent in (IntentType.GENERAL_CHAT, IntentType.WEB_RESEARCH, IntentType.UNKNOWN):
                prev_p = results[idx - 1]
                prev_clause = clauses[idx - 1]
                if prev_p.intent in (IntentType.GENERAL_CHAT, IntentType.WEB_RESEARCH) or "?" in prev_clause or "¿" in prev_clause:
                    p.depends_on = idx - 1
                    p.cooperative = True
                    combined_question = f"{prev_clause}. Además: {clauses[idx]}"
                    if p.intent == IntentType.WEB_RESEARCH:
                        orig_q = p.parameters.get("query", clauses[idx])
                        p.parameters["query"] = f"{orig_q} (relacionado con: {prev_clause})"
                    elif p.intent == IntentType.GENERAL_CHAT:
                        p.parameters["query"] = combined_question
                    logger.info(f"[NLU Context] Subordinate question '{clauses[idx]}' linked to '{prev_clause}' (cooperative=True)")

            # E. Subordinate Photo/Capture -> Email Sending (Attachment Piping)
            if idx > 0 and p.intent == IntentType.EMAIL:
                prev_p = results[idx - 1]
                if prev_p.intent in (IntentType.CAMERA, IntentType.SCREEN_VISION):
                    p.depends_on = idx - 1
                    p.input_binding = {"attachments": "$path"}
                    logger.info(f"[NLU Context] Linked Email intent {idx} to photo/capture {idx-1}")
                elif prev_p.intent in (IntentType.GENERAL_CHAT, IntentType.WEB_RESEARCH):
                    p.depends_on = idx - 1
                    p.input_binding = {"body": "$output"}
                    p.parameters["draft_smart"] = True
                    logger.info(f"[NLU Context] Linked Email intent {idx} to summary output {idx-1} with draft_smart=True")
                elif prev_p.intent == IntentType.FILE_OPS and prev_p.parameters.get("action") == "read":
                    p.depends_on = idx - 1
                    p.input_binding = {"body": "$output", "attachments": "$path"}
                    logger.info(f"[NLU Context] Linked Email intent {idx} to file read {idx-1}")

            # F. Subordinate File Operation -> Open / Execute Action (e.g. "copia equipacion.png a escritorio y abre la imagen", "mueve reporte.pdf a documentos y ábrelo")
            if idx > 0 and p.intent == IntentType.SYSTEM_ACTION and p.parameters.get("action") in ("open", "execute"):
                prev_p = results[idx - 1]
                if prev_p.intent == IntentType.FILE_OPS:
                    file_target = extracted_entities.get("file")
                    dest_f = extracted_entities.get("dest_folder")
                    raw_tgt = (p.parameters.get("target") or "").lower().strip()

                    GENERIC_FILE_TERMS = {
                        "la imagen", "imagen", "la foto", "foto", "el archivo", "archivo", "el documento", "documento",
                        "el fichero", "fichero", "el video", "video", "el pdf", "pdf", "el txt", "txt", "el informe",
                        "lo que has copiado", "el archivo copiado", "la copia", "el resultado", "lo copiado",
                        "la imagen copiada", "el documento copiado", "ábrela", "ábrelo", "abrelo", "abrela", "abrirlo", "abrirla",
                        "$output", "$target", "$path", "$prev_result"
                    }

                    is_generic_file_target = (
                        not raw_tgt
                        or raw_tgt in GENERIC_FILE_TERMS
                        or any(w in raw_tgt for w in ("la imagen", "el archivo", "el documento", "la foto", "el fichero", "lo copiado", "la copia"))
                    )

                    if is_generic_file_target and file_target:
                        p.parameters["target"] = file_target
                        if dest_f:
                            p.parameters["folder_hint"] = dest_f
                        p.depends_on = idx - 1
                        p.input_binding = {"target": "$target", "folder_hint": "$destFolder"}
                        logger.info(f"[NLU Context] Linked open action '{raw_tgt}' to file '{file_target}' in '{dest_f}' (depends_on={idx-1})")


        return results if results else [self.parse(text, ultra_mode=False)]

    def parse(self, text: str, ultra_mode: Optional[bool] = None) -> ParsedIntent:
        """
        Parses a transcription string into a structured ParsedIntent object.
        """
        text_clean = text.strip().lower()
        if not text_clean:
            return ParsedIntent(intent=IntentType.UNKNOWN, confidence=0.0)

        is_ultra = self.ultra_mode if ultra_mode is None else ultra_mode

        # 0. Check macro trigger
        if self.macro_manager:
            matched_macro = self.macro_manager.match_trigger(text.strip())
            if matched_macro:
                return ParsedIntent(
                    intent=IntentType.MACRO_CONTROL,
                    parameters={"action": "run", "name": matched_macro.name, "commands": matched_macro.commands},
                    confidence=1.0
                )

        # 0.5. Check ultra mode toggle
        toggle_res = self._check_ultra_mode_toggle(text.strip())
        if toggle_res:
            return toggle_res

        # 0.6. Check model change toggle
        model_change_res = self._check_model_change(text.strip())
        if model_change_res:
            return model_change_res

        # 1. Fast Pattern Matching (only when NOT in Ultra Mode)
        if not is_ultra:
            fast_result = self._fast_pattern_match(text_clean)
            if fast_result is not None:
                return fast_result

        # 2. Structured JSON LLM Intent Classifier (Groq / Gemini / Claude)
        llm_intent = self._llm_classify_intent(text)
        if llm_intent is not None:
            resolved_intent = llm_intent if isinstance(llm_intent, ParsedIntent) else llm_intent[0]
            if resolved_intent.intent == IntentType.MACRO_CONTROL and resolved_intent.parameters.get("action") == "run":
                macro_name = resolved_intent.parameters.get("name", "")
                macro_obj = self.macro_manager.get_macro(macro_name) if self.macro_manager else None
                if not macro_obj and self.macro_manager:
                    macro_obj = self.macro_manager.match_trigger(macro_name)
                if not macro_obj or not self.macro_manager or not self.macro_manager.matches_query(macro_obj, text.strip()):
                    logger.warning(f"[NLU] Discarding false positive macro '{macro_name}' for query '{text.strip()}' due to lack of total coincidence.")
                    resolved_intent = None
            if resolved_intent is not None:
                return resolved_intent

        # 3. Check if query is explicitly an ACP coding/repo agent task
        explicit_acp = any(p in text_clean for p in ["tarea de desarrollo", "ejecuta agente", "acp agent", "refactoriza el repositorio"])
        if explicit_acp:
            logger.info(f"ACP dev task requested ('{text[:30]}...'). Routing to ACP Agent.")
            return ParsedIntent(
                intent=IntentType.ACP_DEV_TASK,
                parameters={"prompt": text, "agent": "claude_agent"},
                confidence=0.98
            )

        # 4. LLM BYOK Fallback for general conversation
        response_text = self._llm_conversational_response(text)

        return ParsedIntent(
            intent=IntentType.GENERAL_CHAT,
            confidence=0.90,
            response_text=response_text
        )

    def _parse_llm_json_response(self, raw_json_str: str) -> Optional[Union[ParsedIntent, list[ParsedIntent]]]:
        """Parses LLM JSON response supporting single dict, multi-intent list, and wrapped formats."""
        clean = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_json_str.strip(), flags=re.MULTILINE).strip()
        data = None
        try:
            data = json.loads(clean)
        except Exception:
            # Fallback: regex search for outer array or object
            arr_m = re.search(r"(\[[\s\S]*\])", clean)
            if arr_m:
                try:
                    data = json.loads(arr_m.group(1))
                except Exception:
                    pass
            if data is None:
                obj_m = re.search(r"(\{[\s\S]*\})", clean)
                if obj_m:
                    try:
                        data = json.loads(obj_m.group(1))
                    except Exception:
                        pass

        if data is None:
            logger.warning(f"[NLU-LLM] Failed to parse JSON response '{raw_json_str[:80]}'")
            return None

        # Unwrap objects like {"intents": [...]}, {"actions": [...]}, {"tasks": [...]}
        if isinstance(data, dict):
            for key in ["intents", "actions", "tasks", "commands", "results", "plan"]:
                if key in data and isinstance(data[key], list):
                    data = data[key]
                    break

        if isinstance(data, list):
            results: list[ParsedIntent] = []
            for idx, item in enumerate(data):
                if isinstance(item, dict):
                    intent_str = str(item.get("intent", "")).lower().strip()
                    params = item.get("parameters", {})
                    conf = float(item.get("confidence", 0.95))
                    i_id = item.get("id", idx)
                    dep = item.get("depends_on")
                    coop = bool(item.get("cooperative", False))
                    binding = item.get("input_binding")
                    if intent_str in IntentType.__members__.values():
                        results.append(ParsedIntent(
                            intent=IntentType(intent_str),
                            parameters=params,
                            confidence=conf,
                            id=i_id,
                            depends_on=dep,
                            cooperative=coop,
                            input_binding=binding
                        ))
            return results if results else None

        if isinstance(data, dict):
            intent_str = str(data.get("intent", "")).lower().strip()
            params = data.get("parameters", {})
            conf = float(data.get("confidence", 0.95))
            i_id = data.get("id", 0)
            dep = data.get("depends_on")
            coop = bool(data.get("cooperative", False))
            binding = data.get("input_binding")
            if intent_str in IntentType.__members__.values():
                return ParsedIntent(
                    intent=IntentType(intent_str),
                    parameters=params,
                    confidence=conf,
                    id=i_id,
                    depends_on=dep,
                    cooperative=coop,
                    input_binding=binding
                )

        return None

    def _llm_classify_multi_intent(self, text: str) -> Optional[list[ParsedIntent]]:
        """Classifies compound or single queries via the classifier LLM in Ultra Mode."""
        res = self._llm_classify_intent(text, multi=True)
        if isinstance(res, list):
            return res
        elif isinstance(res, ParsedIntent):
            return [res]
        return None

    def _build_nlu_system_prompt(self) -> str:
        """
        Dynamically builds the NLU system prompt, injecting the core catalog of tools,
        ONLY the currently active user extensions (saving tokens by omitting disabled services),
        and the user's currently configured custom macros.
        """
        prompt = EXHAUSTIVE_NLU_SYSTEM_PROMPT

        # Inject ONLY active extensions (saving tokens on disabled services)
        if self.extension_manager and hasattr(self.extension_manager, "get_active_extensions_prompt"):
            ext_prompt = self.extension_manager.get_active_extensions_prompt()
            if ext_prompt:
                prompt += f"\n\n{ext_prompt}\n"
        elif not self.extension_manager:
            # Fallback schema for standalone tests / environments without an ExtensionManager instance
            prompt += (
                "\n\nHERRAMIENTAS DE EXTENSIÓN:\n"
                "- 'email': Enviar correos (con o sin adjuntos, redacción inteligente con IA), consultar correos no leídos y clasificar/organizar.\n"
                "  * Enviar correo: {\"action\": \"send\", \"to\": \"<email_destinatario>\", \"subject\": \"<asunto>\", \"body\": \"<mensaje_o_$output>\", \"attachments\": [\"<ruta_archivo_o_$path>\"], \"draft_smart\": true|false}\n"
                "  * Consultar correos no leídos: {\"action\": \"check\", \"time_filter\": \"today\"|\"last_24h\"|\"yesterday\"|\"this_week\"|null}\n"
                "  * Clasificar y organizar correos: {\"action\": \"classify\", \"time_filter\": \"today\"|\"last_24h\"|\"yesterday\"|\"this_week\"|null, \"organize_action\": \"label\"|\"move\"|null}\n"
                "- 'youtube_control': Buscar videos, abrir canales o reproducir videos en YouTube.\n"
                "  * Reproducir: {\"action\": \"open_channel|play_video|search\", \"channel\": \"...\", \"query\": \"...\", \"latest\": true|false}\n"
            )

        if self.macro_manager:
            macro_ctx = self.macro_manager.get_macros_context_prompt()
            if macro_ctx:
                prompt += f"\n\n{macro_ctx}\n\n"
                prompt += (
                    "REGLAS CRÍTICAS PARA MACROS:\n"
                    "- COINCIDENCIA TOTAL Y LITERAL OBLIGATORIA: Para clasificar una consulta como 'macro_control' con {\"action\": \"run\"}, la frase del usuario DEBE COINCIDIR DE FORMA COMPLETA Y EXACTA con el nombre de la macro o con uno de sus triggers predefinidos.\n"
                    "- ESTRICTAMENTE PROHIBIDO ACTIVAR MACROS POR COINCIDENCIAS PARCIALES O PALABRAS SUELTAS: Por ejemplo, si el usuario dice 'mp cuatro', 'video en mp4', 'son las cuatro' o 'abre el canal cuatro', NUNCA debes clasificarlo como macro_control de una macro llamada 'club de las cuatro' o similar. Si no hay coincidencia total del comando con el trigger, clasifícalo según su significado real (system_action, general_chat, youtube_control, etc.).\n"
                    "- Si el usuario pide explícitamente crear, modificar/actualizar o eliminar una macro, clasifícalo como 'macro_control' con action 'create', 'update' o 'delete'.\n"
                )
        return prompt

    def _llm_classify_intent(self, text: str, multi: bool = False) -> Optional[Union[ParsedIntent, list[ParsedIntent]]]:
        """
        Structured JSON LLM intent classifier.
        Converts natural language user requests into one or more structured ParsedIntent objects.

        History injection: passes the last 3 turns as structured chat messages (user/assistant)
        so the classifier has full conversational context for pronoun and anaphora resolution.
        """
        system_prompt = self._build_nlu_system_prompt()

        # Build structured history for context — last 3 turns as real chat messages
        nlu_history: list[dict] = []
        if hasattr(self, "session_manager") and self.session_manager:
            try:
                if hasattr(self.session_manager, "get_history_for_nlu"):
                    nlu_history = self.session_manager.get_history_for_nlu(max_turns=5)
                else:
                    # Fallback: build compact history manually
                    active_sess = self.session_manager.get_active_session()
                    if active_sess and getattr(active_sess, "turns", []):
                        for t in active_sess.turns[-3:]:
                            nlu_history.append({"role": "user", "content": t.user})
                            short_a = t.assistant[:180] + "..." if len(t.assistant) > 180 else t.assistant
                            nlu_history.append({"role": "assistant", "content": short_a})
            except Exception:
                pass

        # Determine provider order based on preferred NLU model
        _NLU_ORDER_MAP = {
            "claude-haiku": ["claude", "groq", "gemini"],
            "groq":         ["groq", "gemini", "claude"],
            "gemini":       ["gemini", "groq", "claude"],
        }
        provider_order = _NLU_ORDER_MAP.get(
            getattr(self, "nlu_classifier_model", "auto"),
            ["claude", "groq", "gemini"]
        )

        for provider in provider_order:
            # ── 1. Claude Haiku ─────────────────────────────────────────────
            if provider == "claude" and self.anthropic_api_key and self.anthropic_api_key.startswith("sk-ant-"):
                try:
                    import anthropic
                    client = anthropic.Anthropic(api_key=self.anthropic_api_key)
                    # Build messages: history turns + current query
                    anthropic_messages = [*nlu_history, {"role": "user", "content": text}]
                    res = client.messages.create(
                        model="claude-haiku-4-5-20251001",
                        system=system_prompt,
                        messages=anthropic_messages,
                        max_tokens=800,
                        timeout=4.0
                    )
                    if res.content and res.content[0].text:
                        parsed = self._parse_llm_json_response(res.content[0].text)
                        if parsed:
                            logger.info(f"[NLU-LLM] Classified via Claude Haiku: {parsed}")
                            return parsed
                except Exception as e:
                    logger.warning(f"Claude Anthropic LLM intent classification failed: {e}")

            # ── 2. Groq (Fast LPU) ──────────────────────────────────────────
            elif provider == "groq" and self.groq_api_key and self.groq_api_key.startswith("gsk_"):
                try:
                    from openai import OpenAI
                    client = OpenAI(base_url="https://api.groq.com/openai/v1", api_key=self.groq_api_key)
                    groq_messages = [
                        {"role": "system", "content": system_prompt},
                        *nlu_history,
                        {"role": "user", "content": text}
                    ]
                    # For multi-intent, llama-3.3-70b produces cleaner JSON arrays than gpt-oss-20b.
                    # For single-intent, gpt-oss-20b is faster and supports json_object mode.
                    groq_model_order = (
                        ["llama-3.3-70b-versatile", "openai/gpt-oss-20b"]
                        if multi else
                        ["openai/gpt-oss-20b", "llama-3.3-70b-versatile"]
                    )
                    for g_model in groq_model_order:
                        try:
                            # json_object mode only for single-intent and only on gpt-oss-20b
                            fmt = {"type": "json_object"} if (not multi and g_model == "openai/gpt-oss-20b") else None
                            res = client.chat.completions.create(
                                model=g_model,
                                messages=groq_messages,
                                response_format=fmt if fmt else None,
                                max_tokens=800,
                                timeout=3.5
                            )
                            content = res.choices[0].message.content
                            if content:
                                parsed = self._parse_llm_json_response(content)
                                if parsed:
                                    logger.info(f"[NLU-LLM] Classified via Groq ({g_model}): {parsed}")
                                    return parsed
                        except Exception:
                            continue
                except Exception as e:
                    logger.warning(f"Groq LLM intent classification failed: {e}")


            # ── 3. Gemini Flash Lite ─────────────────────────────────────────
            elif provider == "gemini" and self.gemini_api_key:
                try:
                    from openai import OpenAI
                    client = OpenAI(
                        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
                        api_key=self.gemini_api_key
                    )
                    gemini_messages = [
                        {"role": "system", "content": system_prompt},
                        *nlu_history,
                        {"role": "user", "content": text}
                    ]
                    res = client.chat.completions.create(
                        model="gemini-2.0-flash-lite",
                        messages=gemini_messages,
                        max_tokens=800,
                        timeout=4.0
                    )
                    content = res.choices[0].message.content

                    if content:
                        parsed = self._parse_llm_json_response(content)
                        if parsed:
                            logger.info(f"[NLU-LLM] Classified via Gemini 3.5: {parsed}")
                            return parsed
                except Exception as e:
                    logger.warning(f"Gemini 3.5 LLM intent classification failed: {e}")


        return None

    def _llm_conversational_response(self, text: str) -> str:
        """
        Generates intelligent multilingual chat responses strictly matching the input language (ES, EN, FR).
        Uses Anthropic Claude / Groq / Gemini.
        Injects the last 3 turns of session history so responses are contextually coherent.
        """
        from koko.utils.lang_detect import detect_language
        lang = detect_language(text)

        if lang == "en":
            system_prompt = (
                "You are Koko, an intelligent, elegant AI assistant with full OS automation and computer vision integration. "
                "The user is speaking ENGLISH. Reply in ENGLISH in 1-2 concise sentences. "
                "Do NOT claim that you cannot see the screen or interact with files. "
                "Do NOT use emojis or emoticons under any circumstances."
            )
        else:
            system_prompt = (
                "Eres Koko, un asistente inteligente y altamente eficiente con integración completa en el sistema operativo y visión computacional. "
                "El usuario habla ESPAÑOL. Debes responder SIEMPRE en ESPAÑOL en 1-2 frases concisas y directas. "
                "Nunca digas que no puedes ver la pantalla o que no tienes acceso a archivos o aplicaciones. "
                "No uses emoticonos ni emojis bajo ninguna circunstancia."
            )

        # Build structured conversation history for context
        conv_history: list[dict] = []
        if hasattr(self, "session_manager") and self.session_manager:
            try:
                if hasattr(self.session_manager, "get_history_for_nlu"):
                    conv_history = self.session_manager.get_history_for_nlu(max_turns=5)
                else:
                    active_sess = self.session_manager.get_active_session()
                    if active_sess and getattr(active_sess, "turns", []):
                        for t in active_sess.turns[-3:]:
                            conv_history.append({"role": "user", "content": t.user})
                            short_a = t.assistant[:180] + "..." if len(t.assistant) > 180 else t.assistant
                            conv_history.append({"role": "assistant", "content": short_a})
            except Exception:
                pass

        # Determine provider order — mirrors nlu_classifier_model preference
        _CONV_ORDER_MAP = {
            "claude-haiku": ["claude", "groq", "gemini"],
            "groq":         ["groq", "gemini", "claude"],
            "gemini":       ["gemini", "groq", "claude"],
        }
        conv_provider_order = _CONV_ORDER_MAP.get(
            getattr(self, "nlu_classifier_model", "auto"),
            ["claude", "groq", "gemini"]
        )

        for c_provider in conv_provider_order:
            # 1. Claude Haiku
            if c_provider == "claude" and self.anthropic_api_key and self.anthropic_api_key.startswith("sk-ant-"):
                try:
                    import anthropic
                    client = anthropic.Anthropic(api_key=self.anthropic_api_key)
                    res = client.messages.create(
                        model="claude-haiku-4-5-20251001",
                        max_tokens=800,
                        system=system_prompt,
                        messages=[*conv_history, {"role": "user", "content": text}],
                        timeout=2.5
                    )
                    if res.content and res.content[0].text:
                        return res.content[0].text.strip()
                except Exception as e:
                    logger.warning(f"Claude Anthropic conversational LLM failed: {e}")

            # 2. Groq — use llama-3.3-70b for chat (better conversational quality than gpt-oss-20b)
            elif c_provider == "groq" and self.groq_api_key and self.groq_api_key.startswith("gsk_"):
                try:
                    from openai import OpenAI
                    client = OpenAI(base_url="https://api.groq.com/openai/v1", api_key=self.groq_api_key)
                    for g_model in ["llama-3.3-70b-versatile", "openai/gpt-oss-20b"]:
                        try:
                            res = client.chat.completions.create(
                                model=g_model,
                                messages=[
                                    {"role": "system", "content": system_prompt},
                                    *conv_history,
                                    {"role": "user", "content": text}
                                ],
                                max_tokens=800,
                                timeout=2.5
                            )
                            if res.choices and res.choices[0].message.content:
                                return res.choices[0].message.content.strip()
                        except Exception:
                            continue
                except Exception as e:
                    logger.warning(f"Groq conversational LLM failed: {e}")

            # 3. Gemini Flash Lite
            elif c_provider == "gemini" and self.gemini_api_key:
                try:
                    from openai import OpenAI
                    client = OpenAI(
                        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
                        api_key=self.gemini_api_key
                    )
                    res = client.chat.completions.create(
                        model="gemini-2.0-flash-lite",
                        messages=[
                            {"role": "system", "content": system_prompt},
                            *conv_history,
                            {"role": "user", "content": text}
                        ],
                        max_tokens=800,
                        timeout=2.5
                    )
                    if res.choices and res.choices[0].message.content:
                        return res.choices[0].message.content.strip()
                except Exception as e:
                    logger.warning(f"Gemini 3.5 LLM conversational failed: {e}")

        return f"Entendido. Procesando tu consulta: '{text}'"





    def _fast_pattern_match(self, text: str) -> Optional[ParsedIntent]:
        """
        Quick heuristic pattern parser for all supported intents.
        New in v2: git, shutdown, timer/alarm, file ops, execute, web research, koko account.
        """
        # ── EXTERNAL AI DELEGATION ─────────────────────────────────────────────
        _ext_ai_patterns = [
            # Claude / Anthropic
            (r"(?:pregúntale|preguntale|pregunta|dile|pídele|pidele|consulta(?:le)?)\s+a\s+claude\b(.+)?", "claude"),
            (r"(?:pregúntale|preguntale|pregunta|dile|pídele|pidele|consulta(?:le)?)\s+a\s+anthropic\b(.+)?", "claude"),
            # ChatGPT / OpenAI
            (r"(?:pregúntale|preguntale|pregunta|dile|pídele|pidele)\s+a\s+(?:chat\s*gpt|chatgpt|gpt)\b(.+)?", "chatgpt"),
            (r"(?:pregúntale|preguntale|pregunta|dile|pídele|pidele)\s+a\s+openai\b(.+)?", "chatgpt"),
            # Perplexity
            (r"(?:consulta(?:le)?|busca|pregunta(?:le)?)\s+en\s+perplexity\b(.+)?", "perplexity"),
            (r"(?:pregúntale|preguntale|pregunta|dile)\s+a\s+perplexity\b(.+)?", "perplexity"),
            # Gemini
            (r"(?:pregúntale|preguntale|pregunta|dile|pídele|pidele)\s+a\s+gemini\b(.+)?", "gemini"),
            (r"(?:consulta(?:le)?|pregunta)\s+(?:en\s+)?google\s+gemini\b(.+)?", "gemini"),
            # DeepSeek
            (r"(?:pregúntale|preguntale|pregunta|dile|pídele|pidele)\s+a\s+deepseek\b(.+)?", "deepseek"),
            (r"(?:consulta(?:le)?|busca)\s+en\s+deepseek\b(.+)?", "deepseek"),
        ]
        text_lower = text.lower().strip()
        for pattern, provider in _ext_ai_patterns:
            m = re.search(pattern, text_lower, re.I)
            if m:
                # Extract the query portion (everything after the trigger phrase)
                raw_query = (m.group(1) or "").strip() if m.lastindex and m.lastindex >= 1 else ""
                # Remove leading conjunctions/prepositions
                query = re.sub(r"^(?:que|qué|si|sobre|acerca\s+de|por\s+qué|cómo|como|cuál|cual|cuándo|cuando)\s+", "", raw_query, flags=re.I).strip()
                if not query:
                    query = text  # fallback: send full text if extraction failed
                return ParsedIntent(
                    intent=IntentType.EXTERNAL_AI,
                    parameters={"provider": provider, "query": query, "action": "query"},
                    confidence=0.97,
                )

        # ── MEDIA CONTROL (system video / media keys) ─────────────────────────

        if any(w in text for w in ["pausa el vídeo", "pausa el video", "pausa vídeo", "pausa video"]):
            return ParsedIntent(intent=IntentType.MEDIA_CONTROL, parameters={"action": "pause"}, confidence=0.95)
        if any(w in text for w in ["reproduce el vídeo", "reproduce el video", "continúa el video", "despausa el video"]):
            return ParsedIntent(intent=IntentType.MEDIA_CONTROL, parameters={"action": "play"}, confidence=0.95)
        if any(w in text for w in ["siguiente video", "siguiente vídeo", "siguiente pista de video"]):
            return ParsedIntent(intent=IntentType.MEDIA_CONTROL, parameters={"action": "next"}, confidence=0.93)
        if any(w in text for w in ["video anterior", "vídeo anterior", "anterior video"]):
            return ParsedIntent(intent=IntentType.MEDIA_CONTROL, parameters={"action": "prev"}, confidence=0.93)

        # ── CALCULATOR / MATH ──────────────────────────────────────────────────
        _is_vol_or_sys = any(w in text for w in ["volumen", "volume", "reporte", "ventas", "objetivo", "correo", "email", "alarma", "timer"])
        if not _is_vol_or_sys:
            _math_triggers = [
                "cuánto es", "cuanto es", "cuántos son", "cuantos son", "calcula", "calculate",
                "cuánto da", "cuanto da", "resultado de", "el resultado de", "cuánto equivale"
            ]
            _unit_triggers = [
                "convierte", "convert", "pasa a km", "pasa a millas", "transforma", "en km", "en millas", "en libras",
                "en kg", "en metros", "en pies", "en euros", "en dólares", "en celsius", "en fahrenheit"
            ]
            _date_triggers = [
                "cuántos días hasta", "cuantos dias hasta", "cuántos días quedan", "cuantos dias quedan",
                "qué día es hoy", "que dia es hoy", "fecha de hoy", "qué fecha es", "que fecha es",
                "cuántos días faltan", "cuantos dias faltan", "en cuántos días", "en cuantos dias"
            ]
            if any(w in text for w in _date_triggers):
                return ParsedIntent(intent=IntentType.CALCULATOR, parameters={"expression": text, "type": "date"}, confidence=0.93)
            if re.search(r'\d', text) and any(w in text for w in _unit_triggers):
                return ParsedIntent(intent=IntentType.CALCULATOR, parameters={"expression": text, "type": "unit_conversion"}, confidence=0.93)
            if any(w in text for w in ["% de", "por ciento de", "porciento de", "cuánto es el", "cuanto es el", "calcula", "%"]) and re.search(r'\d+\s*(?:%|por\s+ciento)\s*(?:de)?\s*\d+', text, re.I):
                return ParsedIntent(intent=IntentType.CALCULATOR, parameters={"expression": text, "type": "percentage"}, confidence=0.92)
            if any(w in text for w in _math_triggers) and re.search(r'\d', text):
                return ParsedIntent(intent=IntentType.CALCULATOR, parameters={"expression": text, "type": "math"}, confidence=0.92)

        # ── QUICK NOTES (note_control) ─────────────────────────────────────────
        _note_add_triggers = ["anota", "toma nota", "añade una nota", "agrega una nota", "guarda una nota", "apunta", "add note", "nota:", "apúntate"]
        if any(w in text for w in _note_add_triggers):
            note_m = re.search(r'(?:anota|toma nota|nota:|apunta|agrega una nota|añade una nota|guarda una nota)[:\s]+(.+)', text, re.I)
            note_text = note_m.group(1).strip() if note_m else text
            return ParsedIntent(intent=IntentType.NOTE_CONTROL, parameters={"action": "add", "text": note_text}, confidence=0.95)
        if any(w in text for w in ["mis notas", "muestra mis notas", "lista mis notas", "qué notas tengo", "list notes", "show notes"]):
            return ParsedIntent(intent=IntentType.NOTE_CONTROL, parameters={"action": "list"}, confidence=0.97)
        if any(w in text for w in ["busca en mis notas", "busca la nota", "search notes"]):
            q_m = re.search(r'(?:busca en mis notas|busca la nota|search notes)[:\s]+(.+)', text, re.I)
            return ParsedIntent(intent=IntentType.NOTE_CONTROL, parameters={"action": "search", "query": q_m.group(1).strip() if q_m else ""}, confidence=0.93)

        # ── SYSTEM TELEMETRY (Explicit system stats / telemetry only) ─────────
        if any(w in text for w in ["resumen de telemetría", "resumen de telemetria", "dame la telemetría", "dame la telemetria", "estadísticas de telemetría", "estadisticas de telemetria", "latencia promedio del sistema", "system telemetry stats", "métricas de telemetría", "metricas de telemetria"]):
            return ParsedIntent(intent=IntentType.SYSTEM_TELEMETRY, parameters={}, confidence=0.99)

        # ── Volume ──────────────────────────────────────────────────────────────
        if any(w in text for w in ["máximo", "maximo", "100%", "al 100"]) and "volumen" in text:

            return ParsedIntent(intent=IntentType.VOLUME_CONTROL, parameters={"action": "set", "level": 100}, confidence=0.99)
        if any(w in text for w in ["mínimo", "minimo", "al 0%", "volumen 0"]) and "volumen" in text:
            return ParsedIntent(intent=IntentType.VOLUME_CONTROL, parameters={"action": "set", "level": 0}, confidence=0.99)
        vol_set_match = re.search(r"(?:volumen|volume)\s*(?:al|a)?\s*(\d{1,3})%?", text)
        if vol_set_match:
            level = int(vol_set_match.group(1))
            return ParsedIntent(intent=IntentType.VOLUME_CONTROL, parameters={"action": "set", "level": min(100, max(0, level))}, confidence=0.99)
        if "silencia" in text or "mutea" in text or ("mute" in text and "unmute" not in text and "desmutea" not in text):
            return ParsedIntent(intent=IntentType.VOLUME_CONTROL, parameters={"action": "mute"}, confidence=0.98)
        if "desmutea" in text or "unmute" in text or "activa el sonido" in text:
            return ParsedIntent(intent=IntentType.VOLUME_CONTROL, parameters={"action": "unmute"}, confidence=0.98)
        if "sube el volumen" in text or "más volumen" in text or "volume up" in text:
            return ParsedIntent(intent=IntentType.VOLUME_CONTROL, parameters={"action": "increase", "step": 10}, confidence=0.95)
        if "baja el volumen" in text or "menos volumen" in text or "volume down" in text:
            return ParsedIntent(intent=IntentType.VOLUME_CONTROL, parameters={"action": "decrease", "step": 10}, confidence=0.95)

        # ── Time & Weather ───────────────────────────────────────────────────────
        if any(w in text for w in ["qué hora es", "hora actual", "dime la hora", "what time is it", "que hora es"]):
            return ParsedIntent(intent=IntentType.GET_WEATHER, parameters={"type": "time"}, confidence=0.98)
        # C-1 Fix: "tiempo" solo activa weather con co-señales de clima explícitas
        # Palabras que por sí solas indican consulta de clima (sin necesitar "tiempo")
        _clima_standalone = ["clima", "weather", "temperatura", "lluvia", "lloviendo",
                             "nublado", "pronóstico", "pronostico", "calor", "frio", "fría",
                             "nieva", "tormenta", "granizo", "viento", "forecast"]
        # Co-señales que confirman que "tiempo" se usa en contexto climático
        _clima_cosignals = ["hace", "lluvia", "lloviendo", "sol", "nublado", "pronóstico",
                            "pronostico", "grados", "°", "calor", "fría", "frio", "nieva",
                            "temperatura", "viento", "tormenta"]
        _is_weather_query = (
            any(w in text for w in _clima_standalone)
            or ("tiempo" in text and any(s in text for s in _clima_cosignals))
        )
        if _is_weather_query:
            # Fix city regex: buscar "en [ciudad]" o "de [ciudad]" explícito para no capturar palabras intermedias
            city_match = re.search(r"\b(?:en|de)\s+([a-zA-Z\u00C0-\u00fa]{3,}(?:\s+[a-zA-Z\u00C0-\u00fa]{3,})?)", text)
            city = city_match.group(1).strip().title() if city_match else None
            return ParsedIntent(intent=IntentType.GET_WEATHER, parameters={"type": "weather", "location": city}, confidence=0.95)

        # ── GIT CONTROL ─────────────────────────────────────────────────────────
        git_triggers = {
            "status":   ["git status", "estado del repo", "estado de git", "qué hay en git", "que hay en git"],
            "pull":     ["git pull", "haz pull", "pull del repo", "actualiza el repo"],
            "push":     ["git push", "haz push", "sube los cambios", "push a", "push to", "push al repo"],
            "branch":   ["nueva rama", "crea rama", "create branch", "git branch", "lista las ramas", "list branches"],
            "commit":   ["haz commit", "git commit", "commitea", "confirma los cambios", "make a commit"],
            "merge":    ["haz merge", "git merge", "merge a", "fusiona la rama"],
            "log":      ["git log", "muéstrame el log", "historial de commits", "show commits", "ver historial"],
            "diff":     ["git diff", "qué cambié", "que cambie", "muéstrame los cambios", "show changes"],
            "stash":    ["git stash", "guarda los cambios temporalmente", "stash changes"],
            "clone":    ["git clone", "clona el repositorio", "clone repo"],
            "checkout": ["git checkout", "haz checkout", "checkout a", "cambia de rama",
                         "cambia a la rama", "switch to branch", "switch branch"],
        }
        for cmd, triggers in git_triggers.items():
            if any(t in text for t in triggers):
                extra = {}
                # m-5 Fix: requerir "rama" o "branch" antes del nombre para evitar capturar el remote
                branch_m = re.search(r"(?:rama|branch)\s+([a-zA-Z0-9/_-]+)", text)
                if not branch_m:
                    # Fallback con "a " solo si no viene seguido de remotes conocidos
                    branch_m = re.search(r"\ba\s+(?!origin\b|upstream\b|remote\b)([a-zA-Z0-9/_-]+)", text)
                if branch_m:
                    extra["branch"] = branch_m.group(1)
                msg_m = re.search(r'(?:mensaje|message|con|\")\ *["\']?(.+)["\']?$', text)
                if msg_m:
                    extra["message"] = msg_m.group(1).strip("\"'")
                return ParsedIntent(intent=IntentType.GIT_CONTROL, parameters={"command": cmd, **extra}, confidence=0.97)

        # ── CLOSE ASSISTANT (Dedicated check before PC shutdown) ──────────────
        if re.search(r"^(?:(?:por\s+favor\s+)?(?:ci[eé]rrate|ci[eé]rrate\s+ya|ci[eé]rrate\s+por\s+favor|salir\s+de\s+koko|sal\s+de\s+koko|salir|exit|quit|cierra\s+(?:el\s+)?asistente|cierra\s+koko|cierra\s+(?:la\s+)?app|cierra\s+(?:la\s+)?aplicaci[oó]n|cerrar\s+(?:el\s+)?asistente|cerrar\s+koko|cerrar\s+(?:la\s+)?app|cerrar\s+(?:la\s+)?aplicaci[oó]n|apaga\s+(?:el\s+)?asistente|apaga\s+koko|ap[aá]gate|apagate|cierra\s+el\s+programa|cerrar\s+el\s+programa))[\.!\?]?$", text, re.I):
            return ParsedIntent(
                intent=IntentType.SYSTEM_ACTION,
                parameters={"action": "close", "target": "koko"},
                confidence=0.99
            )

        # ── SHUTDOWN / REBOOT / SLEEP (PC / Windows) ──────────────────────────
        if any(w in text for w in ["cancela el apagado", "cancel shutdown", "abort shutdown", "cancela el reinicio"]):
            return ParsedIntent(intent=IntentType.SHUTDOWN, parameters={"action": "cancel"}, confidence=0.99)
        shutdown_m = re.search(
            r"\b(apaga|apagar|reinicia|reiniciar|restart|shutdown|reboot|suspende|suspend|sleep|hiberna)\b", text
        )
        if shutdown_m and not any(w in text.lower() for w in ["asistente", "koko", "la app", "esta app", "spotify", "música", "musica", "luz", "luces"]):
            if any(w in text.lower() for w in ["ordenador", "pc", "equipo", "computadora", "sistema", "windows", "el pc", "la máquina", "la maquina"]):
                raw = shutdown_m.group(1)
                action = "reboot" if raw in ("reinicia", "reiniciar", "restart", "reboot") else \
                         "sleep" if raw in ("suspende", "suspend", "sleep", "hiberna") else "shutdown"
                params: dict = {"action": action}
                min_m = re.search(r"en\s+(\d+)\s*min", text)
                if min_m:
                    params["delay_minutes"] = int(min_m.group(1))
                return ParsedIntent(intent=IntentType.SHUTDOWN, parameters=params, confidence=0.98)

        # ── SESSION CONTROL (Conversation memory & Sessions) ───────────────────
        if any(w in text for w in [
            "crea una nueva sesión", "crea una nueva sesion", "crear nueva sesión", "crear nueva sesion",
            "inicia una nueva sesión", "inicia una nueva sesion", "nueva sesión", "nueva sesion",
            "nueva conversación", "nueva conversacion", "empezar de cero", "comenzar de nuevo",
            "new session", "start new session", "create new session"
        ]):
            return ParsedIntent(intent=IntentType.SESSION_CONTROL, parameters={"action": "create"}, confidence=0.99)

        if any(w in text for w in ["lista mis sesiones", "lista las sesiones", "mis sesiones", "qué sesiones tengo", "ver sesiones", "list sessions"]):
            return ParsedIntent(intent=IntentType.SESSION_CONTROL, parameters={"action": "list"}, confidence=0.99)

        if any(w in text for w in ["olvida la conversación", "olvida la conversacion", "olvida lo anterior", "reinicia la memoria", "olvida lo que dijimos", "clear memory"]):
            return ParsedIntent(intent=IntentType.SESSION_CONTROL, parameters={"action": "clear_current"}, confidence=0.99)

        restore_session_m = re.search(
            r"(?:regresa|regresar|vuelve|volver|restaura|restaurar|carga|cargar|abre|abrir|recupera|recuperar)\s+(?:a\s+)?(?:la\s+)?sesi[oó]n\s+(?:del?\s+)?(.+)",
            text,
            re.IGNORECASE
        )
        if restore_session_m:
            query_val = restore_session_m.group(1).strip()
            return ParsedIntent(intent=IntentType.SESSION_CONTROL, parameters={"action": "restore", "query": query_val}, confidence=0.98)

        # ── VERBOSITY CONTROL ─────────────────────────────────────────────────
        if any(w in text for w in ["modo conciso", "sé más breve", "se mas breve", "sé breve", "se breve", "respuestas cortas", "modo corto", "concise mode"]):
            return ParsedIntent(intent=IntentType.VERBOSITY_CONTROL, parameters={"level": "concise"}, confidence=0.99)
        if any(w in text for w in ["modo detallado", "sé más detallado", "se mas detallado", "sé detallado", "se detallado", "más detallado", "mas detallado", "explícate más", "explicate mas", "modo explicativo", "respuestas largas", "detailed mode"]):
            return ParsedIntent(intent=IntentType.VERBOSITY_CONTROL, parameters={"level": "detailed"}, confidence=0.99)
        if any(w in text for w in ["modo normal", "verbosidad normal", "modo por defecto", "normal mode"]):
            return ParsedIntent(intent=IntentType.VERBOSITY_CONTROL, parameters={"level": "normal"}, confidence=0.99)

        # ── MIC / VAD CALIBRATION ─────────────────────────────────────────────
        if any(w in text for w in ["calibra el micrófono", "calibra el microfono", "calibrar micrófono", "calibrar microfono", "calibra micro", "calibrar micro", "ajusta la sensibilidad"]):
            return ParsedIntent(intent=IntentType.MIC_CALIBRATE, parameters={}, confidence=0.99)

        # ── GAMING MODE TOGGLE ────────────────────────────────────────────────
        if any(w in text for w in ["desactiva el modo gaming", "desactivar modo gaming", "apaga el modo gaming", "apaga modo gaming", "quita el modo gaming", "salir del modo gaming", "desactiva el modo juego", "salir del modo juego", "gaming mode off", "disable gaming mode"]):
            return ParsedIntent(intent=IntentType.GAMING_MODE_TOGGLE, parameters={"enabled": False}, confidence=0.99)
        if any(w in text for w in ["activa el modo gaming", "activar modo gaming", "pon el modo gaming", "pon modo gaming", "inicia modo gaming", "modo gaming", "activa el modo juego", "inicia modo juego", "modo juego", "gaming mode on", "enable gaming mode", "gaming mode"]):
            return ParsedIntent(intent=IntentType.GAMING_MODE_TOGGLE, parameters={"enabled": True}, confidence=0.99)

        # ── WAKEWORD STANDBY MODE TOGGLE ──────────────────────────────────────
        if any(w in text for w in ["desactiva el modo wakeword", "desactiva modo wakeword", "desactivar modo wakeword", "apaga modo wakeword", "wakeword mode off"]):
            return ParsedIntent(intent=IntentType.WAKEWORD_MODE_TOGGLE, parameters={"enabled": False}, confidence=0.99)
        if any(w in text for w in ["activa el modo wakeword", "activa modo wakeword", "activar modo wakeword", "modo wakeword", "escucha por wakeword", "wakeword mode on", "wakeword mode"]):
            return ParsedIntent(intent=IntentType.WAKEWORD_MODE_TOGGLE, parameters={"enabled": True}, confidence=0.99)

        # ── TIMER / ALARM / RECURRING REMINDERS ────────────────────────────────
        # Reminder patterns (e.g. "recuérdame tomar agua a las 8", "avísame para la reunión en 10 minutos")
        reminder_m = re.search(
            r"(?:recu[eé]rdame|recuerdame|av[ií]same|avisame)\s+(?:que\s+tengo\s+que\s+|que\s+|de\s+|para\s+)?(.+?)\s+(?:a\s+las?|en|cada)\s+(.+)",
            text,
            re.IGNORECASE
        )
        if reminder_m:
            lbl = reminder_m.group(1).strip()
            raw_t = reminder_m.group(2).strip()
            params = {"action": "create", "raw_time": raw_t, "label": lbl}
            # Check recurrence in raw_t / text
            if any(w in text for w in ["cada día", "cada dia", "todos los días", "todos los dias", "diariamente", "diario", "every day"]):
                params["repeat"] = "daily"
            elif any(w in text for w in ["de lunes a viernes", "días laborables", "dias laborables", "laborables"]):
                params["repeat"] = "weekdays"
            elif "cada" in text:
                params["repeat"] = "interval"

            _is_alarm = (
                re.search(r"\d{1,2}[:h]\d{2}", raw_t)
                or "a las" in text
                or any(w in raw_t for w in ["tarde", "noche", "mañana", "madrugada", "pm", "am"])
            )
            params["type"] = "alarm" if _is_alarm else "timer"
            if params["type"] == "timer":
                mins_m = re.search(r"(\d+)\s*min", raw_t)
                secs_m = re.search(r"(\d+)\s*seg", raw_t)
                hrs_m = re.search(r"(\d+)\s*(?:hora|h)", raw_t)
                total = (int(hrs_m.group(1)) * 3600 if hrs_m else 0) + (int(mins_m.group(1)) * 60 if mins_m else 0) + (int(secs_m.group(1)) if secs_m else 0)
                if total:
                    params["seconds"] = total
            return ParsedIntent(intent=IntentType.TIMER_ALARM, parameters=params, confidence=0.98)

        timer_m = re.search(
            r"(?:pon|crea|set|start|nuevo|create|despi[eé]rtame)\s+(?:un\s+)?(?:temporizador|timer|alarma|alarm)?\s*(?:de|para|a las?)?\s*(.+)", text
        )
        if timer_m and any(kw in text for kw in ["temporizador", "timer", "alarma", "alarm", "despiértame", "despiertame", "minuto", "segundo", "a las"]):
            raw_time = timer_m.group(1).strip()
            params = {"action": "create", "raw_time": raw_time}
            
            # Recurrence detection
            if any(w in text for w in ["cada día", "cada dia", "todos los días", "todos los dias", "diariamente", "diario", "every day", "daily"]):
                params["repeat"] = "daily"
            elif any(w in text for w in ["de lunes a viernes", "días laborables", "dias laborables", "laborables", "weekdays"]):
                params["repeat"] = "weekdays"
            elif "cada" in text and ("hora" in text or "minuto" in text):
                params["repeat"] = "interval"

            # Detect alarm vs timer
            _is_alarm = (
                re.search(r"\d{1,2}[:h]\d{2}", raw_time)          # HH:MM format
                or "a las" in text                                  # "a las X" consumed by regex
                or re.search(r"\b(alarma|alarm|despi[eé]rtame)\b", text) # user said "alarma" or "despiértame"
                or any(w in raw_time for w in ["tarde", "noche", "mañana", "madrugada", "pm", "am"])
            )
            if _is_alarm:
                params["type"] = "alarm"
            else:
                params["type"] = "timer"
                hrs_m = re.search(r"(\d+)\s*(?:hora|h)", raw_time)
                mins_m = re.search(r"(\d+)\s*min", raw_time)
                secs_m = re.search(r"(\d+)\s*seg", raw_time)
                total = (int(hrs_m.group(1)) * 3600 if hrs_m else 0) + (int(mins_m.group(1)) * 60 if mins_m else 0) + (int(secs_m.group(1)) if secs_m else 0)
                if total:
                    params["seconds"] = total
            return ParsedIntent(intent=IntentType.TIMER_ALARM, parameters=params, confidence=0.97)

        if any(w in text for w in ["lista mis alarmas", "lista mis timers", "mis alarmas", "mis temporizadores", "list timers", "list alarms"]):
            return ParsedIntent(intent=IntentType.TIMER_ALARM, parameters={"action": "list"}, confidence=0.97)
        cancel_timer_m = re.search(r"(?:cancela|cancel|elimina|delete)\s+(?:el\s+)?(?:temporizador|timer|alarma|alarm)", text)
        if cancel_timer_m:
            id_m = re.search(r"(?:número|id|#)?\s*(\d+)", text)
            return ParsedIntent(intent=IntentType.TIMER_ALARM,
                                parameters={"action": "cancel", "timer_id": int(id_m.group(1)) if id_m else None},
                                confidence=0.97)

        # ── SCREEN VISION (Multimodal Screen Inspection) ──────────────────────
        vision_triggers = [
            "mira mi pantalla", "mira la pantalla", "qué hay en mi pantalla", "que hay en mi pantalla",
            "qué hay en la pantalla", "que hay en la pantalla", "qué ves en mi pantalla", "que ves en mi pantalla",
            "qué ves en la pantalla", "que ves en la pantalla", "mira esto", "analiza mi pantalla",
            "analiza la pantalla", "explica lo que ves", "mira el error", "explica este error",
            "qué error hay en mi pantalla", "que error hay en mi pantalla", "lee lo que hay en pantalla",
            "lee la pantalla", "look at my screen", "what is on my screen", "read my screen",
            "analyze my screen", "check my screen", "mira la imagen", "qué tengo en pantalla",
            "captura la pantalla", "captura de pantalla", "toma una captura", "haz una captura", "saca una captura"
        ]
        if any(vt in text.lower() for vt in vision_triggers) or re.search(r'\b(?:mira|analiza|explica|lee|error|tengo|hay|ves|dime|qu[eé]|look|see|check|read|captura|foto)\b.*\b(?:pantalla|screen)\b', text, re.I):
            query_clean = re.sub(r'^(?:koko|por\s+favor|oye)\s+', '', text, flags=re.I).strip()
            return ParsedIntent(
                intent=IntentType.SCREEN_VISION,
                parameters={"query": query_clean},
                confidence=0.98
            )

        # ── FILE OPS ──────────────────────────────────────────────────────────
        _delete_verbs = r"(?:elimina|borra|delete|remove)"
        file_read_m = re.search(r"(?:archivo|file|documento)\s+(?:de\s+)?([a-zA-Z0-9_\.-]+\.[a-zA-Z0-9]{2,4})", text)
        # Fix: evitar que file_read_m capture "elimina el archivo X.yaml" como lectura
        if file_read_m and re.search(_delete_verbs, text[:file_read_m.start() + 15]):
            file_read_m = None
        if not file_read_m:
            file_read_m = re.search(r"(?:lee|leer|read|cat|qu\u00e9\s+dice|que\s+dice|contenido\s+de)\s+(?:el\s+archivo\s+)?([a-zA-Z0-9_\.-]+(?:\.[a-zA-Z0-9]{2,4})?)", text)
        if file_read_m:
            target_file = file_read_m.group(1).strip()
            # Try to extract search term if user asked e.g. "las habilidades que tiene charizard"
            query_m = re.search(r"(?:habilidades|dime|busca|encuentra|sobre)\s+(?:que\s+tiene\s+)?([a-zA-Z0-9\u00C0-\u00fa_-]+)", text)
            query_term = query_m.group(1).strip() if query_m else ""
            return ParsedIntent(intent=IntentType.FILE_OPS,
                                parameters={"action": "read", "target": target_file, "query": query_term},
                                confidence=0.96)

        # C-2 Fix: delete_m extrae target y folder_hint por separado
        file_delete_m = re.search(
            r"(?:elimina|borra|delete|remove)\s+"
            r"(?:(?:el|la)\s+)?(?:archivo|carpeta|folder|file|directorio)?\s*"
            r"([a-zA-Z0-9_\.-]+(?:\.[a-zA-Z0-9]{2,5})?)"
            r"(?:\s+(?:del\s+directorio|de\s+la\s+carpeta|del|de\s+la|de|en\s+el\s+directorio|en\s+la\s+carpeta|en\s+el|en)\s+([a-zA-Z0-9À-ú_\.-]+))?",
            text,
            re.I
        )
        if file_delete_m:
            target = file_delete_m.group(1).strip()
            folder = file_delete_m.group(2).strip() if file_delete_m.group(2) else None
            if target and target.lower() not in ("el", "la", "un", "una", "los", "las", "este", "esta", "mi", "tu"):
                params = {"action": "delete", "target": target}
                if folder:
                    params["folder_hint"] = folder
                return ParsedIntent(intent=IntentType.FILE_OPS,
                                    parameters=params, confidence=0.96)
        file_move_m = re.search(r"(?:mueve|mover|move)\s+(?:el\s+)?(?:archivo|carpeta|file)?\s*(.+?)\s+(?:a|to)\s+(.+)", text)
        if file_move_m:
            return ParsedIntent(intent=IntentType.FILE_OPS,
                                parameters={"action": "move", "source": file_move_m.group(1).strip(), "destination": file_move_m.group(2).strip()},
                                confidence=0.95)
        file_copy_m = re.search(r"(?:haz\s+copia\s+de\s+|copia|copiar|copy|duplica|duplicar|clona|clonar)\s*(?:el\s+)?(?:archivo|carpeta|file)?\s*(.+?)\s+(?:a|to|en)\s+(.+)", text, re.I)
        if file_copy_m:
            return ParsedIntent(intent=IntentType.FILE_OPS,
                                parameters={"action": "copy", "source": file_copy_m.group(1).strip(), "destination": file_copy_m.group(2).strip()},
                                confidence=0.95)

        # Bug #2: Patrón invertido español: "copia a DEST SOURCE" → source=SOURCE, destination=DEST
        file_copy_inv_m = re.search(r"(?:copia|copiar|copy|duplica|duplicar)\s+a\s+(\S+)\s+(.+)", text, re.I)
        if file_copy_inv_m:
            dest_token = file_copy_inv_m.group(1).strip()
            source_token = file_copy_inv_m.group(2).strip()
            return ParsedIntent(intent=IntentType.FILE_OPS,
                                parameters={"action": "copy", "source": source_token, "destination": dest_token},
                                confidence=0.93)
        file_rename_m = re.search(r"(?:renombra|renombrar|rename)\s+(.+?)\s+(?:como|a|to|as)\s+(.+)", text)
        if file_rename_m:
            return ParsedIntent(intent=IntentType.FILE_OPS,
                                parameters={"action": "rename", "source": file_rename_m.group(1).strip(), "new_name": file_rename_m.group(2).strip()},
                                confidence=0.95)
        file_list_m = re.search(r"(?:lista|listar|muestra|list|show)\s+(?:la\s+)?(?:carpeta|folder|directorio|archivos de)\s+(.+)", text)
        if file_list_m:
            return ParsedIntent(intent=IntentType.FILE_OPS,
                                parameters={"action": "list", "target": file_list_m.group(1).strip()}, confidence=0.93)

        # File Write / Create / Save patterns (e.g. "quiero que añadas un resumen de nuestra conversacion en un archivo llamado hola.txt en el escritorio")
        file_write_m = re.search(
            r"(?:(?:quiero\s+que\s+)?(?:me\s+)?(?:a[ñn]adas|a[ñn]ade|a[ñn]adir|crea|crear|guarda|guardar|guardes|escribe|escribir|pon|poner|ponlo|salva|salvar))\s+"
            r"(?:(?:esto|eso|el\s+resultado|un\s+resumen|el\s+resumen|el\s+texto|el\s+archivo|un\s+archivo|un\s+documento)(?:\s+de\s+(?:esta|nuestra|la)\s+conversaci[oó]n|\s+que\s+hiciste\s+antes)?\s+)?"
            r"(?:(?:y\s+)?(?:lo\s+)?(?:pongas|guardes|a[ñn]adas|escribas)\s+)?"
            r"(?:en\s+)?(?:un\s+)?(?:nuevo\s+)?"
            r"(?:documento(?:\s+de\s+texto)?|archivo(?:\s+de\s+texto)?|fichero|file|txt)"
            r"(?:\s*(?:llamado|nombrado|titulado|con\s+nombre|name)?\s*([a-zA-Z0-9À-ú_\.-]+\.[a-zA-Z0-9]{2,5}|[a-zA-Z0-9À-ú_\.-]+))?"
            r"(?:\s+(?:del\s+directorio\s+de|de\s+la\s+carpeta\s+de|en\s+el\s+directorio\s+de|en\s+la\s+carpeta\s+de|en\s+el\s+directorio|en\s+la\s+carpeta|en\s+el|en\s+la|al|en)\s+([a-zA-Z0-9À-ú_\.-]+))?",
            text,
            re.I
        )
        if file_write_m:
            target_name = file_write_m.group(1).strip() if file_write_m.group(1) else ""
            _INVALID_FILENAMES = {
                "y", "e", "o", "u", "el", "la", "un", "una", "los", "las", "este", "esta", "mi", "tu",
                "documento", "archivo", "fichero", "file", "texto", "nuevo", "nueva",
                "y lo guardes", "y guardalo", "guardalo", "guardes", "lo guardes", "guardar", "guardado",
                "y lo guardas", "y salvalo", "salvalo", "salvar", "salves"
            }
            if not target_name or target_name.lower() in _INVALID_FILENAMES or target_name.lower().startswith("y ") or "guard" in target_name.lower() or target_name.lower().startswith("y."):
                target_name = "resumen.txt" if ("resumen" in text.lower() or "resume" in text.lower()) else "documento.txt"

            folder = file_write_m.group(2).strip() if file_write_m.group(2) else None
            # Check if there is explicit content inside the sentence (e.g. "con el texto: Hola mundo")
            content_m = re.search(r"(?:con\s+(?:el\s+)?(?:contenido|texto|mensaje|lo\s+siguiente)[:\s]+)(.+)", text, re.I)
            is_conv_summary = any(w in text.lower() for w in ("resumen de nuestra conversacion", "resumen de esta conversacion", "resumen de la conversacion", "resumen de nuestra conversación", "resumen de esta conversación", "resumen de la conversación"))
            if content_m:
                content_val = content_m.group(1).strip()
            elif is_conv_summary:
                content_val = "$conversation_summary"
            else:
                content_val = "$output"

            params = {"action": "write", "target": target_name, "content": content_val}
            if folder:
                params["folder_hint"] = folder

            return ParsedIntent(
                intent=IntentType.FILE_OPS,
                parameters=params,
                confidence=0.96,
                depends_on=0 if content_val == "$output" else None,
                input_binding={"content": "$output"} if content_val == "$output" else None
            )

        file_write_direct_m = re.search(
            r"(?:(?:quiero\s+que\s+)?(?:me\s+)?(?:crea|crear|guarda|guardar|escribe|escribir|a[ñn]ade|a[ñn]adir))\s+(?:un\s+)?(?:archivo|documento|fichero)\s+(?:de\s+texto\s+)?(?:llamado|nombrado)?\s*([a-zA-Z0-9_\.-]+\.[a-zA-Z0-9]{2,5})\s*(?:(?:en\s+el\s+|en\s+la\s+|en\s+)([a-zA-Z0-9À-ú_\.-]+)\s*)?(?:con\s+(?:el\s+)?(?:contenido|texto|mensaje)?\s*(.+))?",
            text,
            re.I
        )
        if file_write_direct_m:
            target_name = file_write_direct_m.group(1).strip()
            folder_val = file_write_direct_m.group(2).strip() if file_write_direct_m.group(2) else None
            content_val = file_write_direct_m.group(3).strip() if file_write_direct_m.group(3) else "$output"
            params = {"action": "write", "target": target_name, "content": content_val}
            if folder_val:
                params["folder_hint"] = folder_val
            return ParsedIntent(
                intent=IntentType.FILE_OPS,
                parameters=params,
                confidence=0.96,
                depends_on=0 if content_val == "$output" else None,
                input_binding={"content": "$output"} if content_val == "$output" else None
            )

        # ── YOUTUBE CONTROL (Channels, Videos, Search) ─────────────────────────
        # 1. Open Creator Channel (e.g. "abre el canal de youtube de Folagor", "canal de youtube de Ibai", "abre el canal de Folagor")
        yt_channel_m = re.search(
            r"(?:abre|abrir|ve\s+al|visita|pon|muestra)?\s*(?:el\s+)?canal\s+(?:de\s+youtube\s+de|de\s+yt\s+de|de\s+youtube\s+|de\s+yt\s+|de\s+)?([a-zA-Z0-9À-ú\s._-]+)",
            text,
            re.I
        )
        if yt_channel_m and ("canal" in text or "youtube" in text or "yt" in text):
            raw_ch = yt_channel_m.group(1).strip()
            # If "canal" or "youtube" is in text, extract creator
            clean_ch = re.sub(r'^(?:youtube|yt|de\s+youtube|de\s+yt)\s+', '', raw_ch, flags=re.I).strip()
            clean_ch = re.sub(r'\s+(?:en\s+youtube|en\s+yt|por\s+favor)$', '', clean_ch, flags=re.I).strip()
            if clean_ch and len(clean_ch) >= 2 and ("canal" in text or "youtube" in text):
                return ParsedIntent(
                    intent=IntentType.YOUTUBE_CONTROL,
                    parameters={"action": "open_channel", "channel": clean_ch},
                    confidence=0.99
                )

        # 2. Play latest or specific video (e.g. "reproduce el ultimo video de Folagor", "pon el nuevo video de X", "reproduce su ultimo video")
        yt_latest_m = re.search(
            r"(?:reproduce|reproducir|pon|poner|play|abre|abrir)\s+(?:el\s+|su\s+)?(?:[úu]ltimo\s+video|nuevo\s+video|reciente\s+video)\s*(?:de\s+)?([a-zA-Z0-9À-ú\s._-]*)",
            text,
            re.I
        )
        if yt_latest_m:
            creator_name = yt_latest_m.group(1).strip()
            creator_name = re.sub(r"\s+(?:en\s+youtube|en\s+yt|por\s+favor)$", "", creator_name, flags=re.I).strip()
            return ParsedIntent(
                intent=IntentType.YOUTUBE_CONTROL,
                parameters={"action": "play_video", "query": creator_name, "channel": creator_name, "latest": True},
                confidence=0.99
            )

        # 3. Play/Search/Open video on YouTube (including derivatives like reprodúcelo, ponla, búscalo, etc.)
        # A. Verb + (en youtube) + (optional QUERY)
        yt_play_m = re.search(
            r"(?:reproduce|reproducir|reprod[uú]cel[oa]s?|reprod[uú]cemel[oa]s?|pon|poner|ponl[oa]s?|ponmel[oa]s?|ponme|ponerme|play|busca|buscar|busques|b[uú]scal[oa]s?|b[uú]scamel[oa]s?|buscame|búscame|encuentra|muestra|muéstrame|mostrar|abre|abrir|abras|[aá]brel[oa]s?|busques\s+y\s+abras|busca\s+y\s+abre)\s+(?:en|de)\s+(?:youtube|yt)(?:\s+(.+))?",
            text,
            re.I
        )
        # B. Verb + QUERY + (en youtube) + optional SUFFIX (e.g. "para animarme")
        if not yt_play_m:
            yt_play_m = re.search(
                r"(?:reproduce|reproducir|reprod[uú]cel[oa]s?|reprod[uú]cemel[oa]s?|pon|poner|ponl[oa]s?|ponmel[oa]s?|ponme|ponerme|play|busca|buscar|busques|b[uú]scal[oa]s?|b[uú]scamel[oa]s?|buscame|búscame|encuentra|muestra|muéstrame|mostrar|abre|abrir|abras|[aá]brel[oa]s?|busques\s+y\s+abras|busca\s+y\s+abre)\s+(.+?)\s+(?:en\s+(?:youtube|yt)|de\s+(?:youtube|yt))(?:\s+(.+))?",
                text,
                re.I
            )
        # C. (en youtube) + Verb + (optional QUERY)
        if not yt_play_m and ("youtube" in text.lower() or "yt" in text.lower()):
            yt_play_m = re.search(r"(?:en\s+(?:youtube|yt))\s+(?:busca|buscar|busques|abre|abrir|abras|pon|poner|reproduce|reproducir|reprod[uú]cel[oa]s?)?\s*(.*)", text, re.I)

        if yt_play_m:
            q_part1 = yt_play_m.group(1).strip() if yt_play_m.group(1) else ""
            q_part2 = yt_play_m.group(2).strip() if (len(yt_play_m.groups()) >= 2 and yt_play_m.group(2)) else ""
            raw_query = f"{q_part1} {q_part2}".strip() if q_part2 else q_part1
            clean_query = re.sub(r'^(?:en\s+(?:youtube|yt)|de\s+(?:youtube|yt))\s+', '', raw_query, flags=re.I).strip()
            clean_query = re.sub(r'\s+(?:en\s+(?:youtube|yt)|de\s+(?:youtube|yt))$', '', clean_query, flags=re.I).strip()
            clean_query = re.sub(r'^(?:y\s+abras|y\s+abre|y\s+pon|y\s+busca)\s*', '', clean_query, flags=re.I).strip()
            
            # Enrich mood music queries
            if any(w in text.lower() for w in ("animarme", "animar", "triston", "tristón", "triste", "desanimado", "levantar el animo", "levantar el ánimo")):
                clean_query = "musica positiva y alegre para animarse"

            if not any(clean_query.startswith(w) for w in ["canal de", "el canal"]):
                return ParsedIntent(
                    intent=IntentType.YOUTUBE_CONTROL,
                    parameters={"action": "play_video", "query": clean_query},
                    confidence=0.98
                )

        # 4. Open YouTube Homepage
        if text.strip().lower() in ("abre youtube", "abrir youtube", "open youtube", "abre yt", "abrir yt"):
            return ParsedIntent(
                intent=IntentType.YOUTUBE_CONTROL,
                parameters={"action": "search", "query": ""},
                confidence=0.99
            )

        # ── OPEN FIRST WEB LINK / ACEPCIÓN / WEBSITE ──────────────────────────
        # Matches: "busca claude y abre el primer enlace", "busca claude y abre la primera acepcion", "entra en claude", "abre la web de claude"
        first_link_m = re.search(
            r"(?:busca|buscar|buscame|búscame|encuentra|abre|abrir)?\s*([a-zA-Z0-9À-ú\s._-]+?)\s+(?:y\s+)?(?:abre|abrir|entra\s+en|entrar\s+en|visita|visitar)\s+(?:el\s+|la\s+)?(?:primer\s+enlace|primer\s+resultado|primera\s+acepci[oó]n|primera\s+opci[oó]n|primer\s+link|primer\s+sitio|la\s+web|la\s+p[aá]gina|el\s+sitio\s+web)(?:\s+que\s+salga|\s+que\s+aparezca|\s+que\s+encuentres)?",
            text,
            re.I
        )
        if not first_link_m:
            first_link_m = re.search(
                r"(?:entra\s+en|entrar\s+en|visita|visitar|abre\s+la\s+web\s+de|abre\s+la\s+p[aá]gina\s+de|abre\s+el\s+sitio\s+de)\s+([a-zA-Z0-9À-ú\s._-]+)",
                text,
                re.I
            )
        if first_link_m:
            query_entity = first_link_m.group(1).strip()
            query_entity = re.sub(r'^(?:busca|buscar|buscame|búscame|encuentra|abre|abrir)\s+', '', query_entity, flags=re.I).strip()
            # Don't capture browser automation targets here — they are handled below with higher specificity
            _ba_targets = {"claude", "chatgpt", "gpt", "gemini", "perplexity", "copilot", "claude.ai"}
            if query_entity and len(query_entity) >= 2 and not any(w in query_entity for w in ["carpeta", "archivo", "folder", "directorio"]) \
                    and query_entity.lower().strip() not in _ba_targets:
                return ParsedIntent(
                    intent=IntentType.SYSTEM_ACTION,
                    parameters={"action": "open_first_link", "target": query_entity},
                    confidence=0.99
                )

        # ── DIRECT DOMAIN (e.g. "abre claude.ai", "entra en github.com") ───────
        domain_m = re.search(r"\b([a-zA-Z0-9_-]+\.(?:com|ai|org|net|es|io|dev|app|co|me|tv|info|edu|gov))\b", text, re.I)
        if domain_m and any(w in text for w in ["abre", "abrir", "entra", "entrar", "visita", "visitar", "ir a", "ve a"]):
            dom = domain_m.group(1).strip()
            return ParsedIntent(
                intent=IntentType.SYSTEM_ACTION,
                parameters={"action": "open", "target": f"https://{dom}"},
                confidence=0.99
            )

        # ── DIRECT BROWSER GOOGLE SEARCH ──────────────────────────────────────
        # Matches both: "busca en google X", "abre en google X" AND "abre X en google", "busca X en google"
        browser_google_m = re.search(
            r"(?:busca|buscar|busques|buscame|búscame|abre|abrir|pon|poner)\s+(?:en\s+)?(?:google|chrome|el\s+navegador|el\s+browser)\s+(.+)",
            text,
            re.I
        )
        if not browser_google_m:
            browser_google_m = re.search(
                r"(?:abre|abrir|busca|buscar|busques|buscame|búscame|pon|poner)\s+(.+?)\s+(?:en\s+google|en\s+chrome|en\s+el\s+navegador|en\s+el\s+browser)$",
                text,
                re.I
            )
        if not browser_google_m:
            browser_google_m = re.search(r"googlea\s+(.+)", text, re.I)

        if browser_google_m:
            raw_query = browser_google_m.group(1).strip()
            clean_query = re.sub(r"\s+(?:sin\s+(?:serper|api)|en\s+el\s+navegador|en\s+chrome|en\s+google)$", "", raw_query, flags=re.I).strip()
            clean_query = re.sub(r'^(?:en\s+google|en\s+chrome)\s+', '', clean_query, flags=re.I).strip()
            if clean_query and clean_query not in ("google", "chrome"):
                import urllib.parse
                search_url = f"https://www.google.com/search?q={urllib.parse.quote(clean_query)}"
                return ParsedIntent(
                    intent=IntentType.SYSTEM_ACTION,
                    parameters={"action": "open", "target": search_url},
                    confidence=0.99
                )

        # ── BROWSER AUTOMATION (Claude, ChatGPT, Gemini, etc.) ───────────────
        # MUST come before open_exec_keywords to prevent "abre claude" being
        # captured as a generic system_action open.
        # e.g. "abre claude y pregunta X"  / "pregúntale a chatgpt X"
        #      "abre claude" (solo abrir, sin prompt) / "entra en chatgpt"
        _browser_targets_rx = r"(?:claude(?:\.ai)?|chatgpt|gpt-?\d*|gemini|perplexity|copilot)"
        ba_m = re.search(
            rf"(?:abre|abrir|entra\s+en|ir\s+a|ve\s+a)\s+{_browser_targets_rx}\s+(?:y\s+)?(?:pregunta|pregúntale|di(?:le)?|escribe|envía)\s*(?:que\s+|:)?\s*(.+)",
            text, re.I
        )
        if not ba_m:
            ba_m = re.search(
                rf"(?:pregunta(?:le)?|di(?:le)?|pregúnta(?:le)?)\s+(?:a\s+)?{_browser_targets_rx}\s+(?:que\s+|:)?\s*(.+)",
                text, re.I
            )
        if not ba_m:
            ba_m = re.search(
                rf"{_browser_targets_rx}\s+(?:y\s+)?(?:pregunta|di(?:le)?|escribe)\s*(?:que\s+|:)?\s*(.+)",
                text, re.I
            )

        # Resolve target from any match so far
        ba_target = "claude"
        ba_prompt = ""
        if ba_m:
            full_match_text = ba_m.group(0).lower()
            for t in ["chatgpt", "gpt", "gemini", "perplexity", "copilot"]:
                if t in full_match_text:
                    ba_target = t
                    break
            ba_prompt = ba_m.group(ba_m.lastindex or 1).strip().strip("\"'")

        # Pattern 4: "abre claude" / "entra en chatgpt" — open only, no prompt
        ba_open_m = None
        if not ba_m:
            ba_open_m = re.search(
                rf"(?:abre|abrir|entra\s+en|ir\s+a|ve\s+a|abre\s+la\s+web\s+de)\s+({_browser_targets_rx})\s*$",
                text, re.I
            )
            if ba_open_m:
                raw_target = ba_open_m.group(1).lower()
                for t in ["claude", "chatgpt", "gpt", "gemini", "perplexity", "copilot"]:
                    if t in raw_target:
                        ba_target = t
                        break

        if ba_m or ba_open_m:
            return ParsedIntent(
                intent=IntentType.BROWSER_AUTOMATION,
                parameters={"target": ba_target, "prompt": ba_prompt},
                confidence=0.97
            )

        # ── WHATSAPP ──────────────────────────────────────────────────────────
        # e.g. "envía un whatsapp a Juan diciendo: hola"
        #      "manda un wp a mamá que diga llegué tarde"
        #      "mándalo por whatsapp a Carlos diciendo su contenido"
        #      "mándale un WhatsApp a Carlos diciendo: ya está listo el repo"
        #      "dile a Juan por whatsapp que no puedo"
        wa_m = re.search(
            r"(?:env[ií]a(?:lo|le|me|selo)?|m[aá]nda(?:lo|le|me|selo)?|escribe|dile)\s+(?:por\s+)?(?:whatsapp|mensaje\s+de\s+whatsapp|wp|wapp)\s+a\s+([a-záéíóúüñA-ZÁÉÍÓÚÜÑ\s]+?)\s+(?:diciendo|que\s+diga|que\s+le\s+digas?|con\s+el\s+mensaje|que|:)\s*(.+)",
            text, re.I
        )
        if not wa_m:
            wa_m = re.search(
                r"(?:env[ií]a(?:lo|le|me|selo)?|m[aá]nda(?:lo|le|me|selo)?|escribe|dile)\s+(?:un\s+)?(?:whatsapp|mensaje\s+de\s+whatsapp|wp|wapp)\s+a\s+([a-záéíóúüñA-ZÁÉÍÓÚÜÑ\s]+?)\s+(?:diciendo|que\s+diga|que\s+le\s+digas?|con\s+el\s+mensaje|que|:)\s*(.+)",
                text, re.I
            )
        if not wa_m:
            wa_m = re.search(
                r"(?:env[ií]a(?:lo|le|me|selo)?|m[aá]nda(?:lo|le|me|selo)?|escribe|dile)\s+a\s+([a-záéíóúüñA-ZÁÉÍÓÚÜÑ\s]+?)\s+por\s+(?:whatsapp|wp|wapp)\s+(?:diciendo|que\s+diga|que\s+le\s+digas?|con\s+el\s+mensaje|que|:)\s*(.+)",
                text, re.I
            )
        if not wa_m:
            wa_m = re.search(
                r"(?:env[ií]a(?:lo|le|me|selo)?|m[aá]nda(?:lo|le|me|selo)?)\s+(?:un\s+)?(?:mensaje|wpp?)\s+a\s+([a-záéíóúüñA-ZÁÉÍÓÚÜÑ\s]+?)\s+(?:diciendo|que\s+diga|:)\s*(.+)",
                text, re.I
            )

        if wa_m:
            wa_contact = wa_m.group(1).strip().title()
            wa_message = wa_m.group(2).strip().strip("\"'")
            if wa_contact and wa_message:
                return ParsedIntent(
                    intent=IntentType.WHATSAPP,
                    parameters={"contact": wa_contact, "message": wa_message},
                    confidence=0.97
                )

        # ── CAMERA / PHOTO ────────────────────────────────────────────────────
        camera_keywords = [
            "toma una foto", "saca una foto", "haz una foto", "tomar una foto", "sacar una foto",
            "hacer una foto", "toma foto", "saca foto", "haz foto", "captura foto", "foto con la camara",
            "foto con la cámara", "take a photo", "take a picture", "take photo", "snap photo"
        ]
        if any(kw in text for kw in camera_keywords):
            return ParsedIntent(intent=IntentType.CAMERA, parameters={"action": "photo"}, confidence=0.98)

        # ── EMAIL (SEND / CHECK / CLASSIFY / SUMMARIZE) ───────────────────────
        email_send_m = re.search(
            r"(?:env[ií]a(?:lo|le|me|selo|sela)?|m[aá]nda(?:lo|le|me|selo|sela)?|redacta|escribe)\s+"
            r"(?:un\s+)?(?:email|correo|mail|mensaje\s+de\s+correo)?\s*"
            r"(?:por\s+correo\s+)?(?:a\s+)?([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+|[a-zA-ZáéíóúüñÁÉÍÓÚÜÑ\s]+?)\s*"
            r"(?:con\s+el\s+asunto\s+([^,:\n]+?))?\s*"
            r"(?:(?:diciendo|explicando(?:le)?|contando(?:le)?|informando(?:le)?|resumiendo|con\s+el\s+mensaje|que\s+diga|con\s+el\s+texto|con\s+un\s+resumen\s+de|con\s+informaci[oó]n\s+de|sobre|acerca\s+de|adjuntando|con|:)\s*(.+))?$",
            text,
            re.I
        )
        if not email_send_m:
            email_send_m = re.search(
                r"(?:env[ií]a(?:lo|le|me|selo|sela)?|m[aá]nda(?:lo|le|me|selo|sela)?)\s+(?:un\s+)?(?:email|correo|mail|mensaje)?\s*(?:por\s+correo\s+)?a\s+([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)\s*(.*)",
                text,
                re.I
            )

        if email_send_m and ("@" in text or any(w in text.lower() for w in ("correo", "email", "mail"))):
            to_contact = email_send_m.group(1).strip()
            subject_val = email_send_m.group(2).strip() if (len(email_send_m.groups()) >= 2 and email_send_m.group(2)) else "Mensaje desde Koko Assistant"
            body_val = email_send_m.group(3).strip() if len(email_send_m.groups()) >= 3 and email_send_m.group(3) else "$output"
            if not body_val:
                body_val = "$output"
            return ParsedIntent(
                intent=IntentType.EMAIL,
                parameters={"action": "send", "to": to_contact, "subject": subject_val, "body": body_val},
                confidence=0.97
            )

        # Direct email with summary/content (e.g. "herrak.business@gmail.com, con el resumen que hiciste antes", "el correo que tienes que enviar a herrak.business@gmail.com...")
        direct_email_m = re.search(r'(?:(?:el\s+)?correo\s+(?:que\s+tienes\s+que\s+enviar\s+)?a\s+)?([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)[,\s:]+(?:con\s+)?(?:el\s+)?(.+)', text, re.I)
        if direct_email_m:
            to_contact = direct_email_m.group(1).strip()
            body_val = direct_email_m.group(2).strip()
            is_conv_sum = any(w in body_val.lower() for w in ("resumen que hiciste antes", "resumen de esta conversación", "resumen de nuestra conversación", "esta conversación", "nuestra conversación", "lo que hablamos", "resumen anterior", "resumen"))
            return ParsedIntent(
                intent=IntentType.EMAIL,
                parameters={
                    "action": "send",
                    "to": to_contact,
                    "subject": "Resumen de conversación",
                    "body": "$conversation_summary" if is_conv_sum else (body_val or "$output"),
                    "draft_smart": True
                },
                confidence=0.98
            )

        email_check_keywords = [
            "revisa mis correos", "tengo correos nuevos", "leer emails", "lee mis correos", "mis correos",
            "clasifica mis correos", "resumen de mis correos", "correos importantes", "correos urgentes",
            "hazme un resumen de mis correos", "qué correos tengo", "emails importantes", "correos de hoy",
            "correos nuevos hoy", "correos de las ultimas 24 horas", "correos de las últimas 24 horas",
            "check my emails", "read my emails", "unread emails"
        ]
        if any(kw in text for kw in email_check_keywords) or re.search(r'\b(?:tengo\s+)?(?:correos|emails|mensajes)(?:\s+nuevos)?(?:\s+(?:hoy|de\s+hoy|ayer|de\s+ayer|esta\s+semana|de\s+las\s+[uú]ltimas\s+24\s+horas|recientes))?\b', text, re.I):
            is_class = any(w in text for w in ("clasifica", "clasificar", "etiqueta", "etiquetar", "mueve", "mover", "sección", "seccion", "organiza", "organizar", "importante", "urgente", "resumen", "prioridad"))
            time_filter = None
            if any(w in text for w in ("hoy", "de hoy", "today")):
                time_filter = "today"
            elif any(w in text for w in ("últimas 24 horas", "ultimas 24 horas", "24 horas", "24h", "24 h", "último día", "ultimo dia", "last 24 hours")):
                time_filter = "last_24h"
            elif any(w in text for w in ("ayer", "yesterday")):
                time_filter = "yesterday"
            elif any(w in text for w in ("esta semana", "this week")):
                time_filter = "this_week"

            organize_action = None
            if any(w in text for w in ("mueve", "mover", "traslada", "carpeta", "sección", "seccion", "move")):
                organize_action = "move"
            elif any(w in text for w in ("etiqueta", "etiquetar", "etiquetando", "marca", "marcar", "label", "tag")):
                organize_action = "label"

            params: dict[str, Any] = {"action": "classify" if is_class else "check"}
            if time_filter:
                params["time_filter"] = time_filter
            if organize_action:
                params["organize_action"] = organize_action

            return ParsedIntent(
                intent=IntentType.EMAIL,
                parameters=params,
                confidence=0.96
            )

        # ── CLOSE / TERMINATE RUNNING APP OR PROCESS / CLOSE ASSISTANT ──────
        if re.search(r"^(?:(?:por\s+favor\s+)?(?:ci[eé]rrate|ci[eé]rrate\s+ya|ci[eé]rrate\s+por\s+favor|salir\s+de\s+koko|sal\s+de\s+koko|cierra\s+(?:el\s+)?asistente|cierra\s+koko|apaga\s+(?:el\s+)?asistente|apaga\s+koko|ap[aá]gate))[\.!\?]?$", text, re.I):
            return ParsedIntent(
                intent=IntentType.SYSTEM_ACTION,
                parameters={"action": "close", "target": "koko"},
                confidence=0.99
            )

        close_m = re.search(
            r"^(?:(?:por\s+favor\s+)?(?:cierra|cerrar|cierres|termina|terminar|finaliza|finalizar|mata|matar|kill|close|quit)\s+)"
            r"(?:el\s+programa|la\s+app|la\s+aplicaci[oó]n|el\s+proceso|el\s+juego|la\s+ventana|el|la|los|las|un|una)?\s*"
            r"(?:de\s+)?([a-zA-Z0-9À-ú\s_\-\.]+?)(?:\s+(?:por\s+favor|ya|ahora))?[\.!\?]?$",
            text,
            re.I
        )
        if close_m:
            raw_app = close_m.group(1).strip()
            clean_app = re.sub(
                r'^(?:el\s+programa|la\s+app|la\s+aplicaci[oó]n|el\s+proceso|el\s+juego|la\s+ventana|el|la|los|las|un|una|de)\s+',
                '',
                raw_app,
                flags=re.I
            ).strip().rstrip(" .!?,;:") or raw_app
            if clean_app and not any(w in clean_app.lower() for w in ("sesión", "sesion", "chat", "conversación", "conversacion", "correo", "email")):
                target_final = "koko" if clean_app.lower() in ("asistente", "el asistente", "koko", "koko assistant", "koko asistente") else clean_app
                return ParsedIntent(
                    intent=IntentType.SYSTEM_ACTION,
                    parameters={"action": "close", "target": target_final},
                    confidence=0.99
                )

        # ── EXECUTE SELECTED TEXT / CLIPBOARD COMMAND IN CMD/TERMINAL ─────────
        exec_selection_m = re.search(
            r"(?:puedes\s+)?(?:elegir|copiar|tomar|usar|coger)?\s*(?:el\s+)?(?:texto|comando)?\s*(?:que\s+tengo\s+)?(?:seleccionado|en\s+el\s+portapapeles|copiado)\s*(?:y\s+)?(?:ejec[uú]talo|ejecutarlo|correrlo|lanzarlo|ejecuta|corre|lanza)?\s*(?:directamente\s+)?(?:en\s+(?:el\s+)?(?:cmd|consola|terminal|powershell|s[ií]mbolo\s+del\s+sistema)(?:\s+de\s+comandos)?)?(?:\s+(?:en|dentro\s+de)\s+(?:la\s+carpeta\s+|el\s+directorio\s+|el\s+repo\s+|el\s+repositorio\s+|el\s+proyecto\s+)?([a-zA-Z0-9À-ú_-]+))?",
            text,
            re.I
        )
        if any(w in text for w in ("seleccionado", "portapapeles", "copiado")) and any(w in text for w in ("cmd", "consola", "terminal", "powershell", "ejecuta", "ejecutar", "ejecútalo", "ejecutarlo", "corre", "correr")):
            folder_hint = exec_selection_m.group(1).strip() if (exec_selection_m and exec_selection_m.group(1)) else None
            terminal_type = "powershell" if "powershell" in text.lower() else "cmd"
            return ParsedIntent(
                intent=IntentType.SYSTEM_ACTION,
                parameters={
                    "action": "execute_command",
                    "command": "$clipboard_or_last_command",
                    "folder_hint": folder_hint,
                    "terminal": terminal_type
                },
                confidence=0.98
            )

        # ── FOLLOW-UP EXECUTION / DELEGATION ("¿Puedes hacerlo tú?", "hazlo tú en KokoAssistant") ──
        followup_exec_m = re.search(
            r"^(?:(?:¿|)?(?:puedes|podr[ií]as)\s+hacerlo\s+t[uú]\??|hazlo\s+t[uú]|ejec[uú]talo\s+t[uú]|ejec[uú]talo|adelante\s+hazlo|adelante\s+ejec[uú]talo|corre\s+el\s+comando|ejecuta\s+el\s+comando)(?:\s+(?:en|dentro\s+de)\s+(?:la\s+carpeta\s+|el\s+directorio\s+|el\s+repo\s+|el\s+repositorio\s+|el\s+proyecto\s+)?([a-zA-Z0-9À-ú_-]+))?\??$",
            text.strip(),
            re.I
        )
        if followup_exec_m:
            folder_hint = followup_exec_m.group(1).strip() if followup_exec_m.group(1) else None
            terminal_type = "powershell" if "powershell" in text.lower() else "cmd"
            return ParsedIntent(
                intent=IntentType.SYSTEM_ACTION,
                parameters={
                    "action": "execute_command",
                    "command": "$last_command",
                    "folder_hint": folder_hint,
                    "terminal": terminal_type
                },
                confidence=0.98
            )

        # ── EXPLICIT CLI COMMAND EXECUTION IN TERMINAL/CMD ─────────────────────
        cli_exec_m = re.search(
            r"(?:(?:abre|inicia)\s+(?:la\s+consola|el\s+terminal|cmd|powershell)(?:\s+y\s+ejecuta)?\s*|(?:ejecuta|ejecutar|ejec[uú]talo|corre|correr|lanza|lanzar)\s+(?:en\s+(?:cmd|consola|terminal|powershell|el\s+s[ií]mbolo\s+del\s+sistema)(?:\s+de\s+comandos)?[:\s]*)?)\s*"
            r"(?:el\s+comando\s+)?([`'\"]?(?:npm|npx|cargo|git|python|node|pip|pytest|docker|tauri|yarn|pnpm|dotnet|make|gcc|go|rustc)\b.+)",
            text,
            re.I
        )
        if cli_exec_m:
            full_tail = cli_exec_m.group(1).strip().strip("\"'`")
            folder_hint = None
            raw_cmd = full_tail
            folder_tail_m = re.search(
                r"\s+(?:en|dentro\s+de)\s+(?:(?:la\s+)?carpeta|(?:el\s+)?directorio|(?:el\s+)?repo|(?:el\s+)?repositorio|(?:el\s+)?proyecto)?\s*([a-zA-Z0-9À-ú_-]+)$",
                full_tail,
                re.I
            )
            if folder_tail_m:
                folder_hint = folder_tail_m.group(1).strip()
                raw_cmd = full_tail[:folder_tail_m.start()].strip().strip("\"'`")

            terminal_type = "powershell" if "powershell" in text.lower() else "cmd"
            return ParsedIntent(
                intent=IntentType.SYSTEM_ACTION,
                parameters={
                    "action": "execute_command",
                    "command": raw_cmd,
                    "folder_hint": folder_hint,
                    "terminal": terminal_type
                },
                confidence=0.98
            )

        # ── EXECUTE / OPEN BINARY OR FILE ──────────────────────────────────────
        open_exec_keywords = [
            "ejecuta", "ejecutar", "ejecutes", "lanza", "lanzar", "run", "launch", "execute",
            "abre", "abrir", "abras", "ábrelo", "ábrela", "abrelo", "abrela", "abrirlo", "abrirla",
            "ábreme", "ábrete", "inicia", "iniciar", "open", "muestra", "muéstrame", "muéstralo", "muéstrala"
        ]

        if any(kw in text for kw in open_exec_keywords):
            # Standalone enclitic action (e.g. "ábrelo", "ábrela", "abrelo", "abrirlo", "muéstralo")
            if text.strip().lower() in ("ábrelo", "ábrela", "abrelo", "abrela", "abrirlo", "abrirla", "ábrete", "ábreme", "muéstralo", "muéstrala"):
                return ParsedIntent(intent=IntentType.SYSTEM_ACTION, parameters={"action": "open", "target": "$output"}, confidence=0.98)

            # Target folder inside specific parent repo or directory (e.g. "abre la carpeta KokoMusic en KokoWorks", "carpeta KokoMusic en el repositorio de KokoWorks")
            folder_in_repo_m = re.search(
                r"(?:(?:la\s+)?(?:carpeta|folder|directorio)\s+)?([a-zA-Z0-9À-ú_-]+)\s+(?:que\s+est[aá]\s+(?:ubicad[oa]\s+)?en\s+(?:el\s+repositorio\s+(?:de\s+)?|el\s+repo\s+(?:de\s+)?|la\s+carpeta\s+(?:de\s+)?|el\s+directorio\s+(?:de\s+)?|el\s+proyecto\s+(?:de\s+)?)|en\s+(?:el\s+repositorio\s+(?:de\s+)?|el\s+repo\s+(?:de\s+)?|la\s+carpeta\s+(?:de\s+)?|el\s+directorio\s+(?:de\s+)?|el\s+proyecto\s+(?:de\s+)?|))([a-zA-Z0-9À-ú_-]+)$",
                text,
                re.I
            )
            if folder_in_repo_m:
                clean_target = folder_in_repo_m.group(1).strip()
                folder_hint = folder_in_repo_m.group(2).strip()
                return ParsedIntent(intent=IntentType.SYSTEM_ACTION, parameters={"action": "open", "target": clean_target, "folder_hint": folder_hint}, confidence=0.98)

            folder_m = re.search(r"(?:carpeta|folder|directorio|repositorio|repo|proyecto)(?:\s+que\s+se\s+llama|\s+llamada|\s+de)?\s*(?:algo\s+así\s+como\s*)?([a-zA-Z0-9À-ú\s_-]+?)(?:,|$|\.|\bquizá|\bse\s+escribe)", text, re.I)
            folder_hint = folder_m.group(1).strip() if folder_m else None

            # File matching with common extension list (.html, .txt, .pdf, .exe, .py, etc.)
            file_m = re.search(r"([a-zA-Z0-9_\.-]+\.(?:html?|exe|bat|sh|cmd|ps1|py|txt|pdf|docx?|xlsx?|png|jpg|jpeg|json|csv|md))\b", text, re.I)
            if file_m:
                target_file = file_m.group(1).strip()
                ext = os.path.splitext(target_file)[1].lower()
                is_exec = ext in {".exe", ".bat", ".sh", ".cmd", ".ps1", ".py"}
                params = {"action": "execute" if is_exec else "open", "target": target_file}
                if folder_hint:
                    params["folder_hint"] = folder_hint
                return ParsedIntent(intent=IntentType.SYSTEM_ACTION, parameters=params, confidence=0.98)

            # Informational / mechanism questions about opening (e.g. '¿Por qué abre Chrome?', '¿Cómo se abre esto?')
            is_info_question = bool(re.search(r"\b(?:por\s+qu[eé]|c[oó]mo\s+se|cu[aá]ndo|qui[eé]n|d[oó]nde\s+se)\b", text, re.I))

            if not is_info_question:
                open_match = re.search(
                    r"^(?:(?:por\s+favor\s+)?(?:abre|abrir|open|muestra|muéstrame|abras|ejecuta|ejecutar|ejecutes|lanza|lanzar|inicia|iniciar|run|launch|execute|arranca|arrancar)\s+)"
                    r"(?:el\s+juego|el\s+programa|la\s+app|la\s+aplicaci[oó]n|el\s+archivo|la\s+carpeta|el\s+directorio|el\s+repositorio|el\s+repo|el\s+proyecto|la\s+imagen|el\s+documento|la\s+ruta|el|la|los|las|un|una)?\s*(.+)",
                    text,
                    re.I
                )
                if open_match:
                    raw_target = open_match.group(1).strip()
                    clean_target = re.sub(
                        r'^(?:(?:el\s+juego|el\s+programa|la\s+app|la\s+aplicaci[oó]n|el\s+archivo|la\s+carpeta|el\s+directorio|el\s+repositorio|el\s+repo|el\s+proyecto|la\s+imagen|el\s+documento|carpeta|folder|directorio|repositorio|repo|proyecto|archivo|file)\s+)*(?:(?:de\s+la|de\s+el|del|de|a\s+la|al|a)\s+)*',
                        '',
                        raw_target,
                        flags=re.I
                    ).strip()
                    # Check that target does not contain subordinate/relative connectors or excessive word length
                    has_subordinate_target = bool(re.search(r"\b(?:que\s+(?:me|te|le|nos|se|est[aá]|descargu[eé]|mand[oó]|ped[ií]|tengo)|si\s+|cuando\s+|mientras\s+|donde\s+|porque\s+|para\s+que)\b", clean_target, re.I))
                    word_len = len(clean_target.split())
                    
                    if not has_subordinate_target and (word_len <= 5 or "." in clean_target or "/" in clean_target or "\\" in clean_target):
                        if not any(w in raw_target.lower() for w in ["en la web", "en internet", "en google", "música", "musica", "volumen", "youtube", "yt"]):
                            params = {"action": "open", "target": clean_target or raw_target}
                            if folder_hint:
                                params["folder_hint"] = folder_hint
                            return ParsedIntent(intent=IntentType.SYSTEM_ACTION, parameters=params, confidence=0.98)


        # ── EXPLICIT WEB RESEARCH (AI / SERPER API) ─────────────────────────────
        search_match = re.search(
            r"(?:investiga|investigar|novedades?\s+sobre|noticias?\s+de|qu[eé]\s+pas[oó]\s+con)\s+(.+)",
            text,
            re.I
        )
        if search_match:
            query = search_match.group(1).strip()
            return ParsedIntent(intent=IntentType.WEB_RESEARCH, parameters={"query": query}, confidence=0.95)

        if any(w in text for w in ["en internet", "en la web", "en google", "últimas noticias"]):
            clean_q = re.sub(r"^(?:que\s+|y\s+)?(?:me\s+)?(?:busques?|busca|encuentres?|dime)\s+(?:en\s+(?:internet|la\s+web|google)\s+)?", "", text).strip()
            return ParsedIntent(intent=IntentType.WEB_RESEARCH, parameters={"query": clean_q or text}, confidence=0.95)

        # ── REAL-TIME NEWS / DOMAIN-AGNOSTIC CURRENT EVENTS ──────────────────
        _realtime_news_signals = [
            r"\b(notici[ao]s?|actualidad|[úu]ltima\s+hora|trending|viral|breaking|novedades?)\b",
            r"\b(lanzamiento|versi[oó]n|release|update|actualizaci[oó]n|beta|patch|keynote|especificaciones|benchmark)\b",
            r"\b(precio|cotizaci[oó]n|bolsa|cripto|bitcoin|ethereum|stock|mercado|acciones)\b",
            r"\b(estreno|premiere|tr[aá]iler|temporada|cap[ií]tulo|episodio|premios?|oscar|grammy)\b",
            r"\b(elecciones|candidato|presidente|gobierno|ley|votaci[oó]n|cumbre|conflicto|guerra)\b",
            r"\b(partido\s+(?:de|del|entre|jugado)|match|fixture|liga|champions|laliga|premier|serie\s*a|bundesliga|gran\s+premio)\b",
            r"\b(resultado|marcador|goles?|score|clasificaci[oó]n|standings|tabla)\b",
            r"\b(fichaje|traspaso|transfer|debut|lesi[oó]n|sanci[oó]n|convocatoria)\b",
            r"\b(tiempo|temperatura|lluvia|clima|forecast)\b",
        ]
        if any(re.search(p, text, re.I) for p in _realtime_news_signals):
            return ParsedIntent(intent=IntentType.WEB_RESEARCH, parameters={"query": text}, confidence=0.93)

        # ── SPOTIFY ───────────────────────────────────────────────────────────
        _spotify_pause = ["pausa spotify", "pausa la música", "pausa la musica",
                          "pausa la canción", "pausa la cancion", "pausa el audio",
                          "ponlo en pausa", "pon en pausa", "ponla en pausa", "paúsalo", "pausalo",
                          "pause music", "pause spotify", "parar la música", "parar musica", "pausa"]
        if any(w in text for w in _spotify_pause):
            return ParsedIntent(intent=IntentType.SPOTIFY_CONTROL, parameters={"action": "pause"}, confidence=0.98)

        _spotify_play = ["reproduce spotify", "pon música", "pon musica", "play music",
                         "reanuda la música", "reanuda musica", "reanuda spotify", "resume music"]
        if any(w in text for w in _spotify_play):
            return ParsedIntent(intent=IntentType.SPOTIFY_CONTROL, parameters={"action": "play"}, confidence=0.98)
        if any(w in text for w in ["siguiente canción", "siguiente cancion", "pasa canción",
                                    "pasa cancion", "next song", "skip", "siguiente tema"]):
            return ParsedIntent(intent=IntentType.SPOTIFY_CONTROL, parameters={"action": "next"}, confidence=0.98)
        if any(w in text for w in ["canción anterior", "cancion anterior", "anterior canción",
                                    "vuelve la canción", "previous song", "prev song"]):
            return ParsedIntent(intent=IntentType.SPOTIFY_CONTROL, parameters={"action": "prev"}, confidence=0.98)

        # ── KOKO ACCOUNT SERVICES ─────────────────────────────────────────────
        # NOTE: Use word-boundary regex to avoid false positives like "partido" matching "ido".
        koko_service_patterns: dict[str, list[str]] = {
            "kokomusic":      [r"\bkokomusic\b", r"\bkoko\s+music\b"],
            "airme":          [r"\bairme\b", r"\bsube\s+a\s+la\s+nube\b", r"\bdescarga\s+de\s+la\s+nube\b", r"\bcloud\s+upload\b", r"\bcloud\s+download\b"],
            "ido":            [r"\bido\b", r"\bmeta\s+nueva\b", r"\bnuevo\s+goal\b", r"\bobjetivo\s+nuevo\b", r"\bidO\b"],
            "kokoai":         [r"\bkokoai\b", r"\bkoko\s+ai\b", r"\bhistorial\s+de\s+ia\b", r"\bchat\s+guardado\b"],
            "koko_stackflow": [r"\bkokostackflow\b", r"\bstackflow\b"],
        }
        for service, patterns in koko_service_patterns.items():
            if any(re.search(p, text, re.I) for p in patterns):
                return ParsedIntent(intent=IntentType.KOKO_ACCOUNT,
                                    parameters={"service": service, "raw": text}, confidence=0.88)

        # ── GENERAL CHAT / SUMMARY / TRANSLATE / EXPLAIN ──────────────────────
        summary_m = re.search(r"^(?:resume|resumir|res[uú]mel[oa]s?|sintetiza|sintetizar|explica|explicar|analiza|analizar|traduce|traducir)\s*(?:esto|eso|el\s+siguiente\s+texto|el\s+texto)?[:\s]*(.+)?", text, re.I)
        if summary_m:
            q_text = summary_m.group(1).strip() if summary_m.group(1) else text
            return ParsedIntent(
                intent=IntentType.GENERAL_CHAT,
                parameters={"query": q_text or text},
                confidence=0.95
            )

        return None

