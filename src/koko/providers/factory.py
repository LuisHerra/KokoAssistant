import logging
from typing import Optional

from koko.config import AppConfig
from koko.core.game_detector import AssistantMode
from koko.providers.base import BaseNLUProvider, BaseSTTProvider, BaseTTSProvider
from koko.providers.gemini_provider import GeminiNLUProvider
from koko.providers.groq_provider import GroqNLUProvider, GroqSTTProvider
from koko.providers.local_provider import LocalNLUProvider, LocalSTTProvider, LocalTTSProvider

logger = logging.getLogger(__name__)

class ProviderFactory:
    """
    Factory for instantiating and swapping STT, NLU, and TTS providers based on AssistantMode.
    """

    def __init__(self, config: AppConfig):
        self.config = config
        self.current_mode: AssistantMode = AssistantMode.QUALITY

    def get_nlu_provider(
        self,
        mode: AssistantMode,
        macro_manager: Optional[object] = None,
        extension_manager: Optional[object] = None,
    ) -> BaseNLUProvider:
        ultra_mode = getattr(self.config.assistant, "ultra_mode", False)
        auto_ultra = getattr(self.config.assistant, "auto_ultra", True)
        if mode == AssistantMode.GAMING:
            if self.config.groq_api_key:
                logger.info("Using Groq Llama Cloud NLU (Gaming Mode / Low Resource).")
                return GroqNLUProvider(api_key=self.config.groq_api_key)
            elif self.config.gemini_api_key:
                logger.info("Using Gemini Flash Cloud NLU (Gaming Mode / Quota Fallback).")
                return GeminiNLUProvider(api_key=self.config.gemini_api_key)

        logger.info(f"Using Local/Hybrid NLU Provider (Quality Mode, ultra_mode={ultra_mode}, auto_ultra={auto_ultra}).")
        return LocalNLUProvider(
            groq_api_key=self.config.groq_api_key,
            gemini_api_key=self.config.gemini_api_key,
            anthropic_api_key=self.config.anthropic_api_key,
            ultra_mode=ultra_mode,
            auto_ultra=auto_ultra,
            macro_manager=macro_manager,
            extension_manager=extension_manager,
        )

    def get_stt_provider(self, mode: AssistantMode) -> BaseSTTProvider:
        stt_model = getattr(self.config.providers, "stt_model", "medium")

        if mode == AssistantMode.GAMING:
            if self.config.groq_api_key:
                logger.info(f"[Gaming Mode] Using Groq Whisper Cloud STT (0% local CPU, model={stt_model}).")
                return GroqSTTProvider(api_key=self.config.groq_api_key, model=stt_model)
            # No cloud key: fall back to a lighter local model chosen by the user
            gaming_model = getattr(self.config.gaming_mode, "stt_model_gaming", "small")
            stt_device = getattr(self.config.providers, "stt_device", "auto")
            stt_compute_type = getattr(self.config.providers, "stt_compute_type", "auto")
            logger.info(
                f"[Gaming Mode] Using Local STT with lighter model '{gaming_model}' "
                f"(Quality model: '{stt_model}', device={stt_device})."
            )
            return LocalSTTProvider(
                model_name=gaming_model,
                device=stt_device,
                compute_type=stt_compute_type,
                groq_api_key=self.config.groq_api_key,
            )

        # Quality mode: use the full model configured by the user
        if self.config.groq_api_key:
            logger.info(f"Using Groq Whisper Cloud STT (BYOK, model={stt_model}).")
            return GroqSTTProvider(api_key=self.config.groq_api_key, model=stt_model)

        stt_device = getattr(self.config.providers, "stt_device", "auto")
        stt_compute_type = getattr(self.config.providers, "stt_compute_type", "auto")
        logger.info(f"Using Local STT Provider (model={stt_model}, device={stt_device}, compute_type={stt_compute_type}).")
        return LocalSTTProvider(
            model_name=stt_model,
            device=stt_device,
            compute_type=stt_compute_type,
            groq_api_key=self.config.groq_api_key,
        )

    def get_tts_provider(self, mode: AssistantMode) -> BaseTTSProvider:
        logger.info(f"Using TTS Provider for mode: {mode.value}.")
        return LocalTTSProvider()
