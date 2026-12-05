"""
koko.tools.web_research
=======================
Python adaptation of KokoPortfolio's SearchBalancer.js.

Provider stack (in priority order):
  1. Serper.dev   — requires SERPER_API_KEY — full Google results + specialised types
  2. DuckDuckGo Lite — free, scraping — web search only
  3. SearXNG      — free, public instances — web + categories

Search types supported by Serper: search, news, images, videos, places, shopping, scholar
DDG/SearXNG: web only.

In-memory cache: TTL 5 minutes (identical to KokoPortfolio).

Public API
----------
WebResearchTool (BaseTool) — intent name "web_research"
    execute(params) where params = {"query": str, "type": str = "search"}
    returns ToolResult with result_text = formatted search context for LLM injection.

Standalone helper
-----------------
needs_search(text) -> bool
search(query, search_type) -> dict
format_as_context(result) -> str
"""

import json
import logging
import os
import re
import time
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

from koko.tools.base import BaseTool, ToolResult
from koko.providers.models import models

logger = logging.getLogger(__name__)

# ── Realtime / recency signals (adapted from KokoPortfolio INTENT_PATTERNS) ───
_RECENCY_PATTERNS = [
    # General time anchors
    re.compile(r"\b(hoy|today|ahora|now|esta semana|this week|ayer|yesterday|reciente|recent)\b", re.I),
    re.compile(r"\b(últimas noticias|latest news|breaking|actualidad|última hora|novedades)\b", re.I),
    re.compile(r"\b(202[4-9]|2030)\b"),
    # Tech / Software / AI releases & specs
    re.compile(r"\b(lanzamiento|launch|release|versión|version|actualización|update|beta|patch|parche|keynote|event|evento|especificaciones|specs|benchmark|modelo de IA|ai model)\b", re.I),
    # Business / Markets / Crypto / Stock / Economy
    re.compile(r"\b(precio|price|cotización|cotizacion|bolsa|stock|cripto|crypto|bitcoin|ethereum|btc|eth|acciones|mercado|market|valor actual|earnings|ipo|ipc|inflación|inflacion)\b", re.I),
    # Entertainment / Culture / Media
    re.compile(r"\b(estreno|premiere|estrenar|fecha de salida|tráiler|trailer|temporada|season|capítulo|episodio|premios|oscar|grammy|ganador|winner|reparto|cast|álbum|album)\b", re.I),
    # Politics / World News / Law / Conflicts
    re.compile(r"\b(elecciones|elections|candidato|candidate|presidente|president|gobierno|ley|law|votación|vote|cumbre|summit|conflicto|guerra|situación en|situation in)\b", re.I),
    # Sports / Competitions / Events
    re.compile(r"\b(partido|match|score|resultado|weather|clima|liga|champions|torneo|tournament|gran premio|grand prix)\b", re.I),
    re.compile(r"\b(ficha|fichaje|fichar|signing|transfer|traspaso|contrato)\b", re.I),
    re.compile(r"\b(debut|debutará|debutara|debuta|estreno|primera vez)\b", re.I),
    re.compile(r"\b(lesión|lesionado|injured|injury|baja|sanción|sancionado)\b", re.I),
    # Future uncertain events & Status inquiries across any domain
    re.compile(r"\b(cuándo|cuando).{0,40}\b(sale|saldrá|saldra|llegará|llegara|llega|vendrá|vendra|viene|irá|ira|va|será|sera|es|ficha|debuta|marca|marcará|marcara|firma|firmará|firmara|presenta|presentará|presentara|publica|publicará|publicara)\b", re.I),
    re.compile(r"\b(próximo|proxima|próxima|siguiente).{0,25}\b(partido|fichaje|juego|temporada|evento|lanzamiento|versión|modelo|película|capítulo)\b", re.I),
    re.compile(r"\b(quién es el actual|quien es el actual|cuál es el estado de|cual es el estado de|qué pasó con|que paso con|dónde está ahora|donde esta ahora)\b", re.I),
    # Rankings, standings, status
    re.compile(r"\b(clasificación|tabla|standings|ranking|posición|posicion)\b", re.I),
]

