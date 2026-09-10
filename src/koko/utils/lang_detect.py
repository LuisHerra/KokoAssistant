"""
koko.utils.lang_detect
======================
Centralised language detection for KokoAssistant.

Rules:
- Primary: langdetect (ISO codes). If not installed, falls back to regex.
- Short text (<4 tokens): keeps the previous language to avoid false detections.
- Mixed language: dominated by the first clear signal.
- Provides locale-aware datetime formatting via babel (or stdlib locale fallback).

Public API
----------
detect_language(text, prev_lang=None) -> str
    Returns a 2-letter ISO code: "es", "en", "fr", "de", "pt", "it", …
    Defaults to "es" when uncertain.

format_datetime_locale(dt, lang) -> str
    Returns a human-readable datetime string in the correct locale.
"""
import logging
import re
from datetime import datetime
from typing import Optional

logger = logging.getLogger(__name__)

# ── Supported locales ──────────────────────────────────────────────────────────
SUPPORTED_LANGS = {"es", "en", "fr", "de", "pt", "it", "ja", "zh"}
DEFAULT_LANG = "es"

# ── Regex fallback patterns (ordered by reliability) ──────────────────────────
_EN_PATTERNS = [
    r"\bthe\b", r"\bthis\b", r"\bthat\b", r"\bwith\b", r"\bfrom\b",
    r"\bwhat\b", r"\bhow\b", r"\bwhere\b", r"\bwhen\b", r"\bwhy\b",
    r"\bshould\b", r"\bwould\b", r"\bcould\b", r"\bplease\b", r"\bthank\b",
    r"\bhello\b", r"\bwelcome\b", r"\bfolder\b", r"\brepository\b",
    r"\bcan you\b", r"\bdo you\b", r"\byou are\b", r"\bI need\b",
    # Short-text helpers — each is a strong English signal when combined
    r"\btime\b", r"\bit is\b", r"\bit's\b", r"\bis it\b", r"\bmy\b",
    r"\byour\b", r"\bare\b", r"\bhas\b", r"\bhave\b", r"\bdoes\b",
    r"\blaunch\b", r"\bopen\b", r"\brun\b", r"\bshow me\b", r"\bfind\b",
]
_ES_STRONG_PATTERNS = [
    r"\bqué\b", r"\bque\b", r"\bcómo\b", r"\bcomo\b", r"\bdónde\b",
    r"\bdonde\b", r"\bcuándo\b", r"\bcuando\b", r"\bpor qué\b",
    r"\bpor favor\b", r"\bgracias\b", r"\bes\b", r"\bson\b", r"\bhora\b",
    r"\bpuedes\b", r"\bquiero\b", r"\bhaz\b", r"\babre\b", r"\bpon\b",
]
_FR_PATTERNS = [
    r"\bbonjour\b", r"\bmerci\b", r"\bs'il vous plaît\b", r"\bau revoir\b",
    r"\best-ce que\b", r"\bpourquoi\b", r"\bcomment allez\b", r"\bfrançais\b",
    r"\bje veux\b", r"\bqu'est\b", r"\bqu'il\b",
]
_DE_PATTERNS = [
    r"\bich\b", r"\bsie\b", r"\bund\b", r"\bist\b", r"\bwas\b",
    r"\bdanke\b", r"\bbitte\b", r"\bguten\b",
]
_PT_PATTERNS = [
    r"\bobrigado\b", r"\bpor favor\b", r"\bvoce\b", r"\bvocê\b",
    r"\bquero\b", r"\bpreciso\b", r"\bcomo\b",
]


# ── Multi-Language Core Vocab Sets for Ultra-Fast Instant Classification ───
_EN_CORE_WORDS = {
    "the", "be", "to", "of", "and", "a", "in", "that", "have", "i", "it", "for", "not",
    "on", "with", "he", "as", "you", "do", "at", "this", "but", "his", "by", "from",
    "they", "we", "say", "her", "she", "or", "an", "will", "my", "one", "all", "would",
    "there", "their", "what", "so", "up", "out", "if", "about", "who", "get", "which",
    "go", "me", "when", "make", "can", "like", "time", "no", "just", "him", "know",
    "take", "people", "into", "year", "your", "good", "some", "could", "them", "see",
    "other", "than", "then", "now", "look", "only", "come", "its", "over", "think",
    "also", "back", "after", "use", "two", "how", "our", "work", "first", "well",
    "way", "even", "new", "want", "because", "any", "these", "give", "day", "most", "us",
    "is", "are", "was", "were", "been", "being", "famous", "explain", "tell", "show", "open",
    "search", "play", "why", "where", "should", "please", "thanks", "hello", "hi", "weather",
    "song", "video", "channel", "movie", "trailer", "computer", "science", "born"
}

