import asyncio
import json
import logging
import os
import subprocess
import threading
import uuid
from typing import Callable, Dict, Optional

from koko.acp.schemas import ACPTaskRequest, ACPTaskResult, ACPTaskStatus

logger = logging.getLogger(__name__)

from pathlib import Path
import re

USER_HOME = Path.home()

def inspect_local_system_context(prompt: str) -> str:
    """
    Executes real local system and filesystem inspection (Desktop, files, Git status)
    to provide authoritative system context to the Agent.
    """
    prompt_lower = prompt.lower()
    system_info = []

    # 1. File and Desktop inspection
    file_keywords = ["escritorio", "desktop", "archivo", "file", "documento", ".txt", ".md", ".json", ".py", ".log"]
    if any(w in prompt_lower for w in file_keywords):
        search_roots = [
            USER_HOME / "Desktop",
            USER_HOME / "Escritorio",
            USER_HOME / "Documents",
            USER_HOME / "Documents" / "GitHub",
            Path(os.getcwd())
        ]
        
        # Extract potential filenames from prompt (e.g. pokemon.txt)
        file_matches_raw = re.findall(r'([a-zA-Z0-9_-]+\.[a-zA-Z0-9]{2,4})', prompt)
        target_files = set(file_matches_raw)  # set for O(1) lookup

        # Extract folder hints (e.g. "pokemon aethra")
        folder_match = re.search(r'(?:carpeta|folder|en|de)\s+([a-zA-Z0-9\u00C0-\u00fa\s_-]{3,25})', prompt, re.IGNORECASE)
        folder_hint = folder_match.group(1).strip().lower() if folder_match else ""
        
        found_files: list[Path] = []
        for root in search_roots:
            if not root.exists():
                continue

            # M-5 Fix: usar os.walk con max_depth=3 en lugar de rglob ilimitado
            base_depth = str(root).count(os.sep)
            for dirpath, dirs, files in os.walk(str(root), topdown=True):
                current_depth = dirpath.count(os.sep) - base_depth
                if current_depth >= 3:
                    dirs.clear()
                    continue
                dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in
                           {".git", ".venv", "node_modules", "__pycache__", ".cargo"}]

                for f in files:
                    fp = Path(dirpath) / f
                    # Check against specific filenames
                    if target_files and f in target_files and fp not in found_files:
                        found_files.append(fp)
                    # Check against folder hint
                    if folder_hint and folder_hint in dirpath.lower() and fp not in found_files:
                        found_files.append(fp)

        if found_files:
            for file_path in found_files[:3]:  # max 3 files
                try:
                    content = file_path.read_text(encoding="utf-8", errors="replace")
                    # Cap content at 10KB to preserve context window
                    if len(content) > 10000:
                        content = content[:10000] + "\n... [Contenido truncado]"
                    system_info.append(
                        f"--- ARCHIVO LOCAL ENCONTRADO ---\n"
                        f"Ruta: {file_path}\n"
                        f"Contenido:\n{content}\n"
                        f"--- FIN ARCHIVO ---"
                    )
                    logger.info(f"System context enriched with local file: {file_path}")
                except Exception as e:
                    system_info.append(f"No se pudo leer '{file_path}': {e}")
        else:
            system_info.append("Búsqueda de archivos realizada en Desktop/Home: no se encontraron coincidencias exactas.")

    # 2. Git repository inspection
    if any(w in prompt_lower for w in ["repositorio", "repository", "git", "carpeta", "folder"]):
        cwd = os.getcwd()
        has_git = os.path.exists(os.path.join(cwd, ".git"))
        system_info.append(f"Current Directory: '{cwd}'")
        system_info.append(f"Is Git Repository (.git folder exists): {has_git}")
        
        if has_git:
            try:
                res = subprocess.run(["git", "status", "--short"], capture_output=True, text=True, timeout=3)
                branch_res = subprocess.run(["git", "branch", "--show-current"], capture_output=True, text=True, timeout=3)
                branch = branch_res.stdout.strip() or "main"
                system_info.append(f"Git Current Branch: {branch}")
                system_info.append(f"Git Status Output: {res.stdout.strip() or 'Clean working tree'}")
            except Exception:
                pass

    return "\n\n".join(system_info)



