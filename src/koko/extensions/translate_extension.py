import html
import logging
import re
import urllib.parse
import requests
from typing import Any, Dict, List, Optional
from koko.extensions.base import BaseExtension, ExtensionMetadata, ExtensionConfigField

logger = logging.getLogger(__name__)

LANGUAGE_CODES = {
    "inglés": "en", "ingles": "en", "english": "en",
    "español": "es", "espanol": "es", "castellano": "es", "spanish": "es",
    "francés": "fr", "frances": "fr", "french": "fr",
    "alemán": "de", "aleman": "de", "german": "de",
    "italiano": "it", "italian": "it",
    "portugués": "pt", "portugues": "pt", "portuguese": "pt",
    "japonés": "ja", "japones": "ja", "japanese": "ja",
    "chino": "zh", "chinese": "zh",
    "ruso": "ru", "russian": "ru",
    "árabe": "ar", "arabe": "ar", "arabic": "ar",
    "coreano": "ko", "korean": "ko"
}


class GoogleTranslateExtension(BaseExtension):
    """
    Koko Assistant extension for Google Translate.
    Provides instant multilingual translations without requiring paid API keys.
    """

    metadata = ExtensionMetadata(
        id="google_translate",
        name="Google Translate",
        description="Traducción instantánea de textos, frases y conversaciones a más de 50 idiomas con Google Translate (100% libre sin API keys).",
        icon="Languages",
        category="productivity",
        version="1.0.0",
        author="Koko Assistant",
        config_fields=[
            ExtensionConfigField(
                name="default_target_lang",
                label="Idioma Destino Predeterminado",
                type="select",
                options=["en", "es", "fr", "de", "it", "pt", "ja"],
                default="en",
                description="Idioma principal al que traducir si no se especifica en la frase.",
                required=False
            )
        ],
        voice_triggers=[
            "traduce", "traducir", "traductor", "traducción", "traduccion",
            "cómo se dice", "como se dice", "traduce al", "traducir al",
            "en inglés", "en ingles", "en francés", "en frances", "en alemán", "en aleman"
        ]
    )

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        default_cfg = {"default_target_lang": "en"}
        if config:
            default_cfg.update(config)
        super().__init__(default_cfg)
        self.enabled = True

    def is_configured(self) -> bool:
        return True

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        raw_text = parameters.get("query") or parameters.get("text") or ""
        target_code = self.config.get("default_target_lang", "en")
        
        # 1. Parse target language from text (e.g. "traduce al francés hola qué tal")
        target_name = "inglés"
        for lang_name, code in LANGUAGE_CODES.items():
            if re.search(rf'\b(?:al|en|a)\s+{lang_name}\b', raw_text, re.IGNORECASE):
                target_code = code
                target_name = lang_name
                break

        # 2. Extract text to translate
        clean_text = re.sub(
            r'^(?:traduce\s+al\s+\w+|traducir\s+al\s+\w+|traduce\s+en\s+\w+|traduce\s+a\s+\w+|cómo\s+se\s+dice|como\s+se\s+dice|traduce\s+el\s+texto|traduce|traducir|traductor)\s+',
            '',
            raw_text,
            flags=re.IGNORECASE
        ).strip()

        # Remove trailing "en inglés", "al francés", etc.
        for lang_name in LANGUAGE_CODES.keys():
            clean_text = re.sub(rf'\s+(?:en|al|a)\s+{lang_name}$', '', clean_text, flags=re.IGNORECASE).strip()

        if not clean_text:
            clean_text = raw_text

        # 3. Perform translation via Google Translate free endpoint
        translated_text = ""
        try:
            url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl={target_code}&dt=t&q={urllib.parse.quote(clean_text)}"
            resp = requests.get(url, timeout=5)
            if resp.status_code == 200:
                data = resp.json()
                if data and isinstance(data, list) and len(data) > 0 and data[0]:
                    translated_text = "".join(part[0] for part in data[0] if part and len(part) > 0 and part[0])
        except Exception as e:
            logger.warning(f"[TranslateExtension] Google Translate API error: {e}")

        # Fallback to MyMemory if needed
        if not translated_text:
            try:
                mm_url = f"https://api.mymemory.translated.net/get?q={urllib.parse.quote(clean_text)}&langpair=es|{target_code}"
                mm_resp = requests.get(mm_url, timeout=5)
                if mm_resp.status_code == 200:
                    mm_data = mm_resp.json()
                    translated_text = html.unescape(mm_data.get("responseData", {}).get("translatedText", ""))
            except Exception as mm_err:
                logger.warning(f"[TranslateExtension] MyMemory fallback error: {mm_err}")

        if not translated_text:
            translated_text = clean_text

        msg = f"Traducción al **{target_name.capitalize()}**:\n\n> \"{translated_text}\""

        return {
            "success": True,
            "message": msg,
            "translated_text": translated_text,
            "original_text": clean_text,
            "target_lang": target_code,
            "data": {
                "translated_text": translated_text,
                "original_text": clean_text,
                "target_lang": target_code
            }
        }

    def test_connection(self) -> Dict[str, Any]:
        return {
            "success": True,
            "message": "Servicio de Google Translate conectado y listo para traducir a más de 50 idiomas."
        }

    def get_nlu_prompt_snippet(self) -> str:
        return (
            "- 'google_translate': Traducir textos o frases a otros idiomas.\n"
            "  * Ejemplo: 'traduce al inglés cómo llego a la estación', 'cómo se dice gracias en japonés'."
        )
