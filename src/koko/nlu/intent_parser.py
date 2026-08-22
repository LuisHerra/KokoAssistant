import json
import logging
import os
import re
from typing import Optional

from koko.nlu.schemas import IntentType, ParsedIntent

logger = logging.getLogger(__name__)

COMPLEX_RESEARCH_KEYWORDS = [
    "repositorio", "repository", "git", "carpeta", "folder", "código", "code", "sistema", "system",
    "archivo", "file", "escritorio", "desktop", "txt", "habilidades", "contenido", "leer", "lee",
    "analiza", "analizar", "revisa", "revisar", "check", "inspect", "investiga", "research",
    "comparativa", "arquitectura", "últimas noticias", "actualidad", "diferencia entre", "explica cómo funciona",
    "diseña", "desarrollo", "optimizar", "rendimiento", "mejores prácticas", "benchmark"
]

class IntentParser:
    """
    NLU Intent Processor with fast pattern matching and LLM (Groq/Gemini/Claude BYOK) fallback.
    Automatically escalates complex queries & research to Anthropic Claude 3.5 Agent.
    """

    def __init__(self, groq_api_key: Optional[str] = None, gemini_api_key: Optional[str] = None, anthropic_api_key: Optional[str] = None):
        self.groq_api_key = groq_api_key or os.getenv("GROQ_API_KEY")
        self.gemini_api_key = gemini_api_key or os.getenv("GEMINI_API_KEY")
        self.anthropic_api_key = anthropic_api_key or os.getenv("ANTHROPIC_API_KEY")

    def parse_intent_list(self, text: str) -> list[ParsedIntent]:
        """
        Parses a single or compound request into one or more structured ParsedIntent objects.
        Supports multitasking sentences like:
          "hay alguna novedad del fichaje de rodri por algun club? sube el volumen al 100%"
          "quiero que subas el volumen al 100% y que me busques en internet el caso de Rodri"
        """
        text_clean = text.strip()
        if not text_clean:
            return [ParsedIntent(intent=IntentType.UNKNOWN, confidence=0.0)]

        # Check if full text is an atomic single command (e.g. "busca claude y abre el primer enlace")
        full_fast = self._fast_pattern_match(text_clean.lower())
        if full_fast and full_fast.parameters.get("action") in ("open_first_link", "open") and full_fast.confidence >= 0.98:
            if "primer enlace" in text_clean.lower() or "primera acepcion" in text_clean.lower() or "primera opción" in text_clean.lower() or "primer resultado" in text_clean.lower() or "en google" in text_clean.lower():
                return [full_fast]

        # Split compound conjunctions & sentence boundaries:
        # Punctuation (?!;\n, . followed by space) and connecting phrases (y, y que, y también, y además, luego, por otro lado, etc.)
        split_pattern = r"(?:[?!;\n]+|\.\s+|\s*,\s*(?:y\s+además|y\s+ademas|y\s+también|y\s+tambien|y\s+luego|luego|por\s+otro\s+lado|y\s+por\s+último|y\s+por\s+ultimo|y)?\s+|\s+y\s+(?:que|también|tambien|además|ademas|luego|por\s+último|por\s+ultimo)\s+|\s+y\s+)"
        raw_clauses = re.split(split_pattern, text_clean, flags=re.IGNORECASE)
        clauses = [c.strip("?!.,; ") for c in raw_clauses if len(c.strip("?!.,; ")) > 3]

        if len(clauses) <= 1:
            return [self.parse(text)]

        results: list[ParsedIntent] = []

        for clause in clauses:
            parsed = self.parse(clause)
            results.append(parsed)

        # ── Cross-Clause Context Propagation ──────────────────────────────────
        # If a clause has a generic media/youtube query (e.g. "trailers", "el video", "su ultimo video")
        # without the explicit entity/subject, inherit the subject from previous or sibling clauses.
        GENERIC_MEDIA_TERMS = {
            "trailers", "trailer", "algunos trailers", "un trailer", "el trailer", "los trailers",
            "videos", "video", "algunos videos", "un video", "el video", "sus videos", "los videos",
            "su ultimo video", "su nuevo video", "canciones", "cancion", "musica", "música",
            "gameplay", "directos", "directo", "clips", "clip", "teaser", "teasers"
        }

        for idx, p in enumerate(results):
            if p.intent == IntentType.YOUTUBE_CONTROL:
                q = p.parameters.get("query", "").strip().lower()
                ch = p.parameters.get("channel", "").strip().lower()
                target_str = q or ch
                clean_target_str = re.sub(r'^(?:algunos|algunas|un|una|el|la|los|las|su|sus)\s+', '', target_str).strip()
                if not target_str or target_str in GENERIC_MEDIA_TERMS or clean_target_str in GENERIC_MEDIA_TERMS:
                    # Extract entity from other clauses
                    other_clauses = [clauses[i] for i in range(len(clauses)) if i != idx]
                    context_text = " ".join(other_clauses)
                    cleaned_subject = re.sub(
                        r'^(?:puedes|podrías|podrias|quiero que|me gustaría|me gustaria)?\s*(?:contarme|decirme|explicarme|buscar|investigar|hablarme)?\s*(?:un poco\s+)?(?:sobre|de)?\s*(?:que va|de que trata|acerca de)?\s*(?:la\s+película\s+de|la\s+pelicula\s+de|el\s+juego\s+de|el\s+canal\s+de|la\s+serie\s+de|el\s+libro\s+de|el\s+tema\s+de|la\s+canción\s+de)?\s*',
                        '',
                        context_text,
                        flags=re.IGNORECASE
                    ).strip()
                    cleaned_subject = re.sub(r'[\?¿!¡\.]+', '', cleaned_subject).strip()

                    if cleaned_subject and len(cleaned_subject) > 2:
                        media_keyword = q or ch or "trailer"
                        enriched_media_query = f"{cleaned_subject} {media_keyword}".strip()
                        p.parameters["query"] = enriched_media_query
                        p.parameters["action"] = "play_video"
                        logger.info(f"[NLU Context] Enriched generic YouTube query with entity '{cleaned_subject}' -> '{enriched_media_query}'")

        # If splitting into clauses yielded nothing useful, fall back to parsing full text
        if not results:
            return [self.parse(text)]

        return results

    def parse(self, text: str) -> ParsedIntent:
        """
        Parses a transcription string into a structured ParsedIntent object.
        """
        text_clean = text.strip().lower()
        if not text_clean:
            return ParsedIntent(intent=IntentType.UNKNOWN, confidence=0.0)

        # 1. Fast Pattern Matching for high speed (<5ms)
        fast_result = self._fast_pattern_match(text_clean)
        if fast_result is not None:
            return fast_result

        # 2. Structured JSON LLM Intent Classifier (Groq / Gemini / Claude)
        llm_intent = self._llm_classify_intent(text)
        if llm_intent is not None:
            return llm_intent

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

    def _llm_classify_intent(self, text: str) -> Optional[ParsedIntent]:
        """
        Structured JSON LLM intent classifier.
        Converts ambiguous or complex natural language user requests into a structured ParsedIntent.
        """
        system_prompt = (
            "Eres el clasificador NLU del asistente Koko. Tu tarea es analizar la petición del usuario "
            "y clasificarla en uno de los siguientes intents con su correspondiente JSON estructurado:\n"
            "1. 'system_action': Abrir archivos (.html, .txt, .pdf, .png, etc.), carpetas del sistema o de proyectos (ej: Descargas, Downloads, Documentos, Escritorio, GitHub, KokoAssistant, etc.), programas o realizar una BÚSQUEDA DIRECTA NAVEGADOR en Google/Chrome "
            "(ej: 'abre la carpeta de descargas', 'abre descargas', 'abre documentos', 'busca en google X', 'abre en chrome X', 'googlea X', 'busca en google X sin serper').\n"
            "   - Parámetros para archivos/carpetas/programas: {\"action\": \"open\", \"target\": \"<nombre_archivo_carpeta_o_programa>\", \"folder_hint\": \"<pista_carpeta_si_existe>\"}\n"
            "   - Parámetros para búsqueda directa en navegador: {\"action\": \"open\", \"target\": \"https://www.google.com/search?q=<query>\"}\n"
            "2. 'execute': Ejecutar un script o binario (.exe, .bat, .ps1, .py). "
            "Parámetros: {\"action\": \"execute\", \"target\": \"<nombre_binario>\", \"folder_hint\": \"<pista_carpeta>\"}\n"
            "3. 'file_ops': Listar, eliminar, mover, copiar o renombrar archivos. "
            "Parámetros: {\"action\": \"list|delete|move|copy|rename\", \"source\": \"...\", \"destination\": \"...\"}.\n"
            "IMPORTANTE para copy/move: en español 'copia X a Y' → source=X, destination=Y. "
            "'copia a Y X' también significa source=X, destination=Y (X es SIEMPRE el origen). "
            "Ejemplo: 'copia MiArchivo.png a KokoAssistant' → source='MiArchivo.png', destination='KokoAssistant'.\n"
            "4. 'git_control': Comandos de Git (status, push, pull, commit, branch, diff, log). Parámetros: {\"command\": \"...\"}\n"
            "5. 'volume_control': Cambiar volumen, mutear. Parámetros: {\"action\": \"set|increase|decrease|mute\", \"level\": 50}\n"
            "6. 'get_weather': Hora o clima. Parámetros: {\"type\": \"time|weather\", \"location\": \"...\"}\n"
            "7. 'timer_alarm': Temporizadores y alarmas. Parámetros: {\"action\": \"create|list|cancel\"}\n"
            "8. 'spotify_control': Reproducir/pausar Spotify. Parámetros: {\"action\": \"play|pause|next\"}\n"
            "9. 'web_research': Investigación o búsqueda de noticias en tiempo real para que KOKO responda dentro del chat (ej: 'investiga sobre X', '¿cuáles son las noticias de Y?'). Parámetros: {\"query\": \"...\"}\n"
            "10. 'youtube_control': Buscar videos, abrir canales de creadores o reproducir videos en YouTube (ej: 'abre el canal de youtube de Folagor', 'reproduce el ultimo video de Folagor', 'busca en youtube trailers de GTA', 'pon en youtube X'). "
            "Parámetros: {\"action\": \"open_channel|play_video|search\", \"channel\": \"...\", \"query\": \"...\", \"latest\": true|false}\n"
            "11. 'screen_vision': Analizar lo que hay en la pantalla del usuario (ej: 'mira mi pantalla', 'qué ves en mi pantalla', 'explica este error en pantalla', 'analiza mi pantalla', 'lee lo que hay en pantalla'). Parámetros: {\"query\": \"...\"}\n"
            "12. 'general_chat': Conversación general, saludos, preguntas hipotéticas sin acción del sistema. Parámetros: {}\n\n"
            "REGLA CRÍTICA DE DIFERENCIACIÓN BÚSQUEDA NAVEGADOR vs RESEARCH IA:\n"
            "- Si el usuario pide explícitamente BUSCAR/ABRIR EN GOOGLE O CHROME ('busca en google X', 'abre en chrome X', 'googlea X', 'sin serper'), clasifica SIEMPRE como 'system_action' con target 'https://www.google.com/search?q=X'. NUNCA usar 'web_research'.\n"
            "- Si el usuario pide YouTube, canal de YouTube o reproducir video en YouTube, clasifica como 'youtube_control'.\n"
            "- Si el usuario pide que KOKO investigue o busque información para responder en el chat ('investiga X', 'dime noticias de X'), clasifica como 'web_research'.\n\n"
            "Responde ÚNICAMENTE en formato JSON plano sin bloques de código ni texto adicional:\n"
            '{"intent": "<INTENT_TYPE>", "parameters": { ... }, "confidence": 0.95}'
        )

        # 1. Try Groq Llama 3.3 70B (ultra fast ~150ms)
        if self.groq_api_key and self.groq_api_key.startswith("gsk_"):
            try:
                from openai import OpenAI
                client = OpenAI(base_url="https://api.groq.com/openai/v1", api_key=self.groq_api_key)
                res = client.chat.completions.create(
                    model="llama-3.3-70b-versatile",
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": text}
                    ],
                    response_format={"type": "json_object"},
                    max_tokens=150,
                    timeout=2.5
                )
                content = res.choices[0].message.content
                if content:
                    data = json.loads(content)
                    intent_str = data.get("intent", "").lower()
                    params = data.get("parameters", {})
                    conf = float(data.get("confidence", 0.9))
                    if intent_str in IntentType.__members__.values():
                        logger.info(f"[NLU-LLM] Classified via Groq Llama 3.3: intent='{intent_str}', params={params}")
                        return ParsedIntent(intent=IntentType(intent_str), parameters=params, confidence=conf)
            except Exception as e:
                logger.warning(f"Groq LLM intent classification failed: {e}")

        # 2. Try Gemini 2.0 / 1.5 Flash fallback
        if self.gemini_api_key:
            from openai import OpenAI
            client = OpenAI(
                base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
                api_key=self.gemini_api_key
            )
            for g_model in ("gemini-2.0-flash", "gemini-1.5-flash", "gemini-flash-latest"):
                try:
                    res = client.chat.completions.create(
                        model=g_model,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": text}
                        ],
                        max_tokens=150,
                        timeout=2.5
                    )
                    content = res.choices[0].message.content
                    if content:
                        clean = re.sub(r"^```json\s*|\s*```$", "", content.strip(), flags=re.MULTILINE)
                        data = json.loads(clean)
                        intent_str = data.get("intent", "").lower()
                        params = data.get("parameters", {})
                        conf = float(data.get("confidence", 0.9))
                        if intent_str in IntentType.__members__.values():
                            logger.info(f"[NLU-LLM] Classified via Gemini ({g_model}): intent='{intent_str}', params={params}")
                            return ParsedIntent(intent=IntentType(intent_str), parameters=params, confidence=conf)
                except Exception as e:
                    logger.warning(f"Gemini ({g_model}) LLM intent classification failed: {e}")

        return None

    def _llm_conversational_response(self, text: str) -> str:
        """
        Generates intelligent multilingual chat responses strictly matching the input language (ES, EN, FR).
        Uses Groq (fastest) / Anthropic Claude / Gemini.
        """
        from koko.utils.lang_detect import detect_language
        lang = detect_language(text)

        if lang == "en":
            system_prompt = (
                "You are Jarvis, a brilliant, elegant conversational AI assistant. "
                "The user is speaking ENGLISH. Reply in ENGLISH in 1-2 concise sentences. "
                "Do NOT use emojis or emoticons under any circumstances."
            )
        else:
            system_prompt = (
                "Eres Jarvis, un asistente conversacional de IA altamente elegante y eficiente. "
                "El usuario habla ESPAÑOL. Debes responder SIEMPRE en ESPAÑOL en 1-2 frases concisas y elegantes. "
                "No uses emoticonos ni emojis bajo ninguna circunstancia."
            )

        # 1. Try Groq API Key (Fastest ~250ms LPU)
        if self.groq_api_key and self.groq_api_key.startswith("gsk_"):
            try:
                from openai import OpenAI
                client = OpenAI(
                    base_url="https://api.groq.com/openai/v1",
                    api_key=self.groq_api_key
                )
                res = client.chat.completions.create(
                    model="llama-3.3-70b-versatile",
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": text}
                    ],
                    max_tokens=800,
                    timeout=8
                )
                if res.choices and res.choices[0].message.content:
                    return res.choices[0].message.content.strip()
            except Exception as e:
                logger.warning(f"Groq conversational LLM failed: {e}")

        # 2. Try Gemini 2.0 / 1.5 Flash
        if self.gemini_api_key:
            for gemini_model in ("gemini-2.0-flash", "gemini-1.5-flash", "gemini-flash-latest"):
                try:
                    from openai import OpenAI
                    client = OpenAI(
                        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
                        api_key=self.gemini_api_key
                    )
                    res = client.chat.completions.create(
                        model=gemini_model,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": text}
                        ],
                        max_tokens=800,
                        timeout=10
                    )
                    content = res.choices[0].message.content
                    if content:
                        return content.strip()
                except Exception as e:
                    logger.warning(f"Gemini conversational LLM failed ({gemini_model}): {e}")

        # 3. Try Claude Anthropic API (claude-haiku-4-5)
        if self.anthropic_api_key and self.anthropic_api_key.startswith("sk-ant-"):
            try:
                import anthropic
                client = anthropic.Anthropic(api_key=self.anthropic_api_key)
                res = client.messages.create(
                    model="claude-haiku-4-5-20251001",
                    max_tokens=800,
                    system=system_prompt,
                    messages=[{"role": "user", "content": text}]
                )
                if res.content and res.content[0].text:
                    return res.content[0].text.strip()
            except Exception as e:
                logger.warning(f"Claude Anthropic conversational LLM failed: {e}")

        return f"Entendido. Procesando tu consulta: '{text}'"

    def _fast_pattern_match(self, text: str) -> Optional[ParsedIntent]:
        """
        Quick heuristic pattern parser for all supported intents.
        New in v2: git, shutdown, timer/alarm, file ops, execute, web research, koko account.
        """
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

        # ── SHUTDOWN / REBOOT / SLEEP ─────────────────────────────────────────
        if any(w in text for w in ["cancela el apagado", "cancel shutdown", "abort shutdown", "cancela el reinicio"]):
            return ParsedIntent(intent=IntentType.SHUTDOWN, parameters={"action": "cancel"}, confidence=0.99)
        shutdown_m = re.search(
            r"\b(apaga|apagar|reinicia|reiniciar|restart|shutdown|reboot|suspende|suspend|sleep|hiberna)\b", text
        )
        if shutdown_m and any(w in text for w in ["ordenador", "pc", "equipo", "computadora", "sistema", "windows", "el pc", shutdown_m.group(1)]):
            raw = shutdown_m.group(1)
            action = "reboot" if raw in ("reinicia", "reiniciar", "restart", "reboot") else \
                     "sleep" if raw in ("suspende", "suspend", "sleep", "hiberna") else "shutdown"
            params: dict = {"action": action}
            min_m = re.search(r"en\s+(\d+)\s*min", text)
            if min_m:
                params["delay_minutes"] = int(min_m.group(1))
            return ParsedIntent(intent=IntentType.SHUTDOWN, parameters=params, confidence=0.98)

        # ── TIMER / ALARM ─────────────────────────────────────────────────────
        timer_m = re.search(
            r"(?:pon|crea|set|start|nuevo|create)\s+(?:un\s+)?(?:temporizador|timer|alarma|alarm)\s+(?:de|para|a las?)?\s*(.+)", text
        )
        if timer_m:
            raw_time = timer_m.group(1).strip()
            params = {"action": "create", "raw_time": raw_time}
            # Detect alarm vs timer: check raw_time, the original text, and the keyword used
            _is_alarm = (
                re.search(r"\d{1,2}[:h]\d{2}", raw_time)          # HH:MM format
                or "a las" in text                                  # "a las X" consumed by regex
                or re.search(r"\b(alarma|alarm)\b", text)          # user said "alarma"
                or any(w in raw_time for w in ["tarde", "noche", "mañana", "madrugada", "pm", "am"])
            )
            if _is_alarm:
                params["type"] = "alarm"
            else:
                params["type"] = "timer"
                mins_m = re.search(r"(\d+)\s*min", raw_time)
                secs_m = re.search(r"(\d+)\s*seg", raw_time)
                total = (int(mins_m.group(1)) * 60 if mins_m else 0) + (int(secs_m.group(1)) if secs_m else 0)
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
            "analyze my screen", "check my screen", "mira la imagen", "qué tengo en pantalla", "captura la pantalla"
        ]
        if any(vt in text for vt in vision_triggers) or re.search(r'\b(?:mira|analiza|explica|lee|error|tengo|hay|ves|dime|qu[eé]|look|see|check|read)\b.*\b(?:pantalla|screen)\b', text, re.I):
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
        file_copy_m = re.search(r"(?:copia|copiar|copy|duplica|duplicar|clona|clonar)\s+(?:el\s+)?(?:archivo|carpeta|file)?\s*(.+?)\s+(?:a|to|en)\s+(.+)", text, re.I)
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

        # 3. Play video on YouTube (e.g. "reproduce el trailer de GTA en youtube", "ponerme algunos trailers en yt", "pon en youtube musica lofi", "busca en youtube X")
        yt_play_m = re.search(
            r"(?:reproduce|reproducir|pon|poner|ponme|ponerme|play|busca|buscar|buscame|búscame|encuentra|muestra|muéstrame|mostrar)\s+(?:en\s+(?:youtube|yt)\s+)?(.+?)\s+(?:en\s+(?:youtube|yt)|de\s+(?:youtube|yt))",
            text,
            re.I
        )
        if not yt_play_m:
            yt_play_m = re.search(r"(?:busca|buscar|buscame|búscame|pon|poner|ponme|ponerme|reproduce|reproducir|play|muestra|muéstrame)\s+(?:en|de)\s+(?:youtube|yt)\s+(.+)", text, re.I)

        if yt_play_m:
            yt_query = yt_play_m.group(1).strip()
            if yt_query and not any(yt_query.startswith(w) for w in ["canal de", "el canal"]):
                return ParsedIntent(
                    intent=IntentType.YOUTUBE_CONTROL,
                    parameters={"action": "play_video", "query": yt_query},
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
            if query_entity and len(query_entity) >= 2 and not any(w in query_entity for w in ["carpeta", "archivo", "folder", "directorio"]):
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

        # ── EXECUTE / OPEN BINARY OR FILE ──────────────────────────────────────
        open_exec_keywords = ["ejecuta", "ejecutar", "ejecutes", "lanza", "lanzar", "run", "launch", "execute", "abre", "abrir", "abras", "inicia", "iniciar", "open"]
        if any(kw in text for kw in open_exec_keywords):
            folder_m = re.search(r"(?:carpeta|folder|directorio)(?:\s+que\s+se\s+llama|\s+llamada|\s+de)?\s*(?:algo\s+así\s+como\s*)?([a-zA-Z0-9À-ú\s_-]+?)(?:,|$|\.|\bquizá|\bse\s+escribe)", text, re.I)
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

            open_match = re.search(r"(?:abre|abrir|open|muestra|muéstrame|abras)\s*(?:el\s+archivo|la\s+carpeta|el\s+directorio|la\s+imagen|el\s+documento|la\s+ruta|el|la|los|las|un|una)?\s*(.+)", text, re.I)
            if open_match:
                raw_target = open_match.group(1).strip()
                clean_target = re.sub(r'^(?:(?:el\s+archivo|la\s+carpeta|el\s+directorio|la\s+imagen|el\s+documento|carpeta|folder|directorio|archivo|file)\s+)*(?:(?:de\s+la|de\s+el|del|de|a\s+la|al|a)\s+)*', '', raw_target, flags=re.I).strip()
                if not any(w in raw_target for w in ["en la web", "en internet", "en google", "spotify", "música", "musica", "volumen", "youtube", "yt"]):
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
                          "pause music", "pause spotify", "parar la música", "parar musica"]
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

        return None
