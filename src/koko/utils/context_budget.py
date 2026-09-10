"""
koko.utils.context_budget
==========================
Token-budget manager para el enriched_text del orquestador.
Prioriza y trunca segmentos de contexto por orden de importancia cuando
el total supera el budget configurado, evitando superar context windows.
"""

from dataclasses import dataclass, field
from typing import Optional
import logging

logger = logging.getLogger(__name__)

# Aproximación: 1 token ≈ 4 caracteres (conservador para español)
_CHARS_PER_TOKEN = 4

# Budget por defecto: 6000 tokens → ~24000 chars
DEFAULT_TOKEN_BUDGET = 6000

# Límites por segmento en tokens
SEGMENT_LIMITS = {
    "query":        None,   # Sin límite (siempre se preserva íntegro)
    "clipboard":    2000,
    "system":       1500,
    "profile":       500,
    "web_search":   1500,
    "history":      1000,
    "core_memory":   500,
}

# Orden de prioridad para truncado (se truncan los últimos primero)
PRIORITY_ORDER = ["query", "clipboard", "system", "profile", "web_search", "history", "core_memory"]


@dataclass
class ContextSegment:
    name: str           # Nombre del segmento (debe coincidir con SEGMENT_LIMITS)
    content: str        # Texto del segmento
    label: str = ""     # Etiqueta opcional para el output (e.g. "[CONTEXTO WEB]")
    required: bool = False  # Si True, nunca se trunca (solo para 'query')


def _estimate_tokens(text: str) -> int:
    """Estima tokens de un texto por conteo de caracteres."""
    return max(1, len(text) // _CHARS_PER_TOKEN)


def _truncate_to_tokens(text: str, max_tokens: int, ellipsis: str = "\n[...contexto truncado por límite de tokens...]") -> str:
    """Trunca texto al límite de tokens dado, restando el elipsis para no exceder max_tokens."""
    max_chars = max_tokens * _CHARS_PER_TOKEN
    if len(text) <= max_chars:
        return text
    cut_chars = max(0, max_chars - len(ellipsis))
    return text[:cut_chars] + ellipsis


def build_enriched_text(
    segments: list[ContextSegment],
    token_budget: int = DEFAULT_TOKEN_BUDGET,
) -> str:
    """
    Construye el enriched_text final a partir de una lista de segmentos priorizados.
    
    1. Aplica límites individuales por segmento (SEGMENT_LIMITS).
    2. Si el total supera token_budget, trunca los segmentos de menor prioridad.
    3. Devuelve el texto ensamblado con etiquetas.
    
    Args:
        segments: Lista de ContextSegment en orden de prioridad deseada.
        token_budget: Budget total en tokens.
    
    Returns:
        str: Texto enriched listo para inyectar al LLM.
    """
    # 1. Aplicar límites individuales
    processed: list[tuple[ContextSegment, str]] = []
    for seg in segments:
        if not seg.content or not seg.content.strip():
            continue
        limit = SEGMENT_LIMITS.get(seg.name)
        if limit is not None and not seg.required:
            text = _truncate_to_tokens(seg.content.strip(), limit)
        else:
            text = seg.content.strip()
        processed.append((seg, text))

    # 2. Poda inteligente en dos fases si supera budget
    name_to_idx = {seg.name: i for i, (seg, _) in enumerate(processed)}
    
    # Fase 1: Recortar excesos de segmentos grandes respetando una reserva mínima
    # (evita que un portapapeles o búsqueda masiva devore a los segmentos cortos)
    for pname in reversed(PRIORITY_ORDER):
        current_total = sum(_estimate_tokens(t) for _, t in processed if t)
        over_budget = current_total - token_budget
        if over_budget <= 0:
            break
        idx = name_to_idx.get(pname)
        if idx is None:
            continue
        seg, text = processed[idx]
        if seg.required or not text:
            continue
        seg_tokens = _estimate_tokens(text)
        min_reserve = min(seg_tokens, 50)
        reductible = seg_tokens - min_reserve
        if reductible > 0:
            trim = min(reductible, over_budget)
            target = seg_tokens - trim
            processed[idx] = (seg, _truncate_to_tokens(text, target))

    # Fase 2: Si AÚN supera el budget tras recortar excesos, eliminar desde menor prioridad
    for pname in reversed(PRIORITY_ORDER):
        current_total = sum(_estimate_tokens(t) for _, t in processed if t)
        over_budget = current_total - token_budget
        if over_budget <= 0:
            break
        idx = name_to_idx.get(pname)
        if idx is None:
            continue
        seg, text = processed[idx]
        if seg.required or not text:
            continue
        seg_tokens = _estimate_tokens(text)
        if seg_tokens <= over_budget:
            processed[idx] = (seg, "")
        else:
            processed[idx] = (seg, _truncate_to_tokens(text, max(seg_tokens - over_budget, 10)))
            break


    # 3. Ensamblar
    parts: list[str] = []
    for seg, text in processed:
        if not text:
            continue
        if seg.label:
            parts.append(f"{seg.label}\n{text}")
        else:
            parts.append(text)

    total_final = sum(_estimate_tokens(p) for p in parts)
    logger.debug(f"[ContextBudget] Final enriched_text: {total_final} tokens / {token_budget} budget")
    return "\n\n".join(parts)