_SEARCH_TRIGGER = re.compile(r"\b(busca|search|encuentra|google|investiga|dime|qué es|who is|what is|cuál es|cual es)\b", re.I)

_INTENT_PATTERNS: Dict[str, List[re.Pattern]] = {
    "images":   [re.compile(r"\b(imagen|imágenes|images|pictures|photos|fotos|pics)\b", re.I)],
    "videos":   [re.compile(r"\b(video|vídeos|youtube|clip|trailer|watch)\b", re.I)],
    "news":     [re.compile(r"\b(noticia|noticias|news|actualidad|última hora|breaking)\b", re.I)],
    "shopping": [re.compile(r"\b(comprar|precio|buy|price|cost|costo|barato|oferta|amazon)\b", re.I)],
    "places":   [re.compile(r"\b(lugar|sitio|restaurante|hotel|cafetería|bar|dónde está|near me)\b", re.I)],
    "scholar":  [re.compile(r"\b(paper|artículo científico|tesis|thesis|study|estudio|investigación|scholar)\b", re.I)],
}

# SearXNG public instances (rotated randomly)
_SEARXNG_INSTANCES = [
    "https://searx.be",
    "https://search.sapti.me",
    "https://searx.tiekoetter.com",
]

_CACHE: Dict[str, Dict] = {}   # key → {result, expires_at}
_CACHE_TTL = 5 * 60            # 5 minutes


# ── Helpers ────────────────────────────────────────────────────────────────────
def _clean_html(text: str) -> str:
    if not text:
        return ""
    return re.sub(r"<[^>]+>", "", text).replace("\n", " ").strip()


def needs_search(text: str) -> bool:
    """Return True if the query should be enriched with web results (fast regex, 0ms)."""
    # Skip if user is explicitly asking to CREATE a diagram/chart
    if re.search(r"\b(hazme|crea|genera|dibuja|haz)\s+(un|una|el|la)?\s*(diagrama|organigrama|flowchart|esquema)\b", text, re.I):
        return False
    for pattern in _RECENCY_PATTERNS:
        if pattern.search(text):
            return True
    if _SEARCH_TRIGGER.search(text):
        return True
    # Detected specialised type always triggers search
    return _detect_search_type(text) != "search"


