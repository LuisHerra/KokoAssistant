import json
import logging
import urllib.parse
import urllib.request
from typing import Any, Dict

from koko.tools.base import BaseTool, ToolResult

logger = logging.getLogger(__name__)

class WebSearchTool(BaseTool):
    """
    Tool for quick web search summaries via DuckDuckGo Instant Answer API.
    """

    name = "web_search"
    description = "Searches the web for facts, answers, and summaries"

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        query = params.get("query", "").strip()
        if not query:
            return ToolResult(success=False, result_text="No especificado qué buscar.", error="Empty query")

        try:
            url = f"https://api.duckduckgo.com/?q={urllib.parse.quote(query)}&format=json&no_html=1&skip_disambig=1"
            req = urllib.request.Request(url, headers={"User-Agent": "KokoAssistant/2.0"})
            
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode())
                
                abstract = data.get("AbstractText")
                answer = data.get("Answer")
                heading = data.get("Heading")

                if abstract:
                    text = f"Según la web: {abstract}"
                elif answer:
                    text = f"Resultado: {answer}"
                elif heading:
                    text = f"Búsqueda sobre '{heading}': {data.get('RelatedTopics', [{}])[0].get('Text', 'Información encontrada.')}"
                else:
                    text = f"He buscado '{query}' en la web. No hay un resumen directo disponible."

                return ToolResult(success=True, result_text=text, data=data)
        except Exception as e:
            logger.error(f"WebSearchTool error: {e}")
            return ToolResult(
                success=False,
                result_text=f"Búsqueda para '{query}' falló debido a un problema de conexión.",
                error=str(e)
            )
