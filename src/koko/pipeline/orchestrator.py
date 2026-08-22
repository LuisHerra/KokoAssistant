"""
koko.pipeline.orchestrator
==========================
Main orchestrator for KokoAssistant v2 — revised edition.

What's new vs original
-----------------------
- Language detection per turn, propagated to all downstream components
- AIRouter integration: web search enrichment + layered AI (Gemini→Groq→Claude)
- PermissionBroker with 3-tier filesystem scope + per-action elevation
- ToolRegistry receives speak_fn + serper_api_key
- Destructive actions (delete, git push, shutdown, execute) automatically
  request elevation from PermissionBroker before dispatch
- TimerTool gets a speak_fn so it can fire TTS notifications
- session_lang preserved across turns for short-text continuity
"""

import logging
import time
from typing import Callable, Optional

from koko.acp.client import ACPClient
from koko.config import AppConfig, FilesystemConfig, load_config
from koko.core.game_detector import AssistantMode, GameDetector
from koko.core.persona import JARVIS_PROFILE, PersonaProfile
from koko.core.telemetry import TelemetryTracker, TurnMetrics
from koko.core.wakeword import WakeWordListener
from koko.nlu.schemas import IntentType
from koko.providers.ai_router import AIRouter, call_base_layer, call_complex_layer
from koko.providers.factory import ProviderFactory
from koko.providers.tts_provider import EdgeTTSProvider

from koko.security.permissions import FilesystemScope, PermissionBroker
from koko.security.voice_auth import request_voice_confirmation
from koko.tools.acp_tool import ACPDevTaskTool
from koko.tools.base import ToolResult
from koko.tools.registry import ToolRegistry
from koko.tools.system_tool import SystemActionTool
from koko.utils.audio import AudioPlayer
from koko.utils.lang_detect import detect_language
from koko.utils.voice_input import VoiceRecorder

import re

logger = logging.getLogger(__name__)

CONFIDENCE_THRESHOLD = 0.75

_EMOJI_REGEX = re.compile(
    r'[\U0001F600-\U0001F64F'
    r'\U0001F300-\U0001F5FF'
    r'\U0001F680-\U0001F6FF'
    r'\U0001F1E0-\U0001F1FF'
    r'\U0001F900-\U0001F9FF'
    r'\U0001FA70-\U0001FAFF'
    r'\u2600-\u26FF'
    r'\u2700-\u27BF]'
)

def strip_emojis(text: str) -> str:
    if not text:
        return ""
    clean = _EMOJI_REGEX.sub('', text)
    return re.sub(r'\s+', ' ', clean).strip()

# Actions that require elevation before dispatch
_ELEVATED_TOOLS = {
    IntentType.SHUTDOWN,
    IntentType.EXECUTE,
}
_ELEVATED_GIT_CMDS = {"push", "force_push", "checkout"}