def needs_search_llm(
    text: str,
    groq_api_key: Optional[str] = None,
    gemini_api_key: Optional[str] = None,
    anthropic_api_key: Optional[str] = None,
) -> bool:
    """
    LLM-based fallback classifier: asks an LLM whether the query requires
    real-time web data to answer correctly across ANY domain (tech, business,
    entertainment, politics, science, sports, current events).

    Provider chain: Groq llama-3.1-8b-instant → Gemini 2.0 Flash → Claude Haiku.
    Fires ONLY when needs_search() returns False, so it adds ~0ms latency to
    system commands. Returns True if the LLM says 'yes', False on any error.
    """
    import json as _json
    import urllib.request as _req

    # Short-circuit: very short queries are almost certainly system commands
    if len(text.split()) < 4:
        return False

    _groq_key = groq_api_key or os.getenv("GROQ_API_KEY", "")
    _gemini_key = gemini_api_key or os.getenv("GEMINI_API_KEY", "")
    _anthropic_key = anthropic_api_key or os.getenv("ANTHROPIC_API_KEY", "")

    system_msg = (
        "You are a domain-agnostic binary classifier. Your ONLY job is to decide whether a user query "
        "requires real-time, recent, or up-to-date web data to answer accurately. "
        "Examples that DO need web data (across any domain): "
        "- Tech/AI: software updates, release dates, benchmarks, new model launches. "
        "- Business/Finance: stock prices, crypto values, market trends, company earnings. "
        "- Entertainment: movie/series release dates, premieres, award winners, cast news. "
        "- Politics/World: elections, current leaders, government policies, ongoing events. "
        "- Sports: match scores, player transfers, debuts, standings, injury updates. "
        "- General: current weather, status of real-world entities, recent events, breaking news. "
        "Examples that do NOT need web data: "
        "- Math problems, static definitions, historical facts before 2020, standard coding syntax, general advice. "
        "Reply with exactly one word: 'yes' or 'no'."
    )

    def _parse_answer(raw: str) -> bool:
        clean = raw.strip().lower()
        return clean.startswith("yes") or clean == "sí" or clean == "si"

    # ── 1. Claude Haiku (fastest, high accuracy) ───────────────────────────
    if _anthropic_key and _anthropic_key.startswith("sk-ant-"):
        try:
            import anthropic as _anthropic
            client = _anthropic.Anthropic(api_key=_anthropic_key)
            res = client.messages.create(
                model=models().anthropic_fast,
                max_tokens=5,
                system=system_msg,
                messages=[{"role": "user", "content": text}],
                timeout=3.0,
            )
            answer = res.content[0].text if res.content else ""
            result = _parse_answer(answer)
            logger.info(f"needs_search_llm [Claude] '{text[:40]}' → {answer!r} → {result}")
            return result
        except Exception as e:
            logger.debug(f"needs_search_llm Claude failed: {e}")

    # ── 2. Groq (Fast LPU) ──────────────────────────────────────────────────
    if _groq_key and _groq_key.startswith("gsk_"):
        try:
            payload = _json.dumps({
                "model": "openai/gpt-oss-20b",
                "messages": [
                    {"role": "system", "content": system_msg},
                    {"role": "user", "content": text}
                ],
                "max_tokens": 5,
                "temperature": 0.0,
            }).encode()
            req = _req.Request(
                "https://api.groq.com/openai/v1/chat/completions",
                data=payload,
                headers={"Authorization": f"Bearer {_groq_key}", "Content-Type": "application/json"},
                method="POST",
            )
            with _req.urlopen(req, timeout=3) as resp:
                data = _json.loads(resp.read().decode())
            answer = data["choices"][0]["message"]["content"]
            result = _parse_answer(answer)
            logger.info(f"needs_search_llm [Groq] '{text[:40]}' → {answer!r} → {result}")
            return result
        except Exception as e:
            logger.debug(f"needs_search_llm Groq failed: {e}")

    # ── 3. Gemini 3.5 Flash Lite ─────────────────────────────────────────────
    if _gemini_key:
        try:
            payload = _json.dumps({
                "model": models().gemini_research,
                "messages": [
                    {"role": "system", "content": system_msg},
                    {"role": "user", "content": text}
                ],
                "max_tokens": 5,
                "temperature": 0.0,
            }).encode()
            req = _req.Request(
                f"https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                data=payload,
                headers={"Authorization": f"Bearer {_gemini_key}", "Content-Type": "application/json"},
                method="POST",
            )
            with _req.urlopen(req, timeout=3.5) as resp:
                data = _json.loads(resp.read().decode())
            answer = data["choices"][0]["message"]["content"]
            result = _parse_answer(answer)
            logger.info(f"needs_search_llm [Gemini] '{text[:40]}' → {answer!r} → {result}")
            return result
        except Exception as e:
            logger.debug(f"needs_search_llm Gemini failed: {e}")

    logger.debug("needs_search_llm: all providers failed, defaulting False")
    return False


def _detect_search_type(text: str) -> str:
    for stype, patterns in _INTENT_PATTERNS.items():
        for pattern in patterns:
            if pattern.search(text):
                return stype
    return "search"


