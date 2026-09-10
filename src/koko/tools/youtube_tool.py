"""
koko.tools.youtube_tool
=======================
Tool for controlling YouTube actions:
- 100% Free, Native YouTube search, official video ranking, and direct URL playback.
- Filters out clickbait, fan-made concepts, and theory videos when official trailers/videos are requested.
- Opening specific YouTube channels (e.g. "abre el canal de youtube de Folagor", "canal de Ibai").
- Playing latest or specific videos directly (e.g. "reproduce el ultimo video de Folagor", "trailers de spiderman").
"""

import json
import logging
import os
import re
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

from koko.tools.base import BaseTool, ToolResult
from koko.tools.system_tool import _open_in_chrome_or_browser

logger = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

TRUSTED_STUDIOS = [
    "marvel", "sony pictures", "warner bros", "universal pictures", "disney",
    "paramount", "20th century", "netflix", "hbo", "ign", "sensacine",
    "movieclips", "rotten tomatoes", "filmselect", "eone", "lionsgate",
    "playstation", "xbox", "nintendo", "rockstar games", "ubisoft", "ea",
    "one media", "trailers in spanish", "trailers tc", "kinocheck"
]

CLICKBAIT_TERMS = [
    "concept", "fan made", "fan-made", "teoría", "teoria", "explicación", "explicacion",
    "análisis", "analisis", "reacción", "reaccion", "curiosidades", "lo que no viste",
    "easter eggs", "resumen", "parodia", "fake", "review", "crítica", "critica",
    "final explicado", "todo lo que sabemos", "noticias de hoy", "que significa",
    "opinión", "opinion", "recap", "secretos", "detalles ocultos"
]