class KokoOrchestrator:
    """
    Main Orchestrator for KokoAssistant v2 (revised).

    Flow per turn
    -------------
    1. Detect language (propagated to all downstream)
    2. AIRouter decides: needs_search? complexity?
    3. Enrich prompt with web search if needed
    4. Parse intent (fast patterns → LLM fallback)
    5. Check permission broker (elevation for destructive actions)
    6. Dispatch to tool
    7. Speak response in detected language
    """

    def __init__(
        self,
        config: Optional[AppConfig] = None,
        persona: Optional[PersonaProfile] = None,
        on_response_speak: Optional[Callable[[str], None]] = None,
        on_permission_prompt: Optional[Callable] = None,
        play_audio: bool = True,
    ):
        self.config = config or load_config()
        self.persona = persona or JARVIS_PROFILE
        self.on_response_speak = on_response_speak
        self.play_audio = play_audio

        # ── Language state ────────────────────────────────────────────────────
        self.session_lang: str = self.config.assistant.language  # "es" default

        # ── Permission broker ─────────────────────────────────────────────────
        fs_cfg: FilesystemConfig = self.config.filesystem
        fs_scope = FilesystemScope(fs_cfg.scope)
        self.permission_broker = PermissionBroker(
            on_confirm_prompt=on_permission_prompt,
            filesystem_scope=fs_scope,
            allowed_paths=fs_cfg.allowed_paths,
            denied_paths=fs_cfg.denied_paths,
            voice_auth_enabled=self.config.voice_auth_enabled,
        )

        # ── ACP client (background agent tasks) ──────────────────────────────
        self.acp_client = ACPClient(
            gemini_api_key=self.config.gemini_api_key,
            groq_api_key=self.config.groq_api_key,
            anthropic_api_key=self.config.anthropic_api_key,
            on_task_completed=self._handle_acp_task_completed,
        )

        # ── Providers ─────────────────────────────────────────────────────────
        self.provider_factory = ProviderFactory(self.config)
        self.tts_provider = EdgeTTSProvider(voice="es-ES-AlvaroNeural")
        self.ai_router = AIRouter()



        # ── Tool registry (speak_fn injected for TimerTool) ───────────────────
        self.telemetry = TelemetryTracker()
        self.tool_registry = ToolRegistry(
            speak_fn=self.speak,
            serper_api_key=self.config.serper_api_key,
        )

        # Register ACP dev task tool + system action tool
        self.tool_registry.register(ACPDevTaskTool(acp_client=self.acp_client))
        self.tool_registry.register(SystemActionTool())

        # ── Game detector ─────────────────────────────────────────────────────
        self.game_detector = GameDetector(
            game_executables=set(self.config.gaming_mode.game_executables),
            on_mode_change=self._handle_mode_change,
        )

        # ── Wake word listener ────────────────────────────────────────────────
        self.wakeword_listener = WakeWordListener(
            model_name=self.config.wakeword.model_name,
            threshold=self.config.wakeword.threshold,
            on_wakeword=self._handle_wakeword_trigger,
        )

        self.current_mode = self.game_detector.check_mode()
        self.active_nlu_provider = self.provider_factory.get_nlu_provider(self.current_mode)
        self.active_stt_provider = self.provider_factory.get_stt_provider(self.current_mode)
        self.is_active = False

    # ── Internal callbacks ─────────────────────────────────────────────────────
    def _handle_mode_change(self, new_mode: AssistantMode):
        logger.info(f"Orchestrator mode updated to: {new_mode.value}")
        self.current_mode = new_mode
        self.active_nlu_provider = self.provider_factory.get_nlu_provider(new_mode)
        self.active_stt_provider = self.provider_factory.get_stt_provider(new_mode)

    def _handle_wakeword_trigger(self, model_name: str, score: float):
        logger.info(f"WakeWord triggered ({model_name}, score: {score:.2f})!")
        self.is_active = True

    def _handle_acp_task_completed(self, result):
        msg = f"[{self.persona.name}] {result.summary_response}"
        logger.info(f"ACP Task Completed ({result.task_id}): {result.summary_response}")
        self.speak(msg)

    # ── TTS ────────────────────────────────────────────────────────────────────
    def speak(self, text: str):
        """Emit text and play synthesized audio through Windows speakers — streamed sentence by sentence."""
        clean_text = strip_emojis(text)
        if not clean_text:
            return
        if self.on_response_speak:
            self.on_response_speak(clean_text)
        if self.play_audio:
            try:
                # Stream synthesis: start playing sentence 1 while sentence 2 synthesizes
                audio_gen = self.tts_provider.synthesize_stream(clean_text)
                AudioPlayer.play_audio_stream(audio_gen)
            except Exception as e:
                logger.error(f"Error speaking response: {e}")

    # ── Voice listen ───────────────────────────────────────────────────────────
    def listen_and_process(self, duration_seconds: float = 4.0) -> ToolResult:
        """Record voice, transcribe, and process."""
        logger.info(f"Listening for {duration_seconds}s...")
        wav_bytes = VoiceRecorder.record_audio(duration_seconds=duration_seconds)

        if not wav_bytes:
            res = "No se detectó audio del micrófono." if self.session_lang != "en" else "No microphone audio detected."
            self.speak(res)
            return ToolResult(success=False, result_text=res, error="No audio recorded")

        transcription = self.active_stt_provider.transcribe(wav_bytes)
        if not transcription:
            res = "No pude entender lo que dijiste." if self.session_lang != "en" else "I couldn't understand you."
            self.speak(res)
            return ToolResult(success=False, result_text=res, error="Empty transcription")

        logger.info(f"Transcription: '{transcription}'")
        return self.process_user_input(transcription)

    # ── Main entry point ───────────────────────────────────────────────────────
    def process_user_input(self, user_text: str) -> ToolResult:
        """
        Main processing pipeline for a transcribed or typed user request.
        """
        start_turn = time.perf_counter()
        debug_steps: list[dict] = []

        # ── 1. Language detection ─────────────────────────────────────────────
        detected_lang = detect_language(user_text, prev_lang=self.session_lang)
        self.session_lang = detected_lang
        logger.info(f"[AGENT] Language detected: '{detected_lang}'")
        debug_steps.append({"step": "language_detection", "language": detected_lang})

        # ── 2. Game / performance mode check ─────────────────────────────────
        current_mode = self.game_detector.check_mode()
        if current_mode != self.current_mode:
            self._handle_mode_change(current_mode)
        debug_steps.append({"step": "mode_check", "mode": current_mode.value})

        # ── 2.5 Local system & filesystem context inspection ─────────────────
        from koko.acp.client import inspect_local_system_context
        system_ctx = inspect_local_system_context(user_text)
        enriched_text = user_text
        if system_ctx:
            logger.info(f"[AGENT] Local system context enriched:\n{system_ctx[:200]}...")
            enriched_text = f"{user_text}\n\nContexto Real del Sistema:\n{system_ctx}"
            debug_steps.append({"step": "system_inspection", "details": system_ctx[:500]})

        # ── 3. Parse intent list via active NLU provider ──────────────────────
        start_nlu = time.perf_counter()
        parsed_intents = (
            self.active_nlu_provider.parse_intent_list(user_text)
            if hasattr(self.active_nlu_provider, "parse_intent_list")
            else [self.active_nlu_provider.parse_intent(user_text)]
        )
        nlu_ms = (time.perf_counter() - start_nlu) * 1000.0

        # ── 4. AI Router — web enrichment decision (for general chat / fallback) ──
        route = self.ai_router.route(user_text)
        has_web_research_tool = any(p.intent == IntentType.WEB_RESEARCH for p in parsed_intents)
        has_screen_vision_tool = any(p.intent == IntentType.SCREEN_VISION for p in parsed_intents)
        if route.use_search and not has_web_research_tool and not has_screen_vision_tool:
            from koko.tools.web_research import search, format_as_context
            logger.info(f"[AGENT] AIRouter: enriching with web search (type={route.search_type})")
            search_result = search(
                user_text,
                search_type=route.search_type,
                serper_api_key=self.config.serper_api_key,
            )
            if search_result.get("success"):
                context = format_as_context(search_result)
                enriched_text = f"{enriched_text}\n\n{context}"
                debug_steps.append({"step": "web_search", "type": route.search_type, "results_found": True})

        debug_steps.append({"step": "ai_routing", "target_layer": route.target_layer, "complexity": route.complexity})

        # ── 5. Execute Intents (Parallel execution for multi-intent queries) ──
        if len(parsed_intents) > 1:
            from concurrent.futures import ThreadPoolExecutor
            logger.info(f"[AGENT] Executing {len(parsed_intents)} intents concurrently in parallel...")
            with ThreadPoolExecutor(max_workers=min(4, len(parsed_intents))) as executor:
                futures = [
                    executor.submit(
                        self._execute_single_intent,
                        p_intent,
                        detected_lang,
                        current_mode,
                        nlu_ms,
                        enriched_text,
                        user_text,
                        route,
                    )
                    for p_intent in parsed_intents
                ]
                executed_results = []
                for fut in futures:
                    res, steps = fut.result()
                    executed_results.append(res)
                    debug_steps.extend(steps)
        else:
            executed_results = []
            for parsed_intent in parsed_intents:
                res, steps = self._execute_single_intent(
                    parsed_intent,
                    detected_lang,
                    current_mode,
                    nlu_ms,
                    enriched_text,
                    user_text,
                    route,
                )
                executed_results.append(res)
                debug_steps.extend(steps)


        # ── 10. Combine results & Speak once ─────────────────────────────────
        combined_texts = [strip_emojis(r.result_text) for r in executed_results if r.result_text]
        combined_str = strip_emojis(" ".join(combined_texts).strip())
        all_success = all(r.success for r in executed_results) if executed_results else False

        if combined_str:
            self.speak(combined_str)

        total_ms = (time.perf_counter() - start_turn) * 1000.0
        first_data = executed_results[0].data if (executed_results and executed_results[0].data) else {}
        intent_val = "multi" if len(executed_results) > 1 else first_data.get("intent", "none")

        self.telemetry.record_turn(TurnMetrics(
            mode=current_mode.value,
            nlu_latency_ms=nlu_ms,
            tool_latency_ms=0.0,
            total_latency_ms=total_ms,
            intent=intent_val,
        ))

        self.is_active = False
        transfer_info = next((r.data.get("transfer") for r in executed_results if r.data and "transfer" in r.data), None)
        res_data = {"debug_steps": debug_steps}
        if transfer_info:
            res_data["transfer"] = transfer_info
        return ToolResult(success=all_success, result_text=combined_str, data=res_data)

    def _execute_single_intent(
        self,
        parsed_intent,
        detected_lang: str,
        current_mode: AssistantMode,
        nlu_ms: float,
        enriched_text: str,
        user_text: str,
        route,
    ) -> tuple[ToolResult, list[dict]]:
        """
        Executes a single intent independently. Thread-safe for concurrent execution.
        """
        steps: list[dict] = []
        parsed_intent.parameters["lang"] = detected_lang
        steps.append({
            "step": "intent_parsed",
            "intent": parsed_intent.intent.value,
            "confidence": parsed_intent.confidence,
            "parameters": parsed_intent.parameters
        })

        # Low-confidence: route to AI layer
        if parsed_intent.confidence < CONFIDENCE_THRESHOLD and parsed_intent.intent.value == "unknown":
            if route.target_layer == "complex":
                logger.info(f"[AGENT] Routing to complex AI layer (complexity={route.complexity:.2f})")
                response_text = call_complex_layer(
                    enriched_text,
                    anthropic_key=self.config.anthropic_api_key,
                    gemini_key=self.config.gemini_api_key,
                    groq_key=self.config.groq_api_key,
                )
            else:
                logger.info("[AGENT] Routing to base AI layer.")
                response_text = call_base_layer(
                    enriched_text,
                    gemini_key=self.config.gemini_api_key,
                    groq_key=self.config.groq_api_key,
                    anthropic_key=self.config.anthropic_api_key,
                )
            return ToolResult(success=True, result_text=response_text), steps

        tool_name = parsed_intent.intent.value
        logger.info(
            f"[{current_mode.value.upper()} | {self.persona.name}] "
            f"Intent: {tool_name} (conf: {parsed_intent.confidence:.2f}, {nlu_ms:.0f}ms, lang: {detected_lang})"
        )

        # Elevation for destructive intents
        action = parsed_intent.parameters.get("action", "")
        git_cmd = parsed_intent.parameters.get("command", "")

        needs_elevation = (
            parsed_intent.intent in _ELEVATED_TOOLS
            or (parsed_intent.intent == IntentType.GIT_CONTROL and git_cmd in _ELEVATED_GIT_CMDS)
            or action in {"delete", "delete_file", "delete_dir", "move_out", "overwrite"}
        )

        if needs_elevation:
            action_id = f"{tool_name}_{action or git_cmd}"
            if not self.permission_broker.is_elevated_for(action_id):
                confirmed = request_voice_confirmation(
                    action_label=f"{tool_name} → {action or git_cmd}",
                    speak_fn=self.speak if self.config.voice_auth_enabled else None,
                    listen_fn=None,
                    auto_approve=not self.config.voice_auth_enabled,
                )
                if confirmed:
                    self.permission_broker.elevate_for_action(action_id, ttl=90.0)
                else:
                    msg = "Acción cancelada." if detected_lang != "en" else "Action cancelled."
                    return ToolResult(success=False, result_text=msg, error="Elevation denied"), steps

        # Check base permissions
        allowed = self.permission_broker.check_permission(
            tool_name, parsed_intent.parameters, action=action
        )
        if not allowed:
            res_text = (f"Permiso denegado para '{tool_name}'." if detected_lang != "en"
                        else f"Permission denied for '{tool_name}'.")
            return ToolResult(success=False, result_text=res_text, error="Permission denied"), steps

        # Dispatch tool
        start_tool = time.perf_counter()
        tool_result = self.tool_registry.dispatch(parsed_intent)
        tool_ms = (time.perf_counter() - start_tool) * 1000.0
        step_info = {
            "step": "tool_executed",
            "tool": tool_name,
            "success": tool_result.success,
            "latency_ms": round(tool_ms, 2)
        }
        if tool_result.data and "path" in tool_result.data:
            step_info["path"] = tool_result.data["path"]
        steps.append(step_info)

        # Escalation on tool failure / missing target
        if not tool_result.success and tool_name in ("file_ops", "system_action", "git_control"):
            logger.info(
                f"[AGENT] Tool '{tool_name}' reported failure ({tool_result.error or tool_result.result_text}). "
                f"Escalating to complex AI layer for optimal query resolution."
            )
            escalation_prompt = (
                f"Petición original del usuario: '{user_text}'\n\n"
                f"Resultado de la inspección local:\n"
                f"La herramienta local '{tool_name}' reportó: {tool_result.result_text}\n\n"
                f"Ofrece una respuesta útil, directa y profesional explicando la situación de forma concisa "
                f"sin asumir ni realizar modificaciones incorrectas."
            )
            complex_response = call_complex_layer(
                escalation_prompt,
                anthropic_key=self.config.anthropic_api_key,
                gemini_key=self.config.gemini_api_key,
                groq_key=self.config.groq_api_key,
            )
            if complex_response:
                tool_result.result_text = complex_response.strip()
                steps.append({
                    "step": "layer_escalation",
                    "reason": "tool_failure_missing_target",
                    "target_layer": "complex"
                })

        # If tool result is empty / general chat → route to AI per clause
        if (not tool_result.result_text or tool_result.result_text == "No se requiere ninguna acción de herramienta.") \
                and (parsed_intent.intent == IntentType.GENERAL_CHAT or parsed_intent.intent == IntentType.UNKNOWN):
            
            clause_text = parsed_intent.parameters.get("query") or user_text
            clause_enriched = enriched_text

            from koko.tools.web_research import needs_search, needs_search_llm, search, format_as_context
            if needs_search(clause_text) or needs_search_llm(clause_text, groq_api_key=self.config.groq_api_key, gemini_api_key=self.config.gemini_api_key, anthropic_api_key=self.config.anthropic_api_key):
                s_res = search(clause_text, serper_api_key=self.config.serper_api_key)
                if s_res.get("success"):
                    ctx = format_as_context(s_res)
                    clause_enriched = f"{clause_enriched}\n\n{ctx}"
                    steps.append({"step": "clause_web_search", "clause": clause_text[:40], "results_found": True})

            clause_route = self.ai_router.route(clause_text)
            if clause_route.target_layer == "complex":
                logger.info(f"[AGENT] Routing clause '{clause_text[:30]}...' to Claude Sonnet (complexity={clause_route.complexity:.2f})")
                response_text = call_complex_layer(
                    clause_enriched,
                    anthropic_key=self.config.anthropic_api_key,
                    gemini_key=self.config.gemini_api_key,
                    groq_key=self.config.groq_api_key,
                )
            else:
                logger.info(f"[AGENT] Routing clause '{clause_text[:30]}...' to base AI layer.")
                response_text = call_base_layer(
                    clause_enriched,
                    gemini_key=self.config.gemini_api_key,
                    groq_key=self.config.groq_api_key,
                    anthropic_key=self.config.anthropic_api_key,
                )
            tool_result.result_text = response_text

        return tool_result, steps