# ── Provider implementations ───────────────────────────────────────────────────
def _search_serper(query: str, max_results: int, search_type: str, api_key: str) -> List[Dict]:
    endpoint = search_type  # Serper endpoints match type names
    payload = json.dumps({"q": query, "num": max_results, "gl": "es", "hl": "es"}).encode()
    req = urllib.request.Request(
        f"https://google.serper.dev/{endpoint}",
        data=payload,
        headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
        method="POST"
    )
    with urllib.request.urlopen(req, timeout=8) as resp:
        data = json.loads(resp.read().decode())

    results: List[Dict] = []

    if search_type == "images" and "images" in data:
        return [{"title": i["title"], "snippet": f"Fuente: {i.get('source','')}", "url": i["link"], "source": "Serper Images"} for i in data["images"]]
    if search_type == "videos" and "videos" in data:
        return [{"title": v["title"], "snippet": f"Canal: {v.get('channel','')} | {v.get('date','')}", "url": v["link"], "source": "Serper Videos"} for v in data["videos"]]
    if search_type == "news" and "news" in data:
        return [{"title": n["title"], "snippet": f"{n.get('date','')} — {n.get('source','')}: {n.get('snippet','')}", "url": n["link"], "source": "Serper News"} for n in data["news"]]
    if search_type == "shopping" and "shopping" in data:
        return [{"title": p["title"], "snippet": f"Precio: {p.get('price','')} | {p.get('source','')}", "url": p["link"], "source": "Serper Shopping"} for p in data["shopping"]]
    if search_type == "places" and "places" in data:
        return [{"title": p["title"], "snippet": f"📍 {p.get('address','')} | ⭐ {p.get('rating','')} ({p.get('ratingCount','')} reseñas)", "url": f"https://maps.google.com/?cid={p.get('cid','')}", "source": "Serper Places"} for p in data["places"]]
    if search_type == "scholar" and "organic" in data:
        return [{"title": o["title"], "snippet": o.get("snippet",""), "url": o["link"], "source": "Serper Scholar"} for o in data["organic"]]

    # Web search (default)
    if "knowledgeGraph" in data:
        kg = data["knowledgeGraph"]
        results.append({"title": kg.get("title",""), "snippet": kg.get("description",""), "url": kg.get("website",""), "source": "Knowledge Graph"})
    for item in data.get("organic", []):
        results.append({"title": item["title"], "snippet": item.get("snippet",""), "url": item["link"], "source": "Serper Web"})

    return results[:max_results]


def _search_duckduckgo(query: str, max_results: int) -> List[Dict]:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
    }
    # Primary DDG: HTML endpoint (GET)
    try:
        url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote(query)}"
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=6) as resp:
            html = resp.read().decode("utf-8", errors="replace")
            snippets = re.findall(r'<a[^>]+class=[\'"]result__snippet[\'"][^>]*>(.*?)</a>', html, re.S)
            titles = re.findall(r'<a[^>]+class=[\'"]result__title[\'"][^>]*>(.*?)</a>', html, re.S)
            links = re.findall(r'<a[^>]+class=[\'"]result__url[\'"][^>]*href=[\'"]([^\'"]+)[\'"]', html, re.S)
            
            results: List[Dict] = []
            for i, snip in enumerate(snippets[:max_results]):
                t_text = _clean_html(titles[i]) if i < len(titles) else query
                u_text = links[i].strip() if i < len(links) else ""
                results.append({
                    "title": t_text,
                    "snippet": _clean_html(snip),
                    "url": u_text,
                    "source": "DuckDuckGo Web"
                })
            if results:
                return results
    except Exception as e:
        logger.debug(f"DDG HTML failed: {e}")

    # Secondary DDG: Lite endpoint (POST)
    params = urllib.parse.urlencode({"q": query, "kl": "es-es"}).encode()
    req = urllib.request.Request(
        "https://lite.duckduckgo.com/lite/",
        data=params,
        headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": headers["User-Agent"]},
        method="POST"
    )
    with urllib.request.urlopen(req, timeout=8) as resp:
        html = resp.read().decode("utf-8", errors="replace")

    results = []
    link_re = re.compile(r'<a[^>]+class=[\'"]result-link[\'"][^>]*href=[\'"]([^\'"]+)[\'"][^>]*>(.*?)</a>', re.S)
    snip_re = re.compile(r'<td[^>]+class=[\'"]result-snippet[\'"][^>]*>(.*?)</td>', re.S)

    links = link_re.findall(html)
    snips = snip_re.findall(html)

    for i, (url_val, title) in enumerate(links[:max_results]):
        snip = snips[i] if i < len(snips) else ""
        results.append({
            "title": _clean_html(title),
            "snippet": _clean_html(snip),
            "url": url_val,
            "source": "DuckDuckGo Lite"
        })
    return results