class YouTubeTool(BaseTool):
    """
    KokoAssistant tool for YouTube channel navigation, search, and video playback.
    Intent name: 'youtube_control'
    """
    name = "youtube_control"
    description = "Searches YouTube, opens creator channels, and directly plays official videos natively."

    def __init__(self, serper_api_key: Optional[str] = None):
        self.serper_api_key = serper_api_key or os.getenv("SERPER_API_KEY")

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        action = params.get("action", "play_video").lower().strip()
        query = params.get("query", "").strip()
        channel = params.get("channel", "").strip()
        lang = params.get("lang", "es")

        # Clean filler words
        target = channel or query
        target_clean = re.sub(
            r'^(?:el\s+canal\s+de\s+youtube\s+de|canal\s+de\s+youtube\s+de|el\s+canal\s+de|canal\s+de|el\s+ultimo\s+video\s+de|el\s+último\s+video\s+de|ultimo\s+video\s+de|último\s+video\s+de|en\s+youtube|de\s+youtube|en\s+yt|de\s+yt|video\s+de|canal\s+de|youtube|yt)\s+',
            '',
            target,
            flags=re.IGNORECASE
        ).strip() or target

        # ── 1. ACTION: OPEN CHANNEL ────────────────────────────────────────────
        if action in ("open_channel", "channel") or (channel and action != "play_video"):
            creator = target_clean or channel or query
            if not creator:
                msg = "No se especificó el nombre del canal de YouTube." if lang != "en" else "No YouTube channel specified."
                return ToolResult(success=False, result_text=msg)

            # Native scrape + fallback
            channel_info = self._find_channel_native(creator)
            channel_url = channel_info.get("url") if channel_info else None

            if not channel_url:
                encoded = urllib.parse.quote(f"{creator} channel")
                channel_url = f"https://www.youtube.com/results?search_query={encoded}"

            channel_title = (channel_info.get("title") if channel_info else None) or creator
            logger.info(f"[YouTubeTool] Opening channel for '{creator}' -> {channel_url}")
            _open_in_chrome_or_browser(channel_url)

            msg = (f"Abriendo el canal de YouTube de '{channel_title}'."
                   if lang != "en" else f"Opening '{channel_title}' YouTube channel.")
            return ToolResult(success=True, result_text=msg, data={"url": channel_url, "creator": channel_title})

        # ── 2. ACTION: PLAY VIDEO / TRAILERS / LATEST ──────────────────────────
        else:
            search_term = target_clean or query or channel
            is_latest = (
                params.get("latest", False)
                or "ultimo" in query.lower()
                or "último" in query.lower()
                or action in ("latest_video", "play_latest")
            )
            is_trailer = (
                params.get("trailer", False)
                or "trailer" in query.lower()
                or "tráiler" in query.lower()
                or action in ("trailer", "play_trailer")
            )

            if not search_term:
                home_url = "https://www.youtube.com"
                _open_in_chrome_or_browser(home_url)
                msg = "Abriendo YouTube." if lang != "en" else "Opening YouTube."
                return ToolResult(success=True, result_text=msg, data={"url": home_url})

            clean_low = search_term.lower()
            is_mood_music = any(w in clean_low for w in ("animar", "animarme", "levantar el animo", "levantar el ánimo", "triston", "tristón", "triste", "desanimado", "subir el animo", "subir el ánimo", "animarse", "alegrarme", "alegrarse"))
            
            if is_latest:
                video_search_query = f"{search_term} ultimo video"
            elif is_trailer and not any(w in search_term.lower() for w in ["oficial", "official"]):
                video_search_query = f"{search_term} trailer oficial"
            elif is_mood_music:
                video_search_query = "musica positiva y alegre para animarse"
            else:
                video_search_query = search_term

            # Resolve top video with official ranking & clickbait filtering
            video_info = self._find_top_video_ranked(video_search_query, is_trailer=is_trailer)

            # Check if YouTube embed extension is active
            is_embed_enabled = True
            try:
                from koko.extensions.manager import ExtensionManager
                em = ExtensionManager()
                yt_ext = em.get_extension("youtube")
                if yt_ext is not None:
                    is_embed_enabled = yt_ext.enabled
            except Exception as e:
                logger.debug(f"[YouTubeTool] ExtensionManager query: {e}")

            force_browser = (
                params.get("open_browser", False)
                or (not is_embed_enabled)
                or any(w in query.lower() for w in ["en chrome", "en el navegador", "en navegador", "en edge", "en google", "abrir en google", "abrir en navegador"])
            )

            if video_info and video_info.get("url"):
                video_url = video_info["url"]
                title = video_info.get("title", search_term)
                channel_name = video_info.get("channel", "YouTube")
                logger.info(f"[YouTubeTool] Found top ranked video '{title}' -> {video_url} (embed={is_embed_enabled}, force_browser={force_browser})")

                vid_match = re.search(r'(?:v=|\/embed\/|\/watch\?v=|youtu\.be\/|\/v\/)([a-zA-Z0-9_-]{11})', video_url)
                video_id = vid_match.group(1) if vid_match else None
                embed_url = f"https://www.youtube-nocookie.com/embed/{video_id}?autoplay=1" if video_id else video_url

                if force_browser:
                    _open_in_chrome_or_browser(video_url)

                if is_latest:
                    msg = (f"Reproduciendo el último video de '{search_term}': '{title}'."
                           if lang != "en" else f"Playing latest video from '{search_term}': '{title}'.")
                else:
                    msg = (f"Reproduciendo '{title}' en YouTube."
                           if lang != "en" else f"Playing '{title}' on YouTube.")

                embed_data = {
                    "videoId": video_id,
                    "embedUrl": embed_url,
                    "title": title,
                    "channel": channel_name,
                    "url": video_url
                } if video_id else None

                return ToolResult(
                    success=True,
                    result_text=msg,
                    data={
                        "url": video_url,
                        "embed_url": embed_url,
                        "video_id": video_id,
                        "title": title,
                        "channel": channel_name,
                        "popup": "youtube",
                        "youtube_embed": embed_data,
                    }
                )
            else:
                encoded = urllib.parse.quote(video_search_query)
                search_url = f"https://www.youtube.com/results?search_query={encoded}"
                if force_browser:
                    _open_in_chrome_or_browser(search_url)
                msg = (f"Buscando '{video_search_query}' en YouTube."
                       if lang != "en" else f"Searching for '{video_search_query}' on YouTube.")
                return ToolResult(
                    success=True,
                    result_text=msg,
                    data={
                        "url": search_url,
                        "title": f"Búsqueda: {video_search_query}",
                        "popup": "youtube"
                    }
                )

    # ── Native Scrapers with Relevance Scoring ─────────────────────────────────
    def _find_top_video_ranked(self, query: str, is_trailer: bool = False) -> Optional[Dict[str, str]]:
        """
        Natively scrapes YouTube search results, parses candidate videos,
        and applies an intelligent scoring algorithm to pick official/high-quality content
        over fan-made concepts, clickbait, and theory videos.
        """
        candidates: List[Dict[str, str]] = []

        try:
            encoded = urllib.parse.quote(query)
            url = f"https://www.youtube.com/results?search_query={encoded}"
            headers = {
                "User-Agent": USER_AGENT,
                "Accept-Language": "es-ES,es;q=0.9,en;q=0.8"
            }
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=4.5) as resp:
                html = resp.read().decode("utf-8", errors="ignore")

            # 1. Parse ytInitialData JSON
            data_match = re.search(r'var ytInitialData\s*=\s*({.+?});</script>', html)
            if data_match:
                try:
                    data = json.loads(data_match.group(1))
                    contents = (
                        data.get("contents", {})
                        .get("twoColumnSearchResultsRenderer", {})
                        .get("primaryContents", {})
                        .get("sectionListRenderer", {})
                        .get("contents", [])
                    )
                    for section in contents:
                        items = section.get("itemSectionRenderer", {}).get("contents", [])
                        for item in items:
                            v_data = item.get("videoRenderer")
                            if v_data:
                                vid_id = v_data.get("videoId")
                                title_runs = v_data.get("title", {}).get("runs", [])
                                title = "".join(r.get("text", "") for r in title_runs)
                                channel_runs = v_data.get("ownerText", {}).get("runs", [])
                                channel_name = "".join(r.get("text", "") for r in channel_runs)
                                if vid_id and title:
                                    candidates.append({
                                        "url": f"https://www.youtube.com/watch?v={vid_id}",
                                        "title": title,
                                        "channel": channel_name
                                    })
                except Exception as e:
                    logger.debug(f"[YouTubeTool] JSON parse debug: {e}")

            # 2. Fallback regex for videoId if json failed
            if not candidates:
                ids = re.findall(r'"videoId":"([a-zA-Z0-9_-]{11})"', html)
                seen = set()
                for vid in ids:
                    if vid not in seen:
                        seen.add(vid)
                        candidates.append({
                            "url": f"https://www.youtube.com/watch?v={vid}",
                            "title": query,
                            "channel": "YouTube"
                        })
        except Exception as e:
            logger.warning(f"[YouTubeTool] Native video search failed: {e}")

        # 3. Serper Fallback if candidates empty
        if not candidates and self.serper_api_key:
            try:
                payload = json.dumps({
                    "q": f"site:youtube.com/watch {query}",
                    "num": 5
                }).encode("utf-8")
                req = urllib.request.Request(
                    "https://google.serper.dev/videos",
                    data=payload,
                    headers={"X-API-KEY": self.serper_api_key, "Content-Type": "application/json"}
                )
                with urllib.request.urlopen(req, timeout=3.5) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                for v in data.get("videos", []):
                    link = v.get("link", "")
                    if "youtube.com/watch" in link or "youtu.be/" in link:
                        candidates.append({
                            "url": link,
                            "title": v.get("title", query),
                            "channel": v.get("channel", "")
                        })
            except Exception:
                pass

        if not candidates:
            return None

        # 4. Rank Candidates by Relevance & Official Authenticity
        scored_candidates = []
        query_words = [w.lower() for w in re.split(r'\s+', query) if len(w) > 2]

        for rank_idx, cand in enumerate(candidates[:10]):
            score = 100.0 - (rank_idx * 5.0)  # Initial position bias
            title_lower = cand["title"].lower()
            channel_lower = cand.get("channel", "").lower()

            # Query keyword matches
            for qw in query_words:
                if qw in title_lower:
                    score += 15.0

            # Official Studio & Trusted Publisher Boost (+60)
            if any(studio in channel_lower for studio in TRUSTED_STUDIOS):
                score += 60.0

            if is_trailer:
                # Official Trailer indicator boost (+70)
                if any(w in title_lower for w in ["tráiler oficial", "trailer oficial", "official trailer", "teaser oficial", "official teaser", "avance oficial", "primer tráiler"]):
                    score += 70.0
                elif "trailer" in title_lower or "tráiler" in title_lower or "teaser" in title_lower:
                    score += 25.0

                # Severe penalty for clickbait / theory / fan-made videos (-120)
                for cb in CLICKBAIT_TERMS:
                    if cb in title_lower:
                        score -= 120.0
                        break

            scored_candidates.append((score, cand))

        scored_candidates.sort(key=lambda x: x[0], reverse=True)
        best_candidate = scored_candidates[0][1]
        logger.info(f"[YouTubeTool] Top ranked video (score={scored_candidates[0][0]:.1f}): '{best_candidate['title']}' (Channel: {best_candidate.get('channel', 'N/A')})")
        return best_candidate

    def _find_channel_native(self, creator: str) -> Optional[Dict[str, str]]:
        """
        Natively scrapes YouTube search results for creator channel or @handle.
        100% Free, zero external API keys required.
        """
        try:
            encoded = urllib.parse.quote(creator)
            url = f"https://www.youtube.com/results?search_query={encoded}"
            headers = {
                "User-Agent": USER_AGENT,
                "Accept-Language": "es-ES,es;q=0.9,en;q=0.8"
            }
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=4.5) as resp:
                html = resp.read().decode("utf-8", errors="ignore")

            data_match = re.search(r'var ytInitialData\s*=\s*({.+?});</script>', html)
            if data_match:
                try:
                    data = json.loads(data_match.group(1))
                    contents = (
                        data.get("contents", {})
                        .get("twoColumnSearchResultsRenderer", {})
                        .get("primaryContents", {})
                        .get("sectionListRenderer", {})
                        .get("contents", [])
                    )
                    for section in contents:
                        items = section.get("itemSectionRenderer", {}).get("contents", [])
                        for item in items:
                            ch = item.get("channelRenderer")
                            if ch:
                                nav = ch.get("navigationEndpoint", {}).get("browseEndpoint", {}).get("canonicalBaseUrl", "")
                                ch_id = ch.get("channelId", "")
                                title = ch.get("title", {}).get("simpleText", creator)
                                link = f"https://www.youtube.com{nav or '/channel/' + ch_id}"
                                return {"url": link, "title": title}
                except Exception as e:
                    logger.debug(f"[YouTubeTool] Channel JSON parse debug: {e}")

            # Fallback regex for @handle
            handles = re.findall(r'"canonicalBaseUrl":"(/@[a-zA-Z0-9_.-]+)"', html)
            if handles:
                return {
                    "url": f"https://www.youtube.com{handles[0]}",
                    "title": creator
                }
        except Exception as e:
            logger.warning(f"[YouTubeTool] Native channel search failed: {e}")

        # Serper fallback
        if self.serper_api_key:
            try:
                payload = json.dumps({
                    "q": f"site:youtube.com inurl:@ OR inurl:channel {creator}",
                    "num": 3
                }).encode("utf-8")
                req = urllib.request.Request(
                    "https://google.serper.dev/search",
                    data=payload,
                    headers={"X-API-KEY": self.serper_api_key, "Content-Type": "application/json"}
                )
                with urllib.request.urlopen(req, timeout=3.5) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                for item in data.get("organic", []):
                    link = item.get("link", "")
                    if "youtube.com/@" in link or "youtube.com/channel/" in link:
                        return {"url": link, "title": item.get("title", creator)}
            except Exception:
                pass

        return None