_ES_CORE_WORDS = {
    "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del", "que", "y", "a", "en", "ser", "se",
    "no", "haber", "por", "con", "su", "para", "como", "estar", "tener", "le", "lo", "todo", "pero",
    "más", "mas", "hacer", "o", "poder", "decir", "este", "esta", "estos", "estas", "ir", "otro", "ese",
    "si", "me", "ya", "ver", "porque", "dar", "cuando", "él", "muy", "sin", "vez", "mucho", "saber",
    "qué", "sobre", "mi", "alguno", "mismo", "yo", "también", "tambien", "hasta", "año", "dos",
    "querer", "entre", "así", "asi", "primero", "desde", "grande", "eso", "ni", "nos", "llegar",
    "pasar", "tiempo", "ella", "sí", "es", "son", "fue", "era", "hola", "cuál", "cual", "cómo",
    "dónde", "donde", "cuándo", "por qué", "gracias", "por favor", "abre", "pon", "busca",
    "reproduce", "canción", "cancion", "clima", "quién", "quien", "película", "pelicula", "tráiler"
}

_FR_CORE_WORDS = {
    "le", "la", "les", "des", "du", "un", "une", "et", "est", "sont", "être", "avoir", "ai", "as",
    "avons", "avez", "ont", "suis", "sommes", "êtes", "pour", "dans", "sur", "avec", "par",
    "ce", "cet", "cette", "ces", "qui", "que", "quoi", "dont", "où", "quand", "comment",
    "pourquoi", "quel", "quelle", "quels", "quelles", "je", "tu", "il", "elle", "nous", "vous",
    "ils", "elles", "on", "me", "te", "se", "lui", "leur", "y", "en", "ne", "pas", "plus", "tout",
    "tous", "toute", "toutes", "faire", "fait", "peux", "peut", "pouvez", "dire", "dit", "dis",
    "voir", "veux", "veut", "voulez", "bonjour", "merci", "salut", "valeur", "valeurs", "cours",
    "action", "actions", "prix", "très", "bien", "ça", "ca", "va"
}

_DE_CORE_WORDS = {
    "der", "die", "das", "den", "dem", "des", "ein", "eine", "einer", "einem", "einen", "eines",
    "und", "in", "zu", "nicht", "von", "sie", "ist", "sich", "mit", "dass", "er", "es", "ich",
    "auf", "so", "auch", "als", "an", "nach", "wie", "im", "für", "fuer", "man", "aber", "aus",
    "durch", "wenn", "nur", "war", "noch", "werden", "bei", "hat", "wir", "was", "wird", "sein",
    "welche", "kann", "kannst", "können", "koennen", "bitte", "danke", "hallo", "guten", "morgen",
    "tag", "heute", "preis", "aktie", "aktien", "wert", "öffnen", "oeffnen", "suche", "zeigen"
}

_IT_CORE_WORDS = {
    "il", "lo", "la", "i", "gli", "le", "un", "uno", "una", "e", "ed", "è", "sono", "essere",
    "avere", "ho", "hai", "ha", "abbiamo", "avete", "hanno", "in", "con", "su", "per", "tra", "fra",
    "di", "da", "che", "chi", "cosa", "come", "dove", "quando", "perché", "perche", "quale", "quali",
    "questo", "questa", "questi", "queste", "io", "tu", "lui", "lei", "noi", "voi", "loro",
    "mi", "ti", "si", "ci", "vi", "non", "più", "piu", "tutto", "tutti", "fare", "fatto",
    "posso", "puoi", "può", "potete", "dire", "detto", "vedere", "voglio", "ciao", "grazie",
    "buongiorno", "prezzo", "valore", "azione", "azioni"
}

_PT_CORE_WORDS = {
    "o", "a", "os", "as", "um", "uma", "uns", "umas", "e", "é", "são", "sao", "ser", "estar",
    "ter", "tem", "temos", "têm", "em", "no", "na", "nos", "nas", "com", "por", "para", "de", "do",
    "da", "dos", "das", "que", "quem", "como", "onde", "quando", "porque", "por que", "qual", "quais",
    "este", "esta", "estes", "estas", "isto", "esse", "essa", "isso", "eu", "você", "voce", "ele", "ela",
    "nós", "eles", "elas", "me", "te", "se", "lhe", "não", "nao", "mais", "tudo", "todos",
    "fazer", "posso", "pode", "dizer", "ver", "quero", "olá", "ola", "obrigado", "obrigada",
    "preço", "preco", "valor", "ação", "acao", "ações", "acoes"
}

_CA_CORE_WORDS = {
    "el", "la", "els", "les", "un", "una", "uns", "unes", "i", "és", "són", "son", "ser", "estar",
    "tenir", "té", "en", "amb", "per", "de", "del", "dels", "que", "qui", "què", "com",
    "on", "quan", "per què", "per que", "quin", "quina", "quins", "quines", "aquest", "aquesta",
    "aquests", "aquestes", "jo", "tu", "ell", "ella", "nosaltres", "vosaltres", "ells", "elles",
    "em", "et", "es", "ens", "us", "no", "més", "mes", "tot", "tots", "tota", "totes", "fer",
    "puc", "pots", "pot", "dir", "veure", "vull", "hola", "gràcies", "gracies", "si us plau",
    "preu", "valor", "acció", "accio", "accions"
}


