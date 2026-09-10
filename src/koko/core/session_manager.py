import json
import logging
import os
import re
import time
import unicodedata
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


def _normalize_text(text: str) -> str:
    if not text:
        return ""
    text = text.lower().strip()
    text = unicodedata.normalize("NFKD", text).encode("ASCII", "ignore").decode("utf-8")
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _extract_command_from_text(text: str) -> str:
    """Extract a CLI command or code snippet from user text or assistant response."""
    if not text:
        return ""
    # 1. Backtick enclosed code `...`
    m_tick = re.search(r'`([^`\n]+)`', text)
    if m_tick:
        cand = m_tick.group(1).strip()
        if any(cand.lower().startswith(w) for w in ('npm', 'npx', 'yarn', 'pnpm', 'cargo', 'git', 'python', 'node', 'pip', 'pytest', 'docker', 'tauri', 'cd', 'echo', 'dir', 'ls')):
            return cand

    # 2. Known CLI command patterns
    m_cli = re.search(r'\b(npm\s+run\s+tauri\s+[a-zA-Z0-9_\-]+|npm\s+run\s+[a-zA-Z0-9_\-]+|npm\s+(?:install|i|start|build|test|run)|npx\s+[a-zA-Z0-9_\-]+(?:\s+[a-zA-Z0-9_\-]+)*|cargo\s+[a-zA-Z0-9_\-]+(?:\s+[a-zA-Z0-9_\-]+)*|python\s+[a-zA-Z0-9_\-\.]+|git\s+[a-zA-Z0-9_\-]+|pip\s+install\s+[a-zA-Z0-9_\-]+)\b', text, re.I)
    if m_cli:
        return m_cli.group(0).strip()
    return ""


class ConversationTurn(BaseModel):
    user: str
    assistant: str
    timestamp: float = Field(default_factory=time.time)
    intent: Optional[str] = None


class Session(BaseModel):
    id: str
    title: str
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)
    date_str: str = ""  # YYYY-MM-DD
    turns: List[ConversationTurn] = Field(default_factory=list)