def _search_searxng(query: str, max_results: int, search_type: str) -> List[Dict]:
    import random
    instance = random.choice(_SEARXNG_INSTANCES)
    cat_map = {"images": "images", "videos": "videos", "news": "news", "scholar": "science", "places": "map", "search": "general"}
    category = cat_map.get(search_type, "general")
    url = f"{instance}/search?q={urllib.parse.quote(query)}&format=json&categories={category}"
    req = urllib.request.Request(url, headers={"User-Agent": "KokoAssistant"})
    with urllib.request.urlopen(req, timeout=8) as resp:
        data = json.loads(resp.read().decode())
    return [
        {"title": r.get("title",""), "snippet": r.get("content", r.get("title","")), "url": r.get("url",""), "source": f"SearXNG ({category})"}
        for r in data.get("results", [])[:max_results]
    ]


def search(query: str, search_type: str = "search", max_results: int = 6, serper_api_key: Optional[str] = None) -> Dict:
    """
    Run a web search. Returns:
    {"success": bool, "provider": str, "type": str, "results": list, "query": str}
    """
    cache_key = f"{query.strip().lower()}::{search_type}"
    now = time.time()

    # Cache check
    if cache_key in _CACHE and _CACHE[cache_key]["expires_at"] > now:
        logger.debug(f"Cache hit: '{query}' ({search_type})")
        return _CACHE[cache_key]["result"]

    logger.info(f"Web search: '{query}' (type: {search_type})")

    # 1. Serper.dev (if key available)
    if serper_api_key:
        try:
            results = _search_serper(query, max_results, search_type, serper_api_key)
            if results:
                out = {"success": True, "provider": "serper", "type": search_type, "results": results, "query": query}
                _CACHE[cache_key] = {"result": out, "expires_at": now + _CACHE_TTL}
                return out
        except Exception as e:
            logger.warning(f"Serper failed: {e}")

    # 2. DuckDuckGo Lite (web only)
    try:
        results = _search_duckduckgo(query, max_results)
        if results:
            out = {"success": True, "provider": "duckduckgo", "type": "search", "results": results, "query": query}
            _CACHE[cache_key] = {"result": out, "expires_at": now + _CACHE_TTL}
            return out
    except Exception as e:
        logger.warning(f"DuckDuckGo failed: {e}")

    # 3. SearXNG
    try:
        results = _search_searxng(query, max_results, search_type)
        if results:
            out = {"success": True, "provider": "searxng", "type": search_type, "results": results, "query": query}
            _CACHE[cache_key] = {"result": out, "expires_at": now + _CACHE_TTL}
            return out
    except Exception as e:
        logger.warning(f"SearXNG failed: {e}")

    return {"success": False, "results": [], "query": query, "type": search_type, "provider": "none"}


def format_as_context(result: Dict) -> str:
    """Format search results as LLM-injectable context string."""
    if not result.get("success") or not result.get("results"):
        return f"[BÚSQUEDA: \"{result.get('query','')}\" — sin resultados]"

    from datetime import datetime
    now_str = datetime.now().strftime("%d/%m/%Y %H:%M")
    lines = [
        f"[RESULTADOS BÚSQUEDA WEB — {result['type'].upper()}]",
        f"Consulta: \"{result['query']}\" | Fuente: {result['provider']} | Fecha: {now_str}",
        "",
        "REGLAS: 1) Prioriza consenso entre fuentes. 2) Datos de fecha más reciente ganan. "
        "3) No inventes datos fuera de estos snippets. 4) Cita la fuente.",
        "",
    ]
    for i, r in enumerate(result["results"], 1):
        lines.append(f"{i}. [{r['source']}] {r['title']}")
        if r.get("snippet"):
            lines.append(f"   {r['snippet']}")
        if r.get("url"):
            lines.append(f"   🔗 {r['url']}")
        lines.append("")

    lines.append("[FIN RESULTADOS]")
    return "\n".join(lines)