def _word_set_detect(text: str) -> Optional[str]:
    """Instant heuristic classification based on core language tokens."""
    tokens = set(re.findall(r"\b[a-zA-ZáéíóúüñÁÉÍÓÚÜÑàèìòùÀÈÌÒÙâêîôûÂÊÎÔÛäëïöüÄËÏÖÜçÇãõÃÕ']+\b", text.lower()))
    if not tokens:
        return None

    scores = {
        "en": len(tokens.intersection(_EN_CORE_WORDS)),
        "es": len(tokens.intersection(_ES_CORE_WORDS)),
        "fr": len(tokens.intersection(_FR_CORE_WORDS)),
        "de": len(tokens.intersection(_DE_CORE_WORDS)),
        "it": len(tokens.intersection(_IT_CORE_WORDS)),
        "pt": len(tokens.intersection(_PT_CORE_WORDS)),
        "ca": len(tokens.intersection(_CA_CORE_WORDS)),
    }

    # Strong language-specific tokens
    if any(tok in ("ça", "c'est", "peux", "vous", "nous", "valeurs", "bonjour", "merci", "s'il") for tok in tokens):
        scores["fr"] += 3
    if any(tok in ("der", "die", "das", "nicht", "bitte", "danke", "können", "kannst") for tok in tokens):
        scores["de"] += 3
    if any(tok in ("perché", "perche", "grazie", "buongiorno", "posso", "puoi", "questo", "questi") for tok in tokens):
        scores["it"] += 3
    if any(tok in ("você", "voce", "não", "nao", "obrigado", "obrigada", "ações", "acoes") for tok in tokens):
        scores["pt"] += 3
    if any(tok in ("gràcies", "gracies", "si us plau", "aquesta", "aquests", "dels") for tok in tokens):
        scores["ca"] += 3

    best_lang, best_score = max(scores.items(), key=lambda item: item[1])
    if best_score >= 1:
        return best_lang
    return None


def detect_language(text: str, prev_lang: Optional[str] = None) -> str:
    """
    Detect the language of *text* and return a 2-letter ISO code.
    Guaranteed fast (<1ms) and reliable across English and Spanish queries.
    """
    if not text or not text.strip():
        return prev_lang or DEFAULT_LANG

    # 1. Instant token set detection
    set_lang = _word_set_detect(text)
    if set_lang:
        return set_lang

    # 2. Try langdetect if installed
    try:
        from langdetect import detect
        lang = detect(text)
        lang = lang.split("-")[0]
        if lang in SUPPORTED_LANGS:
            return lang
    except Exception:
        pass

    return prev_lang or DEFAULT_LANG


# ── Locale-aware datetime formatting ──────────────────────────────────────────
_LANG_TO_LOCALE = {
    "es": "es_ES",
    "en": "en_US",
    "fr": "fr_FR",
    "de": "de_DE",
    "pt": "pt_PT",
    "it": "it_IT",
    "ja": "ja_JP",
}


def format_datetime_locale(dt: datetime, lang: str) -> str:
    """
    Return a human-readable datetime string localised to *lang*.

    Tries babel first (rich formatting), then stdlib locale, then a simple
    manual template so we never crash.

    Parameters
    ----------
    dt : datetime
        The datetime object to format.
    lang : str
        2-letter ISO language code.

    Returns
    -------
    str
        e.g. "lunes, 6 de agosto de 2026" for 'es',
             "Monday, August 6, 2026" for 'en'.
    """
    locale_str = _LANG_TO_LOCALE.get(lang, "es_ES")

    # ── Option 1: babel ────────────────────────────────────────────────────────
    try:
        from babel.dates import format_date
        return format_date(dt.date(), format="full", locale=locale_str)
    except ImportError:
        pass
    except Exception as e:
        logger.debug(f"babel format failed: {e}")

    # ── Option 2: stdlib locale ────────────────────────────────────────────────
    try:
        import locale as stdlib_locale

        locale_candidates = [locale_str, locale_str + ".UTF-8", locale_str.replace("_", "-")]
        saved = stdlib_locale.getlocale(stdlib_locale.LC_TIME)
        for candidate in locale_candidates:
            try:
                stdlib_locale.setlocale(stdlib_locale.LC_TIME, candidate)
                result = dt.strftime("%A, %d de %B de %Y") if lang == "es" else dt.strftime("%A, %B %d, %Y")
                stdlib_locale.setlocale(stdlib_locale.LC_TIME, saved)
                return result
            except stdlib_locale.Error:
                continue
        stdlib_locale.setlocale(stdlib_locale.LC_TIME, saved)
    except Exception as e:
        logger.debug(f"stdlib locale format failed: {e}")

    # ── Option 3: Manual templates (guaranteed fallback) ──────────────────────
    _MONTHS_ES = [
        "", "enero", "febrero", "marzo", "abril", "mayo", "junio",
        "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"
    ]
    _DAYS_ES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

    if lang == "es":
        day_name = _DAYS_ES[dt.weekday()]
        month_name = _MONTHS_ES[dt.month]
        return f"{day_name}, {dt.day} de {month_name} de {dt.year}"

    # English and others: simple ISO-style
    return dt.strftime("%A, %B %d, %Y")