class SessionManager:
    """
    Manages persistent conversation sessions and multi-turn context memory for KokoAssistant.
    Sessions are saved to ~/.koko/sessions/<session_id>.json.
    """

    def __init__(self, storage_dir: Optional[Path] = None):
        if storage_dir:
            self.storage_dir = Path(storage_dir)
        else:
            self.storage_dir = Path.home() / ".koko" / "sessions"
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.index_file = self.storage_dir / "sessions_index.json"

        self._active_session: Optional[Session] = None
        self._init_active_session()

    def _init_active_session(self):
        """Loads the most recent active session from today, or creates a new one."""
        sessions = self.list_sessions()
        today_str = datetime.now().strftime("%Y-%m-%d")

        # Find today's latest session if exists
        today_sessions = [s for s in sessions if s.get("date_str") == today_str]
        if today_sessions:
            today_sessions.sort(key=lambda s: s.get("updated_at", 0), reverse=True)
            self._active_session = self.get_session(today_sessions[0]["id"])

        if self._active_session is None:
            self.create_session()

    def _save_session(self, session: Session):
        """Persists session to JSON."""
        try:
            file_path = self.storage_dir / f"{session.id}.json"
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(session.model_dump_json(indent=2))
            self._update_index()
        except Exception as e:
            logger.error(f"[SessionManager] Failed to save session {session.id}: {e}")

    def _update_index(self):
        """Updates the sessions index file with summary metadata."""
        try:
            sessions = []
            for json_file in self.storage_dir.glob("session_*.json"):
                try:
                    with open(json_file, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        sessions.append({
                            "id": data.get("id"),
                            "title": data.get("title"),
                            "created_at": data.get("created_at"),
                            "updated_at": data.get("updated_at"),
                            "date_str": data.get("date_str"),
                            "turn_count": len(data.get("turns", [])),
                            "preview": data.get("turns", [{}])[-1].get("user", "") if data.get("turns") else ""
                        })
                except Exception:
                    pass
            sessions.sort(key=lambda s: s.get("updated_at", 0), reverse=True)
            with open(self.index_file, "w", encoding="utf-8") as f:
                json.dump(sessions, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.warning(f"[SessionManager] Failed to update index: {e}")

    def create_session(self, title: Optional[str] = None) -> Session:
        """Creates and sets a new active session."""
        now = datetime.now()
        date_str = now.strftime("%Y-%m-%d")
        time_str = now.strftime("%H:%M")
        session_id = f"session_{now.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        default_title = title or f"Sesión {date_str} {time_str}"

        session = Session(
            id=session_id,
            title=default_title,
            created_at=time.time(),
            updated_at=time.time(),
            date_str=date_str,
            turns=[]
        )
        self._active_session = session
        self._save_session(session)
        logger.info(f"[SessionManager] Created new session '{session.id}' ({session.title})")
        return session

    def get_active_session(self) -> Session:
        if self._active_session is None:
            return self.create_session()
        return self._active_session

    def get_session(self, session_id: str) -> Optional[Session]:
        """Loads a session by ID."""
        file_path = self.storage_dir / f"{session_id}.json"
        if not file_path.exists():
            return None
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                return Session(**data)
        except Exception as e:
            logger.error(f"[SessionManager] Error loading session {session_id}: {e}")
            return None

    def list_sessions(self) -> List[Dict[str, Any]]:
        """Returns all sessions sorted by updated_at descending."""
        if self.index_file.exists():
            try:
                with open(self.index_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        # Fallback to scanning dir
        self._update_index()
        if self.index_file.exists():
            try:
                with open(self.index_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return []

    def restore_session(self, session_id: str) -> Optional[Session]:
        """Restores and sets a session as active by ID."""
        session = self.get_session(session_id)
        if session:
            self._active_session = session
            logger.info(f"[SessionManager] Restored active session: '{session.id}' ({session.title})")
            return session
        return None

    def restore_session_by_date(self, query: str) -> Optional[Session]:
        """
        Finds and restores a session matching a date expression:
        - "hoy", "today"
        - "ayer", "yesterday"
        - "25 de agosto", "2026-08-25", "25/08"
        - "lunes", "martes", "miércoles", etc.
        """
        clean_q = _normalize_text(query)
        now = datetime.now()
        target_date_str = None

        # Check relative keywords
        if "ayer" in clean_q or "yesterday" in clean_q:
            target_date_str = (now - timedelta(days=1)).strftime("%Y-%m-%d")
        elif "hoy" in clean_q or "today" in clean_q:
            target_date_str = now.strftime("%Y-%m-%d")
        elif "antier" in clean_q or "anteayer" in clean_q:
            target_date_str = (now - timedelta(days=2)).strftime("%Y-%m-%d")

        # Check standard date YYYY-MM-DD or DD-MM-YYYY or DD/MM
        if not target_date_str:
            m_iso = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", query)
            if m_iso:
                y, m, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
                target_date_str = f"{y:04d}-{m:02d}-{d:02d}"

        if not target_date_str:
            m_dmy = re.search(r"(\d{1,2})[-/](\d{1,2})(?:[-/](\d{2,4}))?", query)
            if m_dmy:
                d = int(m_dmy.group(1))
                m = int(m_dmy.group(2))
                y = int(m_dmy.group(3)) if m_dmy.group(3) else now.year
                if y < 100:
                    y += 2000
                target_date_str = f"{y:04d}-{m:02d}-{d:02d}"

        # Spanish month names
        months = {
            "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
            "julio": 7, "agosto": 8, "septiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12
        }
        if not target_date_str:
            for m_name, m_num in months.items():
                if m_name in clean_q:
                    # Look for day number before or after
                    day_m = re.search(r"\b(\d{1,2})\b", query)
                    if day_m:
                        d = int(day_m.group(1))
                        target_date_str = f"{now.year:04d}-{m_num:02d}-{d:02d}"
                        break

        sessions = self.list_sessions()
        if not sessions:
            return None

        # 1. Match by target_date_str
        if target_date_str:
            matching = [s for s in sessions if s.get("date_str") == target_date_str]
            if matching:
                matching.sort(key=lambda s: s.get("updated_at", 0), reverse=True)
                return self.restore_session(matching[0]["id"])

        # 2. Text / title / day matching
        for s in sessions:
            title_norm = _normalize_text(s.get("title", ""))
            date_norm = _normalize_text(s.get("date_str", ""))
            if any(term in title_norm or term in date_norm for term in clean_q.split() if len(term) > 2):
                return self.restore_session(s["id"])

        return None

    def add_turn(self, user_text: str, assistant_text: str, intent: Optional[str] = None):
        """Adds a completed turn to the active session and saves to disk."""
        session = self.get_active_session()
        turn = ConversationTurn(
            user=user_text.strip(),
            assistant=assistant_text.strip(),
            timestamp=time.time(),
            intent=intent
        )
        session.turns.append(turn)
        session.updated_at = time.time()

        # Update title if it's the first real query
        if len(session.turns) == 1 and session.title.startswith("Sesión 20"):
            # Use concise excerpt of user query as title
            clean_q = re.sub(r'[\r\n]+', ' ', user_text).strip()
            if len(clean_q) > 35:
                clean_q = clean_q[:35] + "..."
            session.title = f"{session.date_str} — {clean_q}"

        self._save_session(session)

    def get_history_for_llm(self, max_turns: int = 5) -> List[Dict[str, str]]:
        """
        Formats recent turns into [{"role": "user"|"assistant", "content": "..."}]
        for LLM message context injection.
        """
        session = self.get_active_session()
        if not session.turns:
            return []

        recent = session.turns[-max_turns:]
        history: List[Dict[str, str]] = []
        for t in recent:
            history.append({"role": "user", "content": t.user})
            history.append({"role": "assistant", "content": t.assistant})
        return history

    def get_history_for_nlu(self, max_turns: int = 3) -> List[Dict[str, str]]:
        """
        Returns the last N turns as structured chat messages for NLU/classifier injection.
        Uses compact assistant content (truncated at 180 chars) to minimise token spend
        while preserving enough context for pronoun/anaphora resolution.
        """
        session = self.get_active_session()
        if not session.turns:
            return []

        recent = session.turns[-max_turns:]
        history: List[Dict[str, str]] = []
        for t in recent:
            history.append({"role": "user", "content": t.user})
            assistant_short = t.assistant[:180] + "..." if len(t.assistant) > 180 else t.assistant
            history.append({"role": "assistant", "content": assistant_short})
        return history

    def has_resolvable_reference(self) -> bool:
        """
        Returns True if the active session contains at least one prior turn that
        could serve as a referent for pronouns / anaphoric expressions.
        """
        session = self.get_active_session()
        return bool(session and session.turns)

    def get_conversation_summary(self, max_turns: int = 30, lang: str = "es") -> str:
        """
        Generates a clean, comprehensive structured summary of the active session's conversation history.
        """
        session = self.get_active_session()
        if not session.turns:
            return (
                "No hay intercambios previos en la conversación actual."
                if lang != "en" else
                "There are no previous exchanges in the current conversation."
            )

        turns_to_summarize = session.turns[-max_turns:]
        summary_lines = [
            "RESUMEN INTEGRAL DE LA CONVERSACIÓN:" if lang != "en" else "COMPREHENSIVE CONVERSATION SUMMARY:"
        ]

        for idx, t in enumerate(turns_to_summarize, 1):
            clean_user = re.sub(r'\s+', ' ', t.user).strip()
            clean_assistant = re.sub(r'\s+', ' ', t.assistant).strip()
            if len(clean_assistant) > 280:
                clean_assistant = clean_assistant[:280] + "..."
            summary_lines.append(
                f"{idx}. Usuario: \"{clean_user}\" -> Koko: {clean_assistant}"
                if lang != "en" else
                f"{idx}. User: \"{clean_user}\" -> Koko: {clean_assistant}"
            )

        return "\n".join(summary_lines)

    def get_last_turn_summary(self, lang: str = "es") -> str:
        """Returns the assistant's response or content from the most recent completed turn."""
        session = self.get_active_session()
        if not session.turns:
            return (
                "No hay intercambios previos en la conversación."
                if lang != "en" else
                "No previous exchanges in conversation."
            )
        return session.turns[-1].assistant

    def get_last_command(self) -> Optional[str]:
        """Scans recent turns (up to 5) to find a recently discussed shell or CLI command."""
        session = self.get_active_session()
        if not session.turns:
            return None

        for turn in reversed(session.turns[-5:]):
            for text in (turn.assistant, turn.user):
                if not text:
                    continue
                # 1. Backticks `...`
                m_tick = re.search(r'`([^`\n]+)`', text)
                if m_tick:
                    cand = m_tick.group(1).strip()
                    if any(cand.lower().startswith(w) for w in ('npm', 'npx', 'yarn', 'pnpm', 'cargo', 'git', 'python', 'node', 'pip', 'pytest', 'docker', 'tauri', 'cd', 'echo', 'dir', 'ls')):
                        return cand

                # 2. Known CLI commands
                m_cli = re.search(r'\b(npm\s+run\s+tauri\s+[a-zA-Z0-9_\-]+|npm\s+run\s+[a-zA-Z0-9_\-]+|npm\s+(?:install|i|start|build|test|run)|npx\s+[a-zA-Z0-9_\-]+(?:\s+[a-zA-Z0-9_\-]+)*|cargo\s+[a-zA-Z0-9_\-]+(?:\s+[a-zA-Z0-9_\-]+)*|python\s+[a-zA-Z0-9_\-\.]+|git\s+[a-zA-Z0-9_\-]+|pip\s+install\s+[a-zA-Z0-9_\-]+)\b', text, re.I)
                if m_cli:
                    return m_cli.group(0).strip()
        return None


    def clear_active_history(self):
        """Clears the turns of the currently active session without deleting the session file."""
        session = self.get_active_session()
        session.turns = []
        session.updated_at = time.time()
        self._save_session(session)

    def delete_session(self, session_id: str) -> bool:
        """Deletes a session file by ID."""
        file_path = self.storage_dir / f"{session_id}.json"
        if file_path.exists():
            try:
                file_path.unlink()
                if self._active_session and self._active_session.id == session_id:
                    self._active_session = None
                    self._init_active_session()
                self._update_index()
                return True
            except Exception as e:
                logger.error(f"[SessionManager] Error deleting session {session_id}: {e}")
        return False

    def get_core_memory(self) -> str:
        """Reads persistent core memory (instructions / key facts remembered across all sessions)."""
        core_file = self.storage_dir.parent / "core_memory.txt"
        if core_file.exists():
            try:
                with open(core_file, "r", encoding="utf-8") as f:
                    return f.read().strip()
            except Exception as e:
                logger.error(f"[SessionManager] Error reading core memory: {e}")
        return ""

    def set_core_memory(self, memory_text: str) -> bool:
        """Saves persistent core memory to ~/.koko/core_memory.txt."""
        core_file = self.storage_dir.parent / "core_memory.txt"
        try:
            core_file.parent.mkdir(parents=True, exist_ok=True)
            with open(core_file, "w", encoding="utf-8") as f:
                f.write(memory_text.strip())
            return True
        except Exception as e:
            logger.error(f"[SessionManager] Error saving core memory: {e}")
            return False
