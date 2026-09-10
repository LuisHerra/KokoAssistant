import logging
import re
from dataclasses import dataclass, field
from typing import List, Optional

logger = logging.getLogger(__name__)


@dataclass
class SyntacticAnalysisResult:
    text: str
    is_complex: bool = False
    should_auto_ultra: bool = False
    complexity_score: float = 0.0
    reasons: List[str] = field(default_factory=list)
    has_subordinate_clauses: bool = False
    has_ambiguous_action_verbs: bool = False
    subordinate_markers: List[str] = field(default_factory=list)
    segmented_clauses: List[str] = field(default_factory=list)


class SyntacticAnalyzer:
    """
    Advanced linguistic and syntactic complexity analyzer for Spanish and multilingual voice/text queries.
    Analyzes sentence structure to distinguish simple atomic/coordinated commands from complex
    multi-layered sentences containing subordinate clauses (conditional, temporal, causal, concessive,
    final, relative), embedded dependent verbs, and contextual ambiguity.

    Used by NLU to determine when to silently route queries to Ultra Mode (Auto-Ultra)
    for holistic semantic comprehension.
    """

    # ── Subordinating Conjunctions & Nexuses ─────────────────────────────────
    SUBORDINATE_PATTERNS = [
        # Condicionales
        (r"\b(?:si|en\s+caso\s+de\s+que|a\s+no\s+ser\s+que|a\s+condici[oó]n\s+de\s+que|con\s+tal\s+de\s+que|siempre\s+que|a\s+menos\s+que|as\s+long\s+as|if|unless)\b", "conditional"),
        # Temporales
        (r"\b(?:cuando|mientras|antes\s+de\s+que|despu[eé]s\s+de\s+que|en\s+cuanto|tan\s+pronto\s+como|hasta\s+que|cada\s+vez\s+que|a\s+medida\s+que|before|after|when|while|as\s+soon\s+as|until)\b", "temporal"),
        # Causales
        (r"\b(?:porque|ya\s+que|puesto\s+que|dado\s+que|a\s+causa\s+de\s+que|debido\s+a\s+que|visto\s+que|because|since|due\s+to)\b", "causal"),
        # Finales
        (r"\b(?:para\s+que|a\s+fin\s+de\s+que|con\s+el\s+fin\s+de\s+que|con\s+el\s+objeto\s+de\s+que|in\s+order\s+to|so\s+that)\b", "final_purpose"),
        # Concesivas
        (r"\b(?:aunque|a\s+pesar\s+de\s+que|si\s+bien|por\s+m[aá]s\s+que|por\s+mucho\s+que|even\s+if|even\s+though|although)\b", "concessive"),
        # Discursivas / Explicativas complejas
        (r"\b(?:de\s+manera\s+que|de\s+modo\s+que|en\s+vez\s+de|en\s+lugar\s+de|instead\s+of)\b", "discursive_modal"),
    ]

    # Relative clauses with dependent descriptive modifiers (e.g. "el archivo que me mandó Juan", "la app donde guardamos")
    RELATIVE_CLAUSE_PATTERN = r"\b(?:el\s+cual|la\s+cual|los\s+cuales|las\s+cuales|cuyo|cuya|cuyos|cuyas|donde\s+(?:dejamos|guardamos|est[aá]|pusimos|tengo)|que\s+(?:me\s+mand[oó]|te\s+ped[ií]|est[aá]|descargu[eé]|creamos|vimos|pasaste|hablamos))\b"

    # Action verbs that risk false-positive triggers if embedded or modified
    ACTION_VERBS = r"(?:abre|abrir|abras|ábreme|ábrete|open|ejecuta|ejecutar|ejecutes|lanza|lanzar|inicia|iniciar|cierra|cerrar|pon|poner|elimina|eliminar|borra|borrar)"

    # Informational or mechanism questions containing action verbs (e.g. "¿por qué abre...", "¿cómo se abre...", "¿cuándo abre...")
    INFORMATIONAL_ACTION_QUESTION = rf"\b(?:por\s+qu[eé]|c[oó]mo\s+se|cu[aá]ndo|qui[eé]n|d[oó]nde\s+se)\s+(?:se\s+)?{ACTION_VERBS}\b"

    # Embedded action verb inside a relative/subordinate clause (e.g. "el programa que abre los pdfs", "para abrir la puerta", "si abre la ventana")
    EMBEDDED_ACTION_VERB = rf"\b(?:que|donde|para|sin|al|si|cuando|mientras|antes\s+de|despu[eé]s\s+de)\s+(?:se\s+)?{ACTION_VERBS}\b"

    # Action verb followed by complex subordinate phrase rather than simple noun
    # e.g., "abre lo que me mandaste", "abre el archivo que tiene las notas de la reunión de ayer"
    COMPLEX_OBJECT_ACTION_VERB = rf"\b{ACTION_VERBS}\s+(?:(?:el|la|los|las|un|una)\s+(?:archivo|documento|carpeta|directorio|repo|repositorio|programa|app|enlace|texto|mensaje|cosa|dato|foto|video|imagen|contenido)s?\s+)?(?:que|donde|lo\s+que|aquel|aquella|el\s+que|la\s+que)\b"

    # ── Contextual / Anaphoric / Session Reference Patterns ─────────────────
    SESSION_CONTEXT_PATTERNS = [
        # Posesivos anafóricos y deícticos ("sus estadísticas", "su edad", "su rendimiento", "su valor", etc.)
        (r"\b(?:sus?|suy[oa]s?)\s+(?:estad[ií]sticas?|datos?|edad|rendimiento|informaci[oó]n|opini[oó]n|puntuaci[oó]n|nota|valor|precio|historial|goles|canciones|trabajo|perfil|carrera|biograf[ií]a|resumen)\b", "possessive_anaphora"),
        # Pronombres y complementos preposicionales deícticos sin sujeto explícito
        (r"\b(?:de\s+(?:[eé]l|ella|ell[oa]s)|del\s+mismo|de\s+la\s+misma|de\s+ambos|sobre\s+(?:[eé]l|ella|ell[oa]s|eso|esto))\b", "pronoun_reference"),
        # Ordinales y selectores contextuales referidos a turnos previos
        (r"\b(?:el|la|lo|los|las)\s+(?:anterior|primero|segundo|tercero|[uú]ltimo|mencionado|de\s+antes)\b", "ordinal_context_reference"),
        # Referencias explícitas al discurso o sesión
        (r"\b(?:como\s+(?:dijiste|hablamos|mencionaste|vimos|pusiste)|en\s+base\s+a\s+lo\s+anterior|seg[uú]n\s+lo\s+dicho|recuerdas\s+que|lo\s+que\s+te\s+ped[ií]|lo\s+que\s+te\s+dije)\b", "explicit_session_reference"),
        # Continuaciones elípticas con conjunción inicial (ej: "y dale una puntuación...", "¿y qué opinas?", "y ponlo...")
        (r"^\s*(?:y|pero|adem[aá]s|entonces)\s+(?:dale|ponle|haz|dime|cu[eé]ntame|explica|qu[eé]|por\s+qu[eé]|cu[aá]l|d[oó]nde|c[oó]mo|qui[eé]n)\b", "elliptical_continuation"),
        # Verbos enclíticos huérfanos sin sustantivo explícito (ej: "resúmelo", "mándaselo", "ábrelo", "guárdalo", "bórralo")
        (r"^\s*(?:res[uú]me|m[aá]nda|env[ií]a|gu[aá]rda|b[oó]rra|elim[ií]na|expl[ií]ca|haz|trad[uú]ce|pon)l[oa]s?(?:me|te|le|se)?\s*$", "enclitic_orphan_verb"),
    ]

    def __init__(self, length_threshold_words: int = 14, length_threshold_chars: int = 80):
        self.length_threshold_words = length_threshold_words
        self.length_threshold_chars = length_threshold_chars

    def analyze(self, text: str, has_session_history: bool = False) -> SyntacticAnalysisResult:

        """
        Analyzes the given text query and returns structural complexity metrics.
        """
        if not text or not text.strip():
            return SyntacticAnalysisResult(text=text)

        clean_text = text.strip()
        words = clean_text.split()
        word_count = len(words)
        char_count = len(clean_text)

        reasons: List[str] = []
        subordinate_markers: List[str] = []
        score = 0.0

        # 1. Informational Questions about Action Verbs (e.g. "¿Por qué abre Chrome al inicio?")
        if re.search(self.INFORMATIONAL_ACTION_QUESTION, clean_text, re.I):
            reasons.append("informational_question_on_action_verb")
            score += 0.60

        # 2. Embedded Action Verb (e.g. "el proceso que abre el puerto", "si abre el archivo")
        if re.search(self.EMBEDDED_ACTION_VERB, clean_text, re.I):
            reasons.append("embedded_action_verb_in_subordinate")
            score += 0.50

        # 3. Action Verb with Complex / Relative Target (e.g. "abre lo que me mandó Juan", "abre el archivo que descargué hoy")
        if re.search(self.COMPLEX_OBJECT_ACTION_VERB, clean_text, re.I):
            reasons.append("action_verb_with_relative_clause_target")
            score += 0.55

        # 4. Subordinate Clause Markers (Condicionales, Temporales, Causales, etc.)
        for pattern, marker_type in self.SUBORDINATE_PATTERNS:
            found = re.findall(pattern, clean_text, re.I)
            if found:
                subordinate_markers.append(marker_type)
                reasons.append(f"subordinate_clause_{marker_type}")
                score += 0.35 * len(found)

        # 5. Relative Clause Patterns
        if re.search(self.RELATIVE_CLAUSE_PATTERN, clean_text, re.I):
            reasons.append("relative_clause_with_dependent_modifier")
            score += 0.40

        # 6. Sentence Length & Clause Density
        if word_count >= self.length_threshold_words or char_count >= self.length_threshold_chars:
            reasons.append(f"query_length_exceeded (words={word_count}, chars={char_count})")
            score += 0.50

        # 7. Multiple Verb Structures / Compound Mixed Modalities
        # e.g., "revisa mi correo y si hay algo importante abre el navegador y búscalo"
        verb_matches = len(re.findall(self.ACTION_VERBS, clean_text, re.I))
        if verb_matches >= 2 and len(subordinate_markers) > 0:
            reasons.append("mixed_modalities_subordinate_and_multiple_actions")
            score += 0.40

        # 8. Contextual / Anaphoric References & Session Continuations
        has_context_ref = False
        for pattern, marker_type in self.SESSION_CONTEXT_PATTERNS:
            if re.search(pattern, clean_text, re.I):
                has_context_ref = True
                reasons.append(f"contextual_reference_{marker_type}")
                score += 0.50

        has_subordinate = len(subordinate_markers) > 0 or "relative_clause_with_dependent_modifier" in reasons
        has_ambiguous_verbs = any(r in reasons for r in [
            "informational_question_on_action_verb",
            "embedded_action_verb_in_subordinate",
            "action_verb_with_relative_clause_target"
        ])

        is_complex = (
            score >= 0.45
            or has_ambiguous_verbs
            or has_context_ref
            or (has_subordinate and word_count >= 8)
            or word_count >= self.length_threshold_words
            or char_count >= self.length_threshold_chars
        )
        should_auto_ultra = is_complex

        result = SyntacticAnalysisResult(
            text=clean_text,
            is_complex=is_complex,
            should_auto_ultra=should_auto_ultra,
            complexity_score=min(1.0, round(score, 2)),
            reasons=reasons,
            has_subordinate_clauses=has_subordinate,
            has_ambiguous_action_verbs=has_ambiguous_verbs,
            subordinate_markers=subordinate_markers,
            segmented_clauses=[clean_text] if is_complex else []
        )


        if should_auto_ultra:
            logger.info(
                f"[SyntacticAnalyzer] Complex structure detected (score={result.complexity_score}, reasons={result.reasons}): '{clean_text[:60]}...'"
            )

        return result