# ── Tool wrapper ───────────────────────────────────────────────────────────────
class WebResearchTool(BaseTool):
    """
    KokoAssistant tool for explicit web searches.
    Intent name: 'web_research'
    """
    name = "web_research"
    description = "Searches the web (Serper→DDG→SearXNG) and returns enriched results."

    def __init__(
        self,
        serper_api_key: Optional[str] = None,
        gemini_api_key: Optional[str] = None,
        groq_api_key: Optional[str] = None,
        anthropic_api_key: Optional[str] = None,
    ):
        self.serper_api_key = serper_api_key or os.getenv("SERPER_API_KEY")
        self.gemini_api_key = gemini_api_key or os.getenv("GEMINI_API_KEY")
        self.groq_api_key = groq_api_key or os.getenv("GROQ_API_KEY")
        self.anthropic_api_key = anthropic_api_key or os.getenv("ANTHROPIC_API_KEY")

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        query = params.get("query", "").strip()
        search_type = params.get("type", "search")
        lang = params.get("lang", "es")

        if not query:
            return ToolResult(success=False, result_text="No se especificó una consulta de búsqueda.")

        result = search(query, search_type, serper_api_key=self.serper_api_key)
        context = format_as_context(result)

        # Synthesize via LLM if keys available for elegant spoken output
        from koko.providers.ai_router import call_base_layer
        
        wants_links = any(w in query.lower() for w in ("enlace", "enlaces", "trailer", "trailers", "tráiler", "tráilers", "link", "links", "url", "urls", "página", "pagina", "web", "fuente", "fuentes"))

        if lang == "en":
            link_inst = " If links, trailers, websites, or sources were requested, explicitly include the relevant URLs from the search results." if wants_links else " in 1 or 2 fluent sentences."
            prompt = (
                f"Based on the following web search results for the query '{query}', "
                f"answer the user's question clearly, naturally, and accurately{link_inst} "
                f"You MUST reply strictly in ENGLISH. Include the exact key facts and context "
                f"so it sounds completely natural. Do not use emojis.\n\n{context}"
            )
        else:
            link_inst = " Si se solicitan enlaces, tráilers, páginas web o fuentes, incluye explícitamente las URLs correspondientes de los resultados." if wants_links else " en 1 o 2 oraciones fluidas."
            prompt = (
                f"Basándote en los siguientes resultados de búsqueda web para la consulta '{query}', "
                f"responde a la pregunta del usuario de manera clara, natural y precisa{link_inst} "
                f"Debes responder estrictamente en ESPAÑOL. Incluye los datos exactos y el contexto clave. "
                f"No uses emojis.\n\n{context}"
            )
        
        synthesized = call_base_layer(
            prompt,
            gemini_key=self.gemini_api_key,
            groq_key=self.groq_api_key,
            anthropic_key=self.anthropic_api_key,
            lang=lang,
        )

        if synthesized and not synthesized.startswith("No pude procesar"):
            summary = synthesized
        else:
            # Fallback to snippets if LLM calls fail
            snippets = [r["snippet"] for r in result.get("results", [])[:2] if r.get("snippet")]
            if snippets:
                summary = f"Sobre '{query}': {' — '.join(snippets)}"
            else:
                summary = f"Información sobre '{query}': {context[:200]}"

        # If user explicitly requested links/trailers and none were included in summary, append top URLs from results
        if wants_links and "http" not in summary:
            top_links = []
            for r in result.get("results", [])[:3]:
                u = r.get("url")
                if u and u.startswith("http") and u not in top_links:
                    top_links.append(f"{r.get('title', 'Enlace')}: {u}")
            if top_links:
                summary = f"{summary}\n\nEnlaces y tráilers:\n" + "\n".join(top_links)

        return ToolResult(success=True, result_text=summary, data={"context": context, "raw": result})
