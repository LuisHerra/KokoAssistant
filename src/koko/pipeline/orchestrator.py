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
from typing import Any, Callable, Dict, List, Optional

from koko.acp.client import ACPClient
from koko.config import AppConfig, FilesystemConfig, load_config
from koko.core.game_detector import AssistantMode, GameDetector
from koko.core.macro_manager import MacroManager
from koko.core.persona import JARVIS_PROFILE, PersonaProfile
from koko.core.session_manager import SessionManager
from koko.core.telemetry import TelemetryTracker, TurnMetrics
from koko.core.wakeword import WakeWordListener
from koko.nlu.schemas import IntentType
from koko.providers.ai_router import AIRouter, call_base_layer, call_complex_layer
from koko.providers.factory import ProviderFactory
from koko.providers.tts_provider import EdgeTTSProvider

from koko.security import confirmation
from koko.security.permissions import FilesystemScope, PermissionBroker
from koko.security.voice_auth import request_voice_confirmation
from koko.tools.acp_tool import ACPDevTaskTool
from koko.tools.base import ToolResult
from koko.tools.registry import ToolRegistry
from koko.tools.system_tool import SystemActionTool
from koko.utils.audio import AudioPlayer
from koko.utils.lang_detect import detect_language
from koko.utils.voice_input import VoiceRecorder
from koko.tools.clipboard_context import (
    ClipboardContextWatcher,
    contains_selection_trigger,
    capture_selection,
    get_clipboard_text,
)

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