class ACPClient:
    """
    ACP (Agent Client Protocol) client executing background agent research & code tasks
    using Anthropic Claude (Claude 3.5 Sonnet/Haiku), Gemini 2.0 Flash, or Groq Llama.
    """

    def __init__(
        self,
        gemini_api_key: Optional[str] = None,
        groq_api_key: Optional[str] = None,
        anthropic_api_key: Optional[str] = None,
        on_task_completed: Optional[Callable[[ACPTaskResult], None]] = None
    ):
        self.gemini_api_key = gemini_api_key or os.getenv("GEMINI_API_KEY")
        self.groq_api_key = groq_api_key or os.getenv("GROQ_API_KEY")
        self.anthropic_api_key = anthropic_api_key or os.getenv("ANTHROPIC_API_KEY")
        self.on_task_completed = on_task_completed
        self._active_tasks: Dict[str, ACPTaskRequest] = {}

    def submit_task(self, prompt: str, target_agent: str = "claude_agent", workspace_path: Optional[str] = None) -> str:
        task_id = f"acp-{uuid.uuid4().hex[:8]}"
        req = ACPTaskRequest(
            task_id=task_id,
            prompt=prompt,
            target_agent=target_agent,
            workspace_path=workspace_path
        )
        self._active_tasks[task_id] = req
        logger.info(f"ACP Task '{task_id}' submitted to Agent ({target_agent}): '{prompt}'")

        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._run_task_async(req))
        except RuntimeError:
            threading.Thread(target=self._run_task_sync, args=(req,), daemon=True).start()

        return task_id

    def _run_task_sync(self, req: ACPTaskRequest):
        asyncio.run(self._run_task_async(req))

    async def _run_task_async(self, req: ACPTaskRequest):
        logger.info(f"Executing ACP Task '{req.task_id}' via Agent...")
        
        system_ctx = inspect_local_system_context(req.prompt)
        combined_prompt = f"Consulta del usuario: {req.prompt}\n\nContexto Real del Sistema:\n{system_ctx}" if system_ctx else req.prompt

        summary = ""

        # Determine if this is a complex task routed to Claude Sonnet
        is_complex = req.target_agent == "claude_complex"
        agent_system = (
            "Eres el Agente de KokoAssistant en modo análisis profundo. "
            "Tienes acceso a inspección real del sistema local. "
            "Responde con precisión y detalle en el mismo idioma del usuario."
            if is_complex else
            "Eres el Agente Inteligente de KokoAssistant. Tienes acceso a inspección real del sistema. "
            "Responde de forma brillante, elegante y concisa en 2-3 frases en el mismo idioma del usuario."
        )

        # 1. Claude Sonnet 4.5 for complex tasks, Haiku for normal tasks
        if self.anthropic_api_key and self.anthropic_api_key.startswith("sk-ant-") and is_complex:
            try:
                import anthropic
                client = anthropic.Anthropic(api_key=self.anthropic_api_key)
                resp = client.messages.create(
                    model="claude-sonnet-4-5",
                    max_tokens=500,
                    system=agent_system,
                    messages=[{"role": "user", "content": combined_prompt}]
                )
                summary = resp.content[0].text.strip()
                logger.info("ACP: Claude Sonnet 4.5 used for complex task.")
            except Exception as e:
                logger.warning(f"Claude Sonnet complex agent failed: {e}")

        # 2. Gemini 2.0 / 1.5 Flash — primary base layer
        if not summary and self.gemini_api_key:
            from openai import OpenAI
            client = OpenAI(
                base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
                api_key=self.gemini_api_key
            )
            for g_model in ("gemini-2.0-flash", "gemini-1.5-flash", "gemini-flash-latest"):
                try:
                    resp = client.chat.completions.create(
                        model=g_model,
                        messages=[
                            {"role": "system", "content": agent_system},
                            {"role": "user", "content": combined_prompt}
                        ],
                        max_tokens=250,
                        timeout=10,
                    )
                    summary = resp.choices[0].message.content.strip()
                    if summary:
                        break
                except Exception as e:
                    logger.warning(f"Gemini Agent ({g_model}) execution failed: {e}")

        # 3. Groq Llama 3.3 — fallback
        if not summary and self.groq_api_key and self.groq_api_key.startswith("gsk_"):
            try:
                from openai import OpenAI
                client = OpenAI(
                    base_url="https://api.groq.com/openai/v1",
                    api_key=self.groq_api_key
                )
                resp = client.chat.completions.create(
                    model="llama-3.3-70b-versatile",
                    messages=[
                        {"role": "system", "content": agent_system},
                        {"role": "user", "content": combined_prompt}
                    ],
                    max_tokens=250
                )
                summary = resp.choices[0].message.content.strip()
            except Exception as e:
                logger.warning(f"Groq Agent execution failed: {e}")

        # 4. Claude Haiku — last resort for non-complex tasks
        if not summary and self.anthropic_api_key and self.anthropic_api_key.startswith("sk-ant-") and not is_complex:
            try:
                import anthropic
                client = anthropic.Anthropic(api_key=self.anthropic_api_key)
                resp = client.messages.create(
                    model="claude-haiku-4-5-20251001",
                    max_tokens=250,
                    system=agent_system,
                    messages=[{"role": "user", "content": combined_prompt}]
                )
                summary = resp.content[0].text.strip()
            except Exception as e:
                logger.warning(f"Claude Haiku last-resort failed: {e}")

        if not summary:
            summary = f"Agente: Inspección realizada para '{req.prompt}'. {system_ctx}"

        result = ACPTaskResult(
            task_id=req.task_id,
            status=ACPTaskStatus.COMPLETED,
            summary_response=summary
        )

        if req.task_id in self._active_tasks:
            del self._active_tasks[req.task_id]

        if self.on_task_completed:
            self.on_task_completed(result)