def clean_text_for_tts(text: str) -> str:
    """
    Strips emojis, markdown syntax (*, **, _, #, `, ~, >, list bullets, XML tags, URLs)
    so TTS reads natural spoken prose without reciting formatting punctuation.
    """
    if not text:
        return ""
    # 1. Emojis
    t = _EMOJI_REGEX.sub('', text)
    # 2. HTML/XML tags (e.g. <email_1>, </email_1>, <b class="...">)
    t = re.sub(r'</?[a-zA-Z0-9_\-]+[^>]*>', ' ', t)
    # 3. Markdown links: [anchor text](url) -> keep anchor text
    t = re.sub(r'\[([^\]]+)\]\([^\)]+\)', r'\1', t)
    # 4. Bare URLs: https?://... or www....
    t = re.sub(r'https?://\S+', '', t)
    t = re.sub(r'\bwww\.\S+', '', t)
    # 5. Fenced code blocks ```...```
    t = re.sub(r'```[\s\S]*?```', '', t)
    # 6. Inline code `code` -> code
    t = re.sub(r'`([^`]+)`', r'\1', t)
    # 7. Bold / Italic / Strikethrough markers
    t = re.sub(r'\*\*(.+?)\*\*', r'\1', t)
    t = re.sub(r'__(.+?)__', r'\1', t)
    t = re.sub(r'\*(.+?)\*', r'\1', t)
    t = re.sub(r'_(.+?)_', r'\1', t)
    t = re.sub(r'~~(.+?)~~', r'\1', t)
    # 8. List bullets and headers
    t = re.sub(r'(?m)^[\s*\-•+]+', '', t)
    t = re.sub(r'(?m)^\s*\d+[\.\)]\s*', '', t)
    t = re.sub(r'(?m)^#+\s*', '', t)
    # 9. Stray markdown / punctuation symbols
    t = re.sub(r'[*_~`#>|\[\]]', ' ', t)
    # 10. Normalize multiple whitespaces
    return re.sub(r'\s+', ' ', t).strip()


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
        on_clarification_popup: Optional[Callable[[str], Optional[str]]] = None,
        play_audio: bool = True,
        on_confirm_action: Optional[Callable[[Dict[str, str]], bool]] = None,
        on_background_event: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self.config = config or load_config()
        # ── Confirmation of dangerous actions (see koko.security.confirmation) ──
        # on_confirm_action(info) -> bool: synchronous confirmation (e.g. CLI). If None,
        # the action is left pending and confirmed with confirm_pending() (UI/daemon).
        self.on_confirm_action = on_confirm_action
        # Notifications from background tasks (Claude Code): the daemon publishes them to the island
        self.on_background_event = on_background_event
        self.pending_confirmations = confirmation.PendingConfirmations()
        self._confirmed_intent_ids: set[int] = set()
        self.persona = persona.model_copy() if persona else JARVIS_PROFILE.model_copy()
        self.on_response_speak = on_response_speak
        self.play_audio = play_audio

        # ── Pseudo-agent: clarification popup callback + pending state ─────────
        # on_clarification_popup(question: str) -> Optional[str] (user's answer or None)
        # When set, CLARIFICATION_NEEDED intents show a popup instead of just speaking.
        self.on_clarification_popup: Optional[Callable[[str], Optional[str]]] = on_clarification_popup
        # Holds the pending question when Koko is waiting for clarification.
        # On next turn, this is prepended to the user's input as context.
        self._pending_clarification: Optional[str] = None

        # ── Auto screen context (Ultra + Auto-Ultra with anaphora) ─────────────
        # When True, automatically captures a screenshot as context if the query
        # contains unresolvable anaphora and no explicit screen_vision intent.
        self.auto_screen_context: bool = getattr(
            self.config.assistant, "auto_screen_context", True
        )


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

        # ── Macros & Ultra Mode state ─────────────────────────────────────────
        self.macro_manager = MacroManager()
        if hasattr(self.config, "macros") and self.config.macros:
            self.macro_manager.load_from_config(self.config.macros)
        self.ultra_mode: bool = getattr(self.config.assistant, "ultra_mode", False)
        self.auto_ultra: bool = getattr(self.config.assistant, "auto_ultra", True)

        # ── Modular Extensions Manager ────────────────────────────────────────
        from koko.extensions.manager import ExtensionManager
        self.extension_manager = ExtensionManager()

        # ── Profile Manager (Multi-instance: Koko, JARVIS, etc.) ──────────────
        from koko.core.profile_manager import get_profile_manager
        self.profile_manager = get_profile_manager()

        # ── Providers ─────────────────────────────────────────────────────────
        self.provider_factory = ProviderFactory(self.config)
        # TTS: ElevenLabs (plugin) → Edge TTS → pyttsx3, with automatic fallback
        from koko.providers.tts_router import TTSRouter
        self.tts_provider = TTSRouter(self.extension_manager, edge_voice="es-ES-AlvaroNeural")
        self.ai_router = AIRouter()

        # ── Session & Conversation Memory ─────────────────────────────────────
        self.session_manager = SessionManager()

        # ── Tool registry (speak_fn injected for TimerTool, MacroTool injected) ─
        self.telemetry = TelemetryTracker()
        self.tool_registry = ToolRegistry(
            speak_fn=self.speak,
            serper_api_key=self.config.serper_api_key,
            whatsapp_contacts=dict(self.config.automations.whatsapp_contacts),
            macro_manager=self.macro_manager,
            extension_manager=self.extension_manager,
        )


        # Register ACP dev task tool + system action tool
        self.tool_registry.register(ACPDevTaskTool(acp_client=self.acp_client))
        self.tool_registry.register(SystemActionTool())
        from koko.tools.claude_code_tool import ClaudeCodeTool
        self.tool_registry.register(ClaudeCodeTool(self.extension_manager, on_done=self._on_background_done))

        # ── Clipboard context watcher (hotkey daemon) ─────────────────────────
        self.clipboard_watcher: ClipboardContextWatcher | None = None
        if self.config.automations.clipboard_enabled:
            try:
                self.clipboard_watcher = ClipboardContextWatcher(
                    hotkey=self.config.automations.clipboard_hotkey
                )
                self.clipboard_watcher.start()
            except Exception as e:
                logger.warning(f"[Orchestrator] ClipboardContextWatcher failed to start: {e}")

        # ── Game detector ─────────────────────────────────────────────────────
        self.game_detector = GameDetector(
            game_executables=set(self.config.gaming_mode.game_executables),
            on_mode_change=self._handle_mode_change,
        )
        if self.config.gaming_mode.auto_detect:
            self.game_detector.start_auto_detect(
                interval=self.config.gaming_mode.check_interval_seconds
            )

        # ── Wake word listener ────────────────────────────────────────────────
        self.wakeword_listener = WakeWordListener(
            model_name=self.config.wakeword.model_name,
            threshold=self.config.wakeword.threshold,
            on_wakeword=self._handle_wakeword_trigger,
        )

        self.current_mode = self.game_detector.check_mode()
        self.active_nlu_provider = self.provider_factory.get_nlu_provider(
            self.current_mode,
            macro_manager=self.macro_manager,
            extension_manager=self.extension_manager,
        )
        if hasattr(self.active_nlu_provider, "set_ultra_mode"):
            self.active_nlu_provider.set_ultra_mode(self.ultra_mode)
        if hasattr(self.active_nlu_provider, "set_auto_ultra"):
            self.active_nlu_provider.set_auto_ultra(self.auto_ultra)
        if hasattr(self.active_nlu_provider, "set_session_manager"):
            self.active_nlu_provider.set_session_manager(self.session_manager)
        # Propagate model selection preferences
        _nlu_model = getattr(self.config.providers, "nlu_classifier_model", "auto")
        if hasattr(self.active_nlu_provider, "set_nlu_classifier_model"):
            self.active_nlu_provider.set_nlu_classifier_model(_nlu_model)
        # Store preferred response model for AI layer calls
        self.response_model: str = getattr(self.config.providers, "response_model", "auto")

        self.active_stt_provider = self.provider_factory.get_stt_provider(self.current_mode)
        self.is_active = False

        self.wakeword_mode: bool = False



    def toggle_ultra_mode(self, enabled: Optional[bool] = None) -> bool:
        """Toggles or sets Ultra Mode."""
        if enabled is None:
            self.ultra_mode = not self.ultra_mode
        else:
            self.ultra_mode = bool(enabled)
        if hasattr(self.active_nlu_provider, "set_ultra_mode"):
            self.active_nlu_provider.set_ultra_mode(self.ultra_mode)
        logger.info(f"[Orchestrator] Ultra Mode set to: {self.ultra_mode}")
        return self.ultra_mode

    def toggle_auto_ultra(self, enabled: Optional[bool] = None) -> bool:
        """Toggles or sets Auto-Ultra (automatic silent Ultra Mode on complex queries)."""
        if enabled is None:
            self.auto_ultra = not self.auto_ultra
        else:
            self.auto_ultra = bool(enabled)
        if hasattr(self.active_nlu_provider, "set_auto_ultra"):
            self.active_nlu_provider.set_auto_ultra(self.auto_ultra)
        logger.info(f"[Orchestrator] Auto-Ultra set to: {self.auto_ultra}")
        return self.auto_ultra

    def toggle_gaming_mode(self, enabled: Optional[bool] = None) -> bool:
        """Toggles or sets Gaming Mode manually."""
        if enabled is None:
            current_is_gaming = (self.game_detector.check_mode() == AssistantMode.GAMING)
            target = not current_is_gaming
        else:
            target = bool(enabled)
        self.game_detector.set_manual_mode(AssistantMode.GAMING if target else AssistantMode.QUALITY)
        logger.info(f"[Orchestrator] Gaming Mode set to: {target}")
        return target

    def toggle_wakeword_mode(self, enabled: Optional[bool] = None) -> bool:
        """Toggles or sets background continuous wakeword listening mode."""
        if enabled is None:
            self.wakeword_mode = not self.wakeword_mode
        else:
            self.wakeword_mode = bool(enabled)
        logger.info(f"[Orchestrator] Wakeword Mode set to: {self.wakeword_mode}")
        return self.wakeword_mode

    def set_nlu_model(self, model: str) -> str:
        """
        Sets the preferred NLU classifier model at runtime.
        Accepted values: 'auto', 'claude-haiku', 'groq', 'gemini'.
        """
        clean_model = (model or "auto").strip().lower()
        self.config.providers.nlu_classifier_model = clean_model
        if hasattr(self.active_nlu_provider, "set_nlu_classifier_model"):
            self.active_nlu_provider.set_nlu_classifier_model(clean_model)
        logger.info(f"[Orchestrator] NLU classifier model updated to: '{clean_model}'")
        return clean_model

    def set_response_model(self, model: str) -> str:
        """
        Sets the preferred AI response model at runtime.
        Accepted values: 'auto', 'claude-haiku', 'claude-sonnet', 'groq', 'gemini'.
        """
        clean_model = (model or "auto").strip().lower()
        self.response_model = clean_model
        self.config.providers.response_model = clean_model
        logger.info(f"[Orchestrator] Response model updated to: '{clean_model}'")
        return clean_model



    # ── Internal callbacks ─────────────────────────────────────────────────────
    def _handle_mode_change(self, new_mode: AssistantMode):
        logger.info(f"Orchestrator mode updated to: {new_mode.value}")
        self.current_mode = new_mode
        self.active_nlu_provider = self.provider_factory.get_nlu_provider(
            new_mode,
            macro_manager=self.macro_manager,
            extension_manager=self.extension_manager,
        )
        if hasattr(self.active_nlu_provider, "set_ultra_mode"):
            self.active_nlu_provider.set_ultra_mode(self.ultra_mode)
        if hasattr(self.active_nlu_provider, "set_auto_ultra"):
            self.active_nlu_provider.set_auto_ultra(self.auto_ultra)
        if hasattr(self.active_nlu_provider, "set_session_manager"):
            self.active_nlu_provider.set_session_manager(self.session_manager)
        _nlu_model = getattr(self.config.providers, "nlu_classifier_model", "auto")
        if hasattr(self.active_nlu_provider, "set_nlu_classifier_model"):
            self.active_nlu_provider.set_nlu_classifier_model(_nlu_model)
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
        clean_text = clean_text_for_tts(text)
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

    def set_language(self, language: str) -> str:
        """Sets the assistant and STT transcription language ('es', 'en', 'auto', etc.)."""
        clean_lang = (language or "es").strip().lower()
        self.config.assistant.language = clean_lang
        self.session_lang = clean_lang
        logger.info(f"[Orchestrator] Assistant language updated to: '{clean_lang}'")
        return clean_lang

    def set_stt_model(self, model_name: str) -> str:
        """Updates the active STT model ('tiny', 'base', 'small', 'medium', 'large-v3-turbo', 'large-v3')."""
        clean_model = (model_name or "medium").strip()
        self.config.providers.stt_model = clean_model
        if hasattr(self.active_stt_provider, "set_model"):
            self.active_stt_provider.set_model(clean_model)
        else:
            self.active_stt_provider = self.provider_factory.get_stt_provider(self.current_mode)
        logger.info(f"[Orchestrator] Active STT model updated to: '{clean_model}'")
        return clean_model

    # ── Voice listen ───────────────────────────────────────────────────────────
    def listen_and_process(self, duration_seconds: float = 4.0) -> ToolResult:
        """Record voice, transcribe, and process."""
        logger.info(f"Listening for {duration_seconds}s...")
        wav_bytes = VoiceRecorder.record_audio(duration_seconds=duration_seconds)

        if not wav_bytes:
            res = "No se detectó audio del micrófono." if self.session_lang != "en" else "No microphone audio detected."
            self.speak(res)
            return ToolResult(success=False, result_text=res, error="No audio recorded")

        transcription = self.active_stt_provider.transcribe(wav_bytes, language=self.config.assistant.language)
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

        # ── 0. Pending clarification context fusion ───────────────────────────
        # If Koko asked for clarification in the previous turn, fuse the pending
        # question with the new user response to give the LLM full context.
        if self._pending_clarification:
            logger.info(f"[Orchestrator] Fusing pending clarification: '{self._pending_clarification[:60]}'")
            user_text = (
                f"[Pregunta anterior de Koko: {self._pending_clarification}] "
                f"Respuesta del usuario: {user_text}"
            )
            self._pending_clarification = None  # reset after fusion

        # ── 1. Language detection ─────────────────────────────────────────────
        configured_lang = getattr(self.config.assistant, "language", "auto") if hasattr(self, "config") and hasattr(self.config, "assistant") else "auto"
        if configured_lang and configured_lang != "auto":
            detected_lang = configured_lang
        else:
            detected_lang = detect_language(user_text, prev_lang=self.session_lang)
        self.session_lang = detected_lang
        logger.info(f"[AGENT] Language active: '{detected_lang}' (configured={configured_lang})")
        debug_steps.append({"step": "language_detection", "language": detected_lang})

        # ── 1.2 Claude Code: "con Claude Code, en el repo X, haz Y" → straight to the tool
        from koko.integrations.claude_code import parse_request
        cc = parse_request(user_text)
        if cc:
            from koko.nlu.schemas import ParsedIntent
            intent = ParsedIntent(intent=IntentType.CLAUDE_CODE, parameters=cc, confidence=1.0)
            res, steps = self._execute_single_intent(intent, detected_lang, self.game_detector.check_mode(), 0.0, user_text, user_text, None)
            data = dict(res.data or {})
            data["debug_steps"] = debug_steps + steps
            if res.result_text:
                self.speak(res.result_text)
            return ToolResult(success=res.success, result_text=res.result_text, data=data, error=res.error)

        # ── 1.3 Maps in the island: "¿cómo llego a X?", "¿dónde hay una farmacia cerca?"
        maps_ext = self.extension_manager.get_extension("maps_island")
        if maps_ext and maps_ext.enabled:
            from koko.integrations.maps import build_map, parse_map_request
            mreq = parse_map_request(user_text)
            if mreq:
                try:
                    built = build_map(mreq, home=(maps_ext.config or {}).get("home", ""))
                    first_line = built["text"].split("\n")[0].replace("**", "")
                    self.speak(first_line)
                    self.session_manager.add_turn(user_text, first_line, intent="maps")
                    return ToolResult(success=True, result_text=built["text"],
                                      data={"map": built["map"], "intent": "maps", "debug_steps": debug_steps})
                except ValueError as e:
                    return ToolResult(success=False, result_text=str(e), data={"intent": "maps"})
                except Exception as e:
                    logger.warning(f"[Maps] failed: {e}")  # no network: carry on with the normal flow

        # ── 1.5 Clipboard / selection context injection ───────────────────────
        # Priority 1: Hotkey-triggered pending context (Ctrl+Alt+K)
        # Priority 2: Deictic / enclitic references ("esto", "el texto seleccionado", "resúmelo", ...)
        clipboard_context: str = ""
        if self.clipboard_watcher:
            pending = self.clipboard_watcher.consume_context()
            if pending:
                clipboard_context = pending
                logger.info(f"[AGENT] Clipboard context from hotkey: '{pending[:80]}'")

        if not clipboard_context and contains_selection_trigger(user_text):
            # User explicitly referenced selected/clipboard text in their query
            clipboard_context = capture_selection()
            if not clipboard_context:
                # Fallback: read current clipboard
                clipboard_context = get_clipboard_text()
            if clipboard_context:
                logger.info(f"[AGENT] Clipboard context captured: '{clipboard_context[:80]}'")

        command_text = user_text
        enriched_text = user_text
        if clipboard_context:
            enriched_text = f"{user_text}\n\n[Texto seleccionado / en el portapapeles]:\n{clipboard_context}"
            debug_steps.append({"step": "clipboard_context", "preview": clipboard_context[:120]})

        # ── 2. Game / performance mode check ─────────────────────────────────
        current_mode = self.game_detector.check_mode()
        if current_mode != self.current_mode:
            self._handle_mode_change(current_mode)
        debug_steps.append({"step": "mode_check", "mode": current_mode.value})

        # ── 2.2 Active Extension Trigger Check ──────────────────────────────
        matched_ext_info = self.extension_manager.find_extension_for_trigger(command_text)
        if matched_ext_info:
            ext, trigger = matched_ext_info
            logger.info(f"[Orchestrator] Match Extension '{ext.id}' via trigger '{trigger}'")
            res_ext = ext.execute_action(trigger, {"text": command_text, "query": enriched_text})
            msg = res_ext.get("message", "Acción de extensión ejecutada.")
            self.speak(msg)
            self.session_manager.add_turn(command_text, msg, intent=ext.id)
            ext_data = res_ext.get("data") if (isinstance(res_ext.get("data"), dict) and res_ext.get("data")) else res_ext
            return ToolResult(
                success=res_ext.get("success", True),
                result_text=msg,
                data=ext_data,
                debug_steps=[{"step": "extension_execution", "extension": ext.id, "trigger": trigger}],
            )

        # ── 2.3 Session Voice Switch ("cambia a la sesión más reciente", "cambia a la del día X")
        session_switch_result = self._handle_session_voice_switch(command_text)
        if session_switch_result:
            msg = session_switch_result.get("message", "")
            self.speak(msg)
            self.session_manager.add_turn(command_text, msg, intent="session_switch")
            return ToolResult(
                success=True,
                result_text=msg,
                data=session_switch_result,
                debug_steps=[{"step": "session_voice_switch", "data": session_switch_result}]
            )

        # ── 2.4 Profile Voice Connect & Hangup ("Ponme con X", "Colgar") ──────
        profile_action_result = self._handle_profile_voice_action(command_text)
        if profile_action_result:
            msg = profile_action_result.get("message", "")
            self.speak(msg)
            self.session_manager.add_turn(command_text, msg, intent="profile_switch")
            return ToolResult(
                success=True,
                result_text=msg,
                data=profile_action_result,
                debug_steps=[{"step": "profile_voice_switch", "data": profile_action_result}]
            )

        # ── 2.5 Local system & filesystem context inspection ─────────────────
        from koko.acp.client import inspect_local_system_context
        system_ctx = inspect_local_system_context(command_text)
        if system_ctx:
            logger.info(f"[AGENT] Local system context enriched:\n{system_ctx[:200]}...")
            enriched_text = f"{enriched_text}\n\nContexto Real del Sistema:\n{system_ctx}"
            debug_steps.append({"step": "system_inspection", "details": system_ctx[:500]})

        # ── 3. Parse intent list via active NLU provider ──────────────────────
        start_nlu = time.perf_counter()
        parsed_intents = (
            self.active_nlu_provider.parse_intent_list(command_text)
            if hasattr(self.active_nlu_provider, "parse_intent_list")
            else [self.active_nlu_provider.parse_intent(command_text)]
        )
        nlu_ms = (time.perf_counter() - start_nlu) * 1000.0

        # Sync ultra_mode if NLU permanently activated it (unresolvable anaphora detection)
        if getattr(self.active_nlu_provider, "ultra_mode_activated_by_nlu", False):
            self.ultra_mode = True
            self.active_nlu_provider.ultra_mode_activated_by_nlu = False  # reset flag
            logger.info("[Orchestrator] Ultra Mode permanently activated by NLU (unresolvable anaphora).")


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

        # ── Active Profile Persona & Core Memory ──────────────────────────────
        active_prof = self.profile_manager.get_active_profile()
        if active_prof:
            self.persona.name = active_prof.name
            profile_context_parts = []
            if active_prof.system_prompt:
                profile_context_parts.append(f"[PERFIL ACTIVO ({active_prof.name})]: {active_prof.system_prompt}")
            if active_prof.core_memory:
                profile_context_parts.append(f"[MEMORIA DEL PERFIL]:\n{active_prof.core_memory}")
            if profile_context_parts:
                enriched_text = f"{chr(10).join(profile_context_parts)}\n\n{enriched_text}"

        # Inject persistent global core memory if configured
        core_mem = self.session_manager.get_core_memory()
        if core_mem:
            enriched_text = f"[MEMORIA PERSISTENTE GENERAL]:\n{core_mem}\n\n{enriched_text}"

        debug_steps.append({"step": "ai_routing", "target_layer": route.target_layer, "complexity": route.complexity, "active_profile": active_prof.name if active_prof else "Koko"})

        # ── 4.5 Multi-Intent Pruning & Deduplication ──────────────────────────
        # Check if conversation summary is requested
        is_summary_request = any(w in user_text.lower() for w in (
            "resumen de esta conversación", "resumen de nuestra conversación", "resumen de la conversación",
            "resumen de las conversaciones", "resumen que hiciste antes", "el resumen anterior",
            "lo que hablamos antes", "lo que dijiste antes", "toda esta conversación", "nuestra conversacion",
            "esta conversacion", "conversación completa", "conversacion completa", "resumen de conversacion"
        ))
        conversation_summary_text = self.session_manager.get_conversation_summary(lang=detected_lang) if is_summary_request else ""

        # Prune redundant general_chat when perceptual or direct media tools are present
        has_perception_or_media = any(p.intent in (IntentType.SCREEN_VISION, IntentType.CAMERA, IntentType.YOUTUBE_CONTROL, IntentType.SPOTIFY_CONTROL) for p in parsed_intents)
        if has_perception_or_media and len(parsed_intents) > 1:
            filtered_intents = []
            for p in parsed_intents:
                if p.intent in (IntentType.GENERAL_CHAT, IntentType.UNKNOWN):
                    q_low = str(p.parameters.get("query", "")).lower()
                    if not q_low or any(w in q_low for w in ("dime qué ves", "dime que ves", "qué ves", "que ves", "qué hay", "que hay", "qué pone", "que pone", "explica qué ves", "estoy trist", "estoy cansado", "estoy contento", "hola koko", "por favor")):
                        logger.info(f"[Orchestrator] Pruning redundant conversational intent '{q_low}' overshadowed by perception/media tool.")
                        continue
                filtered_intents.append(p)
            if filtered_intents:
                parsed_intents = filtered_intents

        # Auto-extract email recipient from user_text if missing or placeholder in EMAIL intents
        for p in parsed_intents:
            if p.intent == IntentType.EMAIL:
                raw_to = p.parameters.get("to")
                if not raw_to or str(raw_to).startswith("$") or "@" not in str(raw_to):
                    em_match = re.search(r'([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)', user_text)
                    if em_match:
                        p.parameters["to"] = em_match.group(1).strip()
                if is_summary_request and conversation_summary_text:
                    p.parameters["conversation_summary"] = conversation_summary_text
                    if not p.parameters.get("body") or p.parameters.get("body") in ("$output", "$prev_result", "$conversation_summary"):
                        p.parameters["body"] = conversation_summary_text
                        p.parameters["draft_smart"] = True

            elif p.intent == IntentType.FILE_OPS:
                if is_summary_request and conversation_summary_text:
                    if not p.parameters.get("content") or p.parameters.get("content") in ("$output", "$prev_result", "$conversation_summary"):
                        p.parameters["content"] = conversation_summary_text

            elif p.intent == IntentType.SYSTEM_ACTION:
                action_name = p.parameters.get("action", "")
                if action_name in ("execute_command", "run_command", "cmd", "terminal", "powershell") or p.parameters.get("command"):
                    cmd_param = p.parameters.get("command") or p.parameters.get("target", "")
                    if not cmd_param or cmd_param in ("$last_command", "$clipboard_or_last_command", "$output", "$prev_result", ""):
                        resolved_cmd = ""
                        # 1. Try clipboard_context
                        if clipboard_context:
                            from koko.core.session_manager import _extract_command_from_text
                            clip_cmd = _extract_command_from_text(clipboard_context)
                            resolved_cmd = clip_cmd or clipboard_context.strip().split("\n")[0].strip()

                        # 2. Inspect session history for last discussed command
                        if not resolved_cmd:
                            last_cmd = self.session_manager.get_last_command()
                            if last_cmd:
                                resolved_cmd = last_cmd

                        if resolved_cmd:
                            p.parameters["command"] = resolved_cmd

        # ── 4.5. Handle CLARIFICATION_NEEDED (pseudo-agent mode) ──────────────
        # If the NLU decided it cannot classify the intent with enough confidence,
        # ask the user a targeted question instead of guessing.
        if (
            len(parsed_intents) == 1
            and parsed_intents[0].intent.value == "clarification_needed"
        ):
            question = parsed_intents[0].parameters.get(
                "question", "¿Puedes darme más detalles sobre lo que necesitas?"
            )
            reason = parsed_intents[0].parameters.get("reason", "")
            logger.info(f"[Orchestrator] CLARIFICATION_NEEDED — asking: '{question}' (reason: {reason})")
            # Store question so next turn gets fused context
            self._pending_clarification = question
            # Show popup if callback is registered (UI), otherwise speak
            if self.on_clarification_popup:
                try:
                    self.on_clarification_popup(question)
                except Exception as e:
                    logger.warning(f"[Orchestrator] on_clarification_popup failed: {e}")
            self.speak(question)
            return ToolResult(
                success=True,
                result_text=question,
                data={"clarification_pending": True, "reason": reason}
            )

        # ── 4.6. Auto screen context (Ultra + Auto-Ultra with anaphora) ────────
        # If ultra/auto-ultra mode is active, the query has anaphoric references,
        # and there's no explicit screen_vision intent or clipboard context,
        # automatically grab a screenshot and inject it as OCR text context.
        _ANAPHORA_SCREEN_TRIGGERS = re.compile(
            r'\b(este\s+error|ese\s+error|lo\s+que\s+ves|lo\s+que\s+sale|esto|eso|aquí|ahí|'
            r'en\s+pantalla|en\s+mi\s+pantalla|what\s+you\s+see|this\s+error|that\s+error)\b',
            re.I
        )
        _has_screen_intent = any(p.intent.value == "screen_vision" for p in parsed_intents)
        _has_clipboard = bool(clipboard_context)
        if (
            self.auto_screen_context
            and (self.ultra_mode or self.auto_ultra)
            and not _has_screen_intent
            and not _has_clipboard
            and _ANAPHORA_SCREEN_TRIGGERS.search(user_text)
        ):
            try:
                from koko.tools.screen_vision_tool import capture_screen_as_text
                screen_text = capture_screen_as_text()
                if screen_text and len(screen_text.strip()) > 10:
                    enriched_text = (
                        f"[CONTEXTO VISUAL AUTO — PANTALLA ACTUAL]\n{screen_text.strip()}\n\n"
                        + enriched_text
                    )
                    debug_steps.append({"step": "auto_screen_context", "chars": len(screen_text)})
                    logger.info(f"[Orchestrator] Auto screen context injected ({len(screen_text)} chars)")
            except Exception as e:
                logger.debug(f"[Orchestrator] Auto screen context failed (non-critical): {e}")

        # ── 5. Execute Intents (Dependency-Aware / Stage Execution) ──

        # Auto-infer dependencies if an intent references $output or has action write/message without source
        for idx, p in enumerate(parsed_intents):
            if idx > 0 and p.depends_on is None:
                if any(str(v) in ("$output", "$prev_result") for v in p.parameters.values()) or (p.input_binding and any(v in ("$output", "$prev_result") for v in p.input_binding.values())):
                    p.depends_on = idx - 1

        executed_results = []
        has_dependencies = any(p.depends_on is not None for p in parsed_intents)

        if len(parsed_intents) > 1 and not has_dependencies:
            from concurrent.futures import ThreadPoolExecutor
            logger.info(f"[AGENT] Executing {len(parsed_intents)} independent intents concurrently in parallel...")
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
                for fut in futures:
                    res, steps = fut.result()
                    executed_results.append(res)
                    debug_steps.extend(steps)
        else:
            # Sequential / Dependency-aware Stage Execution
            completed_map: dict[int, ToolResult] = {}
            for idx, p_intent in enumerate(parsed_intents):
                p_id = p_intent.id if p_intent.id is not None else idx

                # If intent depends on a previous intent, resolve data bindings and context
                if p_intent.depends_on is not None and p_intent.depends_on in completed_map:
                    parent_res = completed_map[p_intent.depends_on]
                    logger.info(f"[AGENT] Intent {p_id} depends on intent {p_intent.depends_on}. Resolving bindings...")

                    # Data binding (e.g. WhatsApp message from file read or search output)
                    if p_intent.input_binding:
                        for param_key, bind_expr in p_intent.input_binding.items():
                            if bind_expr in ("$output", "$prev_result", "$output.content", "$prev.content"):
                                p_intent.parameters[param_key] = parent_res.result_text
                            elif bind_expr.startswith("$") and parent_res.data:
                                field_name = bind_expr.lstrip("$")
                                if field_name in parent_res.data:
                                    p_intent.parameters[param_key] = parent_res.data[field_name]

                    # Also resolve any parameter whose literal value is "$output" or "$prev_result"
                    for p_key, p_val in list(p_intent.parameters.items()):
                        if str(p_val) in ("$output", "$prev_result", "$output.content", "$prev.content"):
                            p_intent.parameters[p_key] = parent_res.result_text
                        elif str(p_val).startswith("$") and parent_res.data:
                            f_name = str(p_val).lstrip("$")
                            if f_name in parent_res.data:
                                p_intent.parameters[p_key] = parent_res.data[f_name]

                    # Auto-bind content/message/attachments if missing in write/whatsapp/email actions
                    if p_intent.intent == IntentType.FILE_OPS and p_intent.parameters.get("action") in ("write", "create", "save", "append"):
                        if not p_intent.parameters.get("content") or p_intent.parameters.get("content") == "$output":
                            p_intent.parameters["content"] = parent_res.result_text
                    elif p_intent.intent == IntentType.WHATSAPP:
                        if not p_intent.parameters.get("message") or p_intent.parameters.get("message") == "$output":
                            p_intent.parameters["message"] = parent_res.result_text
                    elif p_intent.intent == IntentType.EMAIL:
                        if not p_intent.parameters.get("body") or p_intent.parameters.get("body") == "$output":
                            p_intent.parameters["body"] = parent_res.result_text
                        if parent_res.data and ("path" in parent_res.data or "image_path" in parent_res.data):
                            img_path = parent_res.data.get("path") or parent_res.data.get("image_path")
                            if img_path:
                                if "attachments" not in p_intent.parameters:
                                    p_intent.parameters["attachments"] = []
                                if img_path not in p_intent.parameters["attachments"]:
                                    p_intent.parameters["attachments"].append(img_path)
                    elif p_intent.intent == IntentType.SYSTEM_ACTION and p_intent.parameters.get("action") in ("open", "execute"):
                        if parent_res.data:
                            target_file_or_path = (
                                parent_res.data.get("copied_to")
                                or parent_res.data.get("path")
                                or parent_res.data.get("file_path")
                                or parent_res.data.get("target")
                                or parent_res.data.get("fileName")
                            )
                            dest_f = (
                                parent_res.data.get("destFolder")
                                or parent_res.data.get("destination")
                                or parent_res.data.get("folder_hint")
                            )
                            raw_tgt = (p_intent.parameters.get("target") or "").lower().strip()
                            if not raw_tgt or raw_tgt in (
                                "la imagen", "imagen", "la foto", "foto", "el archivo", "archivo",
                                "el documento", "documento", "el fichero", "fichero", "el video", "video",
                                "lo copiado", "la copia", "el resultado", "lo que has copiado", "$output", "$target", "$path"
                            ):
                                if target_file_or_path:
                                    p_intent.parameters["target"] = target_file_or_path
                                if dest_f and not p_intent.parameters.get("folder_hint"):
                                    p_intent.parameters["folder_hint"] = dest_f

                    # Cooperative conversational query context injection
                    if p_intent.cooperative and parent_res.result_text:
                        clause_query = p_intent.parameters.get("query", user_text)
                        combined_ctx = f"Contexto de la consulta previa: {parent_res.result_text}\nPregunta subordinada actual: {clause_query}"
                        enriched_text = f"{enriched_text}\n\n{combined_ctx}"

                # Fallback standalone resolution for $output / conversation summary when no parent in current turn
                if is_summary_request and conversation_summary_text:
                    if p_intent.intent == IntentType.FILE_OPS and (not p_intent.parameters.get("content") or p_intent.parameters.get("content") in ("$output", "$prev_result", "$conversation_summary")):
                        p_intent.parameters["content"] = conversation_summary_text
                    elif p_intent.intent == IntentType.EMAIL and (not p_intent.parameters.get("body") or p_intent.parameters.get("body") in ("$output", "$prev_result", "$conversation_summary")):
                        p_intent.parameters["body"] = conversation_summary_text

                res, steps = self._execute_single_intent(
                    p_intent,
                    detected_lang,
                    current_mode,
                    nlu_ms,
                    enriched_text,
                    user_text,
                    route,
                )
                completed_map[p_id] = res
                executed_results.append(res)
                debug_steps.extend(steps)

        # ── 10. Combine results & Speak once ─────────────────────────────────
        # Filter out canned refusal disclaimers if a vision tool succeeded
        has_successful_vision = any(
            (r.data and ("dimensions" in r.data or "entity" in r.data or "image_path" in r.data))
            or (parsed_intents and any(p.intent in (IntentType.SCREEN_VISION, IntentType.CAMERA) for p in parsed_intents) and r.success)
            for r in executed_results
        )

        filtered_results_text = []
        for r in executed_results:
            if not r.result_text:
                continue
            txt = r.result_text
            if has_successful_vision and any(sig in txt.lower() for sig in ("no tengo la capacidad de acceder a tu pantalla", "no puedo ver tu pantalla", "no tengo acceso a tu pantalla", "no dispongo de visión", "como modelo de lenguaje")):
                logger.info(f"[Orchestrator] Suppressing contradictory vision disclaimer: '{txt[:60]}...'")
                continue
            filtered_results_text.append(strip_emojis(txt))

        combined_str = strip_emojis(" ".join(filtered_results_text).strip())
        all_success = all(r.success for r in executed_results) if executed_results else False

        if combined_str:
            self.speak(combined_str)

        total_ms = (time.perf_counter() - start_turn) * 1000.0
        first_data = executed_results[0].data if (executed_results and executed_results[0].data) else {}
        intent_val = "multi" if len(executed_results) > 1 else first_data.get("intent", "none")
        total_tool_ms = sum(s.get("latency_ms", 0.0) for s in debug_steps if s.get("step") == "tool_executed")

        # Telemetry turn persistence
        self.telemetry.record_turn(TurnMetrics(
            mode=current_mode.value,
            stt_latency_ms=0.0,
            nlu_latency_ms=nlu_ms,
            tool_latency_ms=total_tool_ms,
            total_latency_ms=total_ms,
            intent=intent_val,
            success=all_success,
        ))

        # Persist conversation turn in active session memory
        if combined_str:
            self.session_manager.add_turn(user_text, combined_str, intent=intent_val)

        self.is_active = False
        transfer_info = next((r.data.get("transfer") for r in executed_results if r.data and "transfer" in r.data), None)
        res_data = {"debug_steps": debug_steps}
        if transfer_info:
            res_data["transfer"] = transfer_info
        confirmation_info = next(
            (r.data["confirmation"] for r in executed_results if r.data and "confirmation" in r.data), None
        )
        if confirmation_info:
            res_data["confirmation"] = confirmation_info
        return ToolResult(success=all_success, result_text=combined_str, data=res_data)

    def _on_background_done(self, task: Dict[str, Any]) -> None:
        """A Claude Code task finished: notify the island (via the daemon) and speak it."""
        ok = task.get("status") == "done"
        summary = task.get("result") or task.get("error") or ""
        head = f"Claude Code ha terminado en {task.get('project')}." if ok else f"Claude Code no ha podido terminar en {task.get('project')}."
        if self.on_background_event:
            self.on_background_event({"type": "task_done", "success": ok, "query": task.get("prompt", ""),
                                      "result_text": f"**{head}**\n\n{summary}".strip(), "task": task})
        else:
            self.speak(head)

    def confirm_pending(self, confirmation_id: str, approved: bool) -> ToolResult:
        """Resolves a pending action (returned with error='confirmation_required')."""
        pending = self.pending_confirmations.pop(confirmation_id)
        if pending is None:
            return ToolResult(
                success=False,
                result_text="Esa confirmación ya no es válida. Vuelve a pedírmelo.",
                error="confirmation_expired",
            )
        es = pending.lang != "en"
        if not approved:
            return ToolResult(success=True, result_text="Hecho, no lo hago." if es else "OK, cancelled.",
                              data={"cancelled": True})
        intent = pending.intent
        self._confirmed_intent_ids.add(id(intent))
        try:
            res, _steps = self._execute_single_intent(
                intent,
                pending.lang,
                self.game_detector.check_mode(),
                0.0,
                "",
                "",
                None,
            )
        finally:
            self._confirmed_intent_ids.discard(id(intent))
        if res.result_text:
            self.speak(strip_emojis(res.result_text))
        return res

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

        conversation_history = self.session_manager.get_history_for_llm(max_turns=5)

        # Low-confidence: route to AI layer
        if parsed_intent.confidence < CONFIDENCE_THRESHOLD and parsed_intent.intent.value == "unknown":
            _preferred = getattr(self, "response_model", "auto")
            if route.target_layer == "complex":
                logger.info(f"[AGENT] Routing to complex AI layer (complexity={route.complexity:.2f}, preferred_model={_preferred})")
                response_text = call_complex_layer(
                    enriched_text,
                    anthropic_key=self.config.anthropic_api_key,
                    gemini_key=self.config.gemini_api_key,
                    groq_key=self.config.groq_api_key,
                    history=conversation_history,
                    preferred_model=_preferred,
                )
            else:
                logger.info(f"[AGENT] Routing to base AI layer (preferred_model={_preferred}).")
                response_text = call_base_layer(
                    enriched_text,
                    gemini_key=self.config.gemini_api_key,
                    groq_key=self.config.groq_api_key,
                    anthropic_key=self.config.anthropic_api_key,
                    history=conversation_history,
                    preferred_model=_preferred,
                )

        # Ultra Mode Toggle intent handler
        if parsed_intent.intent == IntentType.ULTRA_MODE_TOGGLE:
            enabled = parsed_intent.parameters.get("enabled", not self.ultra_mode)
            self.toggle_ultra_mode(enabled)
            if detected_lang != "en":
                msg = (
                    "Modo Ultra activado. Todas las consultas serán analizadas exclusivamente por la IA clasificadora para máxima precisión."
                    if enabled else
                    "Modo Ultra desactivado. Volviendo al modo estándar de respuesta rápida."
                )
            else:
                msg = (
                    "Ultra Mode enabled. All queries will now be classified strictly by the AI for maximum accuracy."
                    if enabled else
                    "Ultra Mode disabled. Returning to standard fast response mode."
                )
            return ToolResult(success=True, result_text=msg, data={"ultra_mode": enabled, "intent": "ultra_mode_toggle"}), steps

        # Model Change intent handler
        if parsed_intent.intent == IntentType.MODEL_CHANGE:
            target = parsed_intent.parameters.get("target", "response")
            model = parsed_intent.parameters.get("model", "auto")
            if target == "nlu":
                self.set_nlu_model(model)
                if detected_lang != "en":
                    msg = "Modelo de clasificación NLU cambiado a {}.".format(model) if model != "auto" else "Modelo de clasificación NLU restaurado al modo automático por defecto."
                else:
                    msg = "NLU classification model set to {}.".format(model) if model != "auto" else "NLU classification model restored to default automatic mode."
            elif target == "base_layer":
                if hasattr(self.router, "set_base_layer_model"):
                    self.router.set_base_layer_model(model)
                if detected_lang != "en":
                    msg = "Capa base configurada a {}.".format(model)
                else:
                    msg = "Base layer set to {}.".format(model)
            elif target == "complex_layer":
                if hasattr(self.router, "set_complex_layer_model"):
                    self.router.set_complex_layer_model(model)
                if detected_lang != "en":
                    msg = "Capa compleja configurada a {}.".format(model)
                else:
                    msg = "Complex layer set to {}.".format(model)
            elif target == "web_layer":
                if hasattr(self.router, "set_web_research_model"):
                    self.router.set_web_research_model(model)
                if detected_lang != "en":
                    msg = "Capa de investigación web configurada a {}.".format(model)
                else:
                    msg = "Web research layer set to {}.".format(model)
            else:
                self.set_response_model(model)
                if detected_lang != "en":
                    msg = "Modelo de respuesta cambiado a {}.".format(model) if model != "auto" else "Modelo de respuesta restaurado al modo automático por defecto."
                else:
                    msg = "Response model set to {}.".format(model) if model != "auto" else "Response model restored to default automatic mode."
            return ToolResult(success=True, result_text=msg, data={"model_change": True, "target": target, "model": model, "intent": "model_change"}), steps

        # External AI delegation intent handler
        if parsed_intent.intent == IntentType.EXTERNAL_AI:
            from koko.providers.ai_router import call_direct_model
            ext_provider = parsed_intent.parameters.get("provider", "")
            ext_query = parsed_intent.parameters.get("query", user_input)
            ext_action = parsed_intent.parameters.get("action", "query")
            ext_layer = parsed_intent.parameters.get("layer", "")
            ext_model = parsed_intent.parameters.get("model", None)

            if ext_action == "reconfigure" and ext_layer:
                # Layer reconfiguration via EXTERNAL_AI intent
                ext_mgr = getattr(self, "extension_manager", None)
                if ext_mgr:
                    ext = ext_mgr.get_extension("external_ai")
                    if ext:
                        result = ext.execute_action("reconfigure_layers", {"layer": ext_layer, "model": ext_model or ext_provider})
                        msg = result.get("message", "Capa reconfigurada.")
                        return ToolResult(success=True, result_text=msg, data=result), steps
            else:
                # Direct model query delegation
                cfg = self.config
                response = call_direct_model(
                    provider=ext_provider,
                    prompt=ext_query,
                    history=None,
                    model=ext_model,
                    openai_key=getattr(cfg, "openai_api_key", None),
                    anthropic_key=getattr(cfg, "anthropic_api_key", None),
                    gemini_key=getattr(cfg, "gemini_api_key", None),
                    perplexity_key=getattr(cfg, "perplexity_api_key", None),
                    deepseek_key=getattr(cfg, "deepseek_api_key", None),
                )
                provider_label = ext_provider.capitalize()
                if response.startswith("[Error]"):
                    msg = response
                else:
                    msg = "[{}] {}".format(provider_label, response)
                return ToolResult(
                    success=not response.startswith("[Error]"),
                    result_text=msg,
                    data={"provider": ext_provider, "response": response, "intent": "external_ai"},
                ), steps

        # Gaming Mode Toggle intent handler
        if parsed_intent.intent == IntentType.GAMING_MODE_TOGGLE:
            enabled = parsed_intent.parameters.get("enabled")
            new_state = self.toggle_gaming_mode(enabled)
            if detected_lang != "en":
                msg = (
                    "Modo Gaming activado. Consumo de recursos al mínimo y escucha por palabra clave optimizada para no interferir en tus partidas."
                    if new_state else
                    "Modo Gaming desactivado. Volviendo a modo estándar."
                )
            else:
                msg = (
                    "Gaming Mode enabled. Minimal resource footprint active with optimized wakeword standby."
                    if new_state else
                    "Gaming Mode disabled. Returning to standard mode."
                )
            return ToolResult(success=True, result_text=msg, data={"gaming_mode": new_state, "intent": "gaming_mode_toggle"}), steps

        # Wakeword Standby Mode Toggle intent handler
        if parsed_intent.intent == IntentType.WAKEWORD_MODE_TOGGLE:
            enabled = parsed_intent.parameters.get("enabled")
            new_state = self.toggle_wakeword_mode(enabled)
            if detected_lang != "en":
                msg = (
                    "Modo Wakeword activado. Koko permanecerá en reposo escuchando únicamente tus palabras clave de activación."
                    if new_state else
                    "Modo Wakeword desactivado. Escucha continua estándar restablecida."
                )
            else:
                msg = (
                    "Wakeword Standby Mode enabled. Koko will stay in low-power standby listening for your trigger words."
                    if new_state else
                    "Wakeword Standby Mode disabled. Standard listening restored."
                )
            return ToolResult(success=True, result_text=msg, data={"wakeword_mode": new_state, "intent": "wakeword_mode_toggle"}), steps

        # Session Control intent handler (voice session management)
        if parsed_intent.intent == IntentType.SESSION_CONTROL:
            action = parsed_intent.parameters.get("action", "create")
            query = parsed_intent.parameters.get("query", "").strip()

            if action == "create":
                new_sess = self.session_manager.create_session()
                msg = (
                    f"Nueva sesión creada: '{new_sess.title}'. ¿En qué puedo ayudarte?"
                    if detected_lang != "en" else
                    f"New session started: '{new_sess.title}'. How can I help you?"
                )
                return ToolResult(success=True, result_text=msg, data={"session_id": new_sess.id, "intent": "session_control"}), steps

            elif action == "restore":
                restored = self.session_manager.restore_session_by_date(query) or self.session_manager.restore_session(query)
                if restored:
                    msg = (
                        f"Sesión '{restored.title}' restaurada con éxito ({len(restored.turns)} consultas previas recordadas)."
                        if detected_lang != "en" else
                        f"Session '{restored.title}' restored successfully ({len(restored.turns)} previous queries loaded)."
                    )
                    return ToolResult(success=True, result_text=msg, data={"session_id": restored.id, "intent": "session_control"}), steps
                else:
                    msg = (
                        f"No encontré ninguna sesión que coincida con '{query}'."
                        if detected_lang != "en" else
                        f"Could not find any session matching '{query}'."
                    )
                    return ToolResult(success=False, result_text=msg, error="Session not found"), steps

            elif action == "list":
                sessions = self.session_manager.list_sessions()
                if not sessions:
                    msg = "No hay sesiones guardadas todavía." if detected_lang != "en" else "No saved sessions yet."
                else:
                    lines = [f"- {s.get('date_str', '')}: {s.get('title', '')} ({s.get('turn_count', 0)} consultas)" for s in sessions[:5]]
                    msg = (
                        f"Tienes {len(sessions)} sesión(es) guardada(s):\n" + "\n".join(lines)
                        if detected_lang != "en" else
                        f"You have {len(sessions)} saved session(s):\n" + "\n".join(lines)
                    )
                return ToolResult(success=True, result_text=msg, data={"sessions": sessions, "intent": "session_control"}), steps

            elif action == "clear_current":
                self.session_manager.clear_active_history()
                msg = (
                    "Memoria de la conversación actual reiniciada."
                    if detected_lang != "en" else
                    "Active conversation memory cleared."
                )
                return ToolResult(success=True, result_text=msg, data={"intent": "session_control"}), steps

        # Verbosity Control intent handler
        if parsed_intent.intent == IntentType.VERBOSITY_CONTROL:
            lvl = parsed_intent.parameters.get("level", "normal")
            if hasattr(self.config, "assistant"):
                self.config.assistant.verbosity = lvl
            lvl_names_es = {"concise": "conciso y breve", "detailed": "detallado y explicativo", "normal": "estándar"}
            lvl_names_en = {"concise": "concise and brief", "detailed": "detailed and explanatory", "normal": "standard"}
            msg = (
                f"Modo de respuesta cambiado a {lvl_names_es.get(lvl, lvl)}."
                if detected_lang != "en" else
                f"Response verbosity set to {lvl_names_en.get(lvl, lvl)}."
            )
            return ToolResult(success=True, result_text=msg, data={"verbosity": lvl, "intent": "verbosity_control"}), steps

        # Mic VAD Calibration intent handler
        if parsed_intent.intent == IntentType.MIC_CALIBRATE:
            new_th = 30.0
            if hasattr(self, "continuous_voice") and self.continuous_voice:
                try:
                    new_th = self.continuous_voice.calibrate_noise_floor()
                except Exception:
                    pass
            msg = (
                f"Micrófono calibrado correctamente. Nuevo umbral VAD: {new_th:.1f} RMS."
                if detected_lang != "en" else
                f"Microphone successfully calibrated. New VAD threshold: {new_th:.1f} RMS."
            )
            return ToolResult(success=True, result_text=msg, data={"threshold": new_th, "intent": "mic_calibrate"}), steps

        # System Telemetry intent handler
        if parsed_intent.intent == IntentType.SYSTEM_TELEMETRY:
            summary_msg = self.telemetry.get_spoken_summary(lang=detected_lang)
            return ToolResult(success=True, result_text=summary_msg, data={"intent": "system_telemetry"}), steps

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

        # ── Phase 0: mandatory confirmation for dangerous actions ──
        # Never auto-approved. With a synchronous callback (CLI) it is asked
        # directly; otherwise it is left pending and the UI confirms it with
        # `confirm_action`.
        confirm_info = confirmation.classify(tool_name, parsed_intent.parameters, lang=detected_lang)
        if confirm_info and id(parsed_intent) not in self._confirmed_intent_ids:
            if self.on_confirm_action is not None:
                approved = bool(self.on_confirm_action(confirm_info))
                if not approved:
                    msg = "Acción cancelada." if detected_lang != "en" else "Action cancelled."
                    return ToolResult(success=False, result_text=msg, error="confirmation_denied"), steps
            else:
                pending = self.pending_confirmations.add(parsed_intent, confirm_info, detected_lang)
                steps.append({"step": "confirmation_required", "tool": tool_name, "id": pending.id})
                msg = (
                    f"{confirm_info['title']} Confírmalo en la isla."
                    if detected_lang != "en"
                    else f"{confirm_info['title']} Please confirm it in the island."
                )
                return ToolResult(
                    success=False,
                    result_text=msg,
                    error="confirmation_required",
                    data={"confirmation": {"id": pending.id, "tool": tool_name, **confirm_info}},
                ), steps

        if needs_elevation:
            action_id = f"{tool_name}_{action or git_cmd}"
            if not self.permission_broker.is_elevated_for(action_id):
                # The user has already confirmed above (UI/CLI); voice verification
                # is an optional extra layer when voice_auth_enabled.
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
            _preferred = getattr(self, "response_model", "auto")
            complex_response = call_complex_layer(
                escalation_prompt,
                anthropic_key=self.config.anthropic_api_key,
                gemini_key=self.config.gemini_api_key,
                groq_key=self.config.groq_api_key,
                preferred_model=_preferred,
            )
            if complex_response:
                tool_result.result_text = complex_response.strip()
                steps.append({
                    "step": "layer_escalation",
                    "reason": "tool_failure_missing_target",
                    "target_layer": "complex"
                })

        # If tool result is empty / general chat / or enriched with clipboard context → route to AI per clause
        needs_ai_routing = (
            (not tool_result.result_text or tool_result.result_text == "No se requiere ninguna acción de herramienta." or "[Texto seleccionado" in enriched_text)
            and (parsed_intent.intent == IntentType.GENERAL_CHAT or parsed_intent.intent == IntentType.UNKNOWN)
        )
        if needs_ai_routing:
            
            clause_text = parsed_intent.parameters.get("query") or user_text
            clause_enriched = enriched_text


            from koko.tools.web_research import needs_search, needs_search_llm, search, format_as_context
            # Only search if the AIRouter didn't already enrich at step 4 (avoids double-search).
            # needs_search_llm is only called as fallback when the fast heuristic is uncertain.
            _already_searched = getattr(route, "use_search", False)
            if not _already_searched and (
                needs_search(clause_text)
                or needs_search_llm(clause_text, groq_api_key=self.config.groq_api_key, gemini_api_key=self.config.gemini_api_key, anthropic_api_key=self.config.anthropic_api_key)
            ):
                s_res = search(clause_text, serper_api_key=self.config.serper_api_key)
                if s_res.get("success"):
                    ctx = format_as_context(s_res)
                    clause_enriched = f"{clause_enriched}\n\n{ctx}"
                    steps.append({"step": "clause_web_search", "clause": clause_text[:40], "results_found": True})

            # Apply token budget manager to protect model context window
            from koko.utils.context_budget import _estimate_tokens, _truncate_to_tokens, DEFAULT_TOKEN_BUDGET
            if _estimate_tokens(clause_enriched) > DEFAULT_TOKEN_BUDGET:
                logger.info(f"[Orchestrator] Enriched text ({_estimate_tokens(clause_enriched)} tokens) exceeds budget ({DEFAULT_TOKEN_BUDGET}). Applying truncation.")
                clause_enriched = _truncate_to_tokens(clause_enriched, DEFAULT_TOKEN_BUDGET)

            clause_route = self.ai_router.route(clause_text)
            _preferred = getattr(self, "response_model", "auto")
            if clause_route.target_layer == "complex":
                logger.info(f"[AGENT] Routing clause '{clause_text[:30]}...' to Claude Sonnet (complexity={clause_route.complexity:.2f}, preferred={_preferred})")
                response_text = call_complex_layer(
                    clause_enriched,
                    anthropic_key=self.config.anthropic_api_key,
                    gemini_key=self.config.gemini_api_key,
                    groq_key=self.config.groq_api_key,
                    history=conversation_history,
                    preferred_model=_preferred,
                )
            else:
                logger.info(f"[AGENT] Routing clause '{clause_text[:30]}...' to base AI layer (preferred={_preferred}).")
                response_text = call_base_layer(
                    clause_enriched,
                    gemini_key=self.config.gemini_api_key,
                    groq_key=self.config.groq_api_key,
                    anthropic_key=self.config.anthropic_api_key,
                    history=conversation_history,
                    preferred_model=_preferred,
                )
            tool_result.result_text = response_text


        return tool_result, steps

    # ─────────────────────────────────────────────────────────────────────────
    # SESSION VOICE SWITCH
    # ─────────────────────────────────────────────────────────────────────────

    _SESSION_SWITCH_INTENTS = re.compile(
        r'\b(?:'
        r'cambia(?:\s+a)?\s+(?:la\s+)?sesi[o\u00f3]n'
        r'|abre\s+(?:la\s+)?sesi[o\u00f3]n'
        r'|pasa(?:\s+a)?\s+(?:la\s+)?sesi[o\u00f3]n'
        r'|carga(?:\s+(?:la\s+)?)?sesi[o\u00f3]n'
        r'|restaura(?:\s+(?:la\s+)?)?sesi[o\u00f3]n'
        r'|retoma(?:\s+(?:la\s+)?)?sesi[o\u00f3]n'
        r'|cambia\s+a\s+la\s+m[a\u00e1]s\s+reciente'
        r'|abre\s+la\s+m[a\u00e1]s\s+reciente'
        r'|cambia\s+a\s+la\s+[u\u00fa]ltima'
        r'|abre\s+la\s+[u\u00fa]ltima\s+sesi[o\u00f3]n'
        r')\b',
        re.IGNORECASE
    )

    def _handle_session_voice_switch(self, text: str) -> Optional[Dict[str, Any]]:
        """
        Detects session-switch voice commands and restores the matching session.

        Recognised patterns:
          - "cambia a la sesi\u00f3n m\u00e1s reciente" / "cambia a la \u00faltima sesi\u00f3n"
          - "cambia a la sesi\u00f3n del d\u00eda X" / "cambia a la sesi\u00f3n del lunes"
          - "cambia a la sesi\u00f3n llamada X" / "abre la sesi\u00f3n X"
          - "restaura la sesi\u00f3n de ayer" / "retoma la sesi\u00f3n del 25 de agosto"

        Returns a result dict with the session info, or None if not a session command.
        """
        lower = text.lower().strip()

        # Only activate if the phrase looks like a session navigation command
        if not self._SESSION_SWITCH_INTENTS.search(lower):
            if not re.search(r'\b(?:cambia\s+a\s+la\s+m[a\u00e1]s\s+reciente|cambia\s+a\s+la\s+[u\u00fa]ltima)\b', lower, re.I):
                return None

        all_sessions = self.session_manager.list_sessions()
        if not all_sessions:
            return {
                "action": "session_switch",
                "success": False,
                "message": "No tengo sesiones guardadas todav\u00eda."
            }

        # 1. "Most recent" / "latest" shorthand
        if re.search(r'\b(?:m[a\u00e1]s\s+reciente|[u\u00fa]ltima|last|latest|most\s+recent)\b', lower, re.I):
            target = all_sessions[0]
            session = self.session_manager.restore_session(target["id"])
            if session:
                return {
                    "action": "session_switch",
                    "success": True,
                    "session_id": session.id,
                    "session_title": session.title,
                    "message": f"Cambiado a la sesi\u00f3n m\u00e1s reciente: \u00ab{session.title}\u00bb. \u00bfContinuamos donde lo dejamos?"
                }

        # 2. Title / name match
        name_m = re.search(
            r'\b(?:llamada|titulada|que\s+se\s+llama|named?)\s+["\']?(.+?)["\']?(?:\s*$|\s+(?:de|del|con))',
            lower, I
        )
        if not name_m:
            after_m = re.search(r'\bsesi[o\u00f3]n\s+(.+)', lower, re.I)
            if after_m:
                fragment = after_m.group(1).strip()
                if not re.search(
                    r'\b(?:de|del|hoy|ayer|lunes|martes|mi[e\u00e9]rcoles|jueves|viernes|s[a\u00e1]bado|domingo'
                    r'|enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre|\d)\b',
                    fragment, re.I
                ):
                    class _M:
                        def __init__(self, val):
                            self._val = val
                        def group(self, n):
                            return self._val
                    name_m = _M(fragment)

        if name_m:
            needle = name_m.group(1).strip().lower()
            for s in all_sessions:
                if needle in s.get("title", "").lower():
                    session = self.session_manager.restore_session(s["id"])
                    if session:
                        return {
                            "action": "session_switch",
                            "success": True,
                            "session_id": session.id,
                            "session_title": session.title,
                            "message": f"Sesi\u00f3n \u00ab{session.title}\u00bb restaurada. \u00bfSeguimos?"
                        }

        # 3. Date / day expression
        session = self.session_manager.restore_session_by_date(text)
        if session:
            return {
                "action": "session_switch",
                "success": True,
                "session_id": session.id,
                "session_title": session.title,
                "message": f"Cargada la sesi\u00f3n \u00ab{session.title}\u00bb. Est\u00e1s de vuelta en esa conversaci\u00f3n. \u00bfEn qu\u00e9 seguimos?"
            }

        return None

    # ─────────────────────────────────────────────────────────────────────────
    # PROFILE VOICE SWITCH
    # ─────────────────────────────────────────────────────────────────────────

    def _handle_profile_voice_action(self, text: str) -> Optional[Dict[str, Any]]:
        """
        Handles conversational switching/calling to specific AI profiles/personas
        and hanging up / returning to the main assistant.
        E.g. "ponme con JARVIS", "habla con JARVIS", "cambia a ivi", "cambia a JARVIS", "cuelga con el perfil".
        """
        lower = text.lower().strip()
        all_profiles = self.profile_manager.list_profiles()
        current_profile = self.profile_manager.get_active_profile()

        # 1. Hangup / Disconnect
        is_hangup = any(lower == w or lower.startswith(w + " ") or lower.endswith(" " + w) for w in (
            "cuelga", "colgar", "cuelga llamada", "colgar llamada", "termina llamada", "terminar llamada",
            "cuelga con el perfil", "desconéctate", "desconectate", "desconectar perfil", "desconecta perfil",
            "vuelve a koko", "volver a koko", "pasa a koko", "pasar a koko"
        ))
        if is_hangup:
            default_target = next((p for p in all_profiles if p.id == "koko"), all_profiles[0] if all_profiles else None)
            if default_target:
                prev_name = current_profile.name if current_profile else "el perfil activo"
                self.profile_manager.set_active_profile(default_target.id)
                self.persona.name = default_target.name
                self.persona.system_prompt = default_target.system_prompt
                self.persona.voice_id = default_target.voice_id
                self.persona.verbosity = default_target.verbosity
                self.persona.ultra_mode = default_target.ultra_mode
                self.ultra_mode = default_target.ultra_mode
                if hasattr(self, "active_nlu_provider") and self.active_nlu_provider:
                    self.active_nlu_provider.ultra_mode = default_target.ultra_mode
                if hasattr(self, "active_tts_provider") and self.active_tts_provider and hasattr(self.active_tts_provider, "set_voice"):
                    try:
                        self.active_tts_provider.set_voice(default_target.voice_id)
                    except Exception:
                        pass
                if hasattr(self, "config") and self.config:
                    self.config.assistant.name = default_target.name
                    self.config.assistant.verbosity = default_target.verbosity
                    self.config.assistant.ultra_mode = default_target.ultra_mode
                    try:
                        self.config.save(self.config_path)
                    except Exception:
                        pass
                msg = f"Llamada finalizada con {prev_name}. De vuelta con {default_target.name}, ¿en qué puedo ayudarte?"
                return {
                    "action": "hangup",
                    "previous_profile": prev_name,
                    "active_profile": default_target.model_dump(),
                    "message": msg
                }

        # 2. Profile Switch / Connect
        switch_match = re.search(
            r'\b(?:ponme\s+con|con[eé]ctame\s+con|conectame\s+con|habla\s+con|pasa\s+con|pasa\s+a'
            r'|cambia\s+al\s+perfil|cambiar\s+al\s+perfil|activa\s+el\s+perfil|activar\s+el\s+perfil'
            r'|cambia\s+a|cambiar\s+a|perfil\s+de|conectar\s+con)\s+'
            r'["\']?([a-zA-Z0-9_\-]+)["\']?',
            lower
        )
        # "pasa a <profile>" only when the token matches a known profile name
        if not switch_match:
            pasa_m = re.search(r'\bpasa\s+a\s+([a-zA-Z0-9_\-]+)', lower)
            if pasa_m:
                candidate = pasa_m.group(1).strip().lower()
                known_ids = {p.id.lower() for p in all_profiles} | {p.name.lower() for p in all_profiles}
                if candidate in known_ids:
                    switch_match = pasa_m

        if switch_match:
            target_raw = switch_match.group(1).strip().lower()
            if target_raw in ("cuidado", "musica", "música", "pantalla", "modo", "sesion", "sesión", "la", "el", "una", "un", "las", "los", "otra", "otro"):
                return None

            matched_profile = None
            for p in all_profiles:
                if p.id.lower() == target_raw or p.name.lower() == target_raw:
                    matched_profile = p
                    break
            if not matched_profile:
                for p in all_profiles:
                    if target_raw in p.name.lower() or target_raw in p.id.lower():
                        matched_profile = p
                        break

            if matched_profile:
                self.profile_manager.set_active_profile(matched_profile.id)
                self.persona.name = matched_profile.name
                self.persona.system_prompt = matched_profile.system_prompt
                self.persona.voice_id = matched_profile.voice_id
                self.persona.verbosity = matched_profile.verbosity
                self.persona.ultra_mode = matched_profile.ultra_mode
                self.ultra_mode = matched_profile.ultra_mode
                if hasattr(self, "active_nlu_provider") and self.active_nlu_provider:
                    self.active_nlu_provider.ultra_mode = matched_profile.ultra_mode
                if hasattr(self, "active_tts_provider") and self.active_tts_provider and hasattr(self.active_tts_provider, "set_voice"):
                    try:
                        self.active_tts_provider.set_voice(matched_profile.voice_id)
                    except Exception:
                        pass
                if hasattr(self, "config") and self.config:
                    self.config.assistant.name = matched_profile.name
                    self.config.assistant.verbosity = matched_profile.verbosity
                    self.config.assistant.ultra_mode = matched_profile.ultra_mode
                    try:
                        self.config.save(self.config_path)
                    except Exception:
                        pass

                if matched_profile.id == "jarvis":
                    msg = "Conectando con JARVIS. En línea, señor. Sistemas listos y a su total disposición."
                elif matched_profile.id == "koko":
                    msg = "¡Hola! Ya estoy aquí contigo, ¿en qué te puedo ayudar?"
                else:
                    msg = f"Conexión establecida con el perfil {matched_profile.name}. ¿En qué puedo asistirte hoy?"
                return {
                    "action": "profile_switch",
                    "target_profile": matched_profile.model_dump(),
                    "active_profile": matched_profile.model_dump(),
                    "message": msg
                }
            else:
                # If command is not an explicit profile switch (e.g. "cambia a <something>"), return None to let session/system tools handle it
                is_explicit_profile_cmd = bool(re.search(r'\b(?:perfil|ponme\s+con|con[eé]ctame\s+con|conectame\s+con|habla\s+con)\b', lower))
                if not is_explicit_profile_cmd:
                    return None
                available_names = ", ".join([p.name for p in all_profiles])
                return {
                    "action": "not_found",
                    "message": f"No he encontrado el perfil '{target_raw}'. Los perfiles disponibles son: {available_names}."
                }

        return None
