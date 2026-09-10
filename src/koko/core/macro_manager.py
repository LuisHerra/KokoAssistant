import json
import logging
import os
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


def _normalize_text(text: str) -> str:
    """Strip accents, lowercase, remove punctuation and extra whitespaces."""
    if not text:
        return ""
    text = text.lower().strip()
    # Normalize unicode characters
    text = unicodedata.normalize('NFKD', text).encode('ASCII', 'ignore').decode('utf-8')
    # Remove punctuation
    text = re.sub(r'[^a-z0-9\s]', ' ', text)
    return re.sub(r'\s+', ' ', text).strip()


def _normalize_trigger(trigger: str) -> str:
    """Normalize trigger text preserving parameter placeholders like {tema}."""
    if not trigger:
        return ""
    text = trigger.lower().strip()
    text = unicodedata.normalize('NFKD', text).encode('ASCII', 'ignore').decode('utf-8')
    text = re.sub(r'[^a-z0-9\s\{\}]', ' ', text)
    return re.sub(r'\s+', ' ', text).strip()


class Macro(BaseModel):
    name: str
    description: str = ""
    triggers: List[str] = Field(default_factory=list)
    commands: List[str] = Field(default_factory=list)
    enabled: bool = True


class MacroManager:
    """
    Manages custom user macros.
    A macro associates one or more trigger phrases/keywords with a sequence
    of assistant voice/text commands that get executed in order.
    """

    def __init__(self, storage_path: Optional[str] = None):
        if storage_path:
            self.storage_path = Path(storage_path)
        else:
            koko_dir = Path.home() / ".koko"
            koko_dir.mkdir(parents=True, exist_ok=True)
            self.storage_path = koko_dir / "macros.json"

        self._macros: Dict[str, Macro] = {}
        self._load_stored_macros()

    def _load_stored_macros(self):
        """Loads macros from the persistent JSON file."""
        if not self.storage_path.exists():
            return
        try:
            with open(self.storage_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    for item in data:
                        macro = Macro(**item)
                        self._macros[macro.name.lower()] = macro
                logger.info(f"[MacroManager] Loaded {len(self._macros)} persistent macros from {self.storage_path}")
        except Exception as e:
            logger.warning(f"[MacroManager] Could not load macros from {self.storage_path}: {e}")

    def save_stored_macros(self):
        """Persists current macros to JSON storage."""
        try:
            self.storage_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.storage_path, "w", encoding="utf-8") as f:
                json.dump([m.model_dump() for m in self._macros.values()], f, indent=2, ensure_ascii=False)
            logger.info(f"[MacroManager] Saved {len(self._macros)} macros to {self.storage_path}")
        except Exception as e:
            logger.error(f"[MacroManager] Error saving macros: {e}")

    def load_from_config(self, config_macros: List[Dict[str, Any]]):
        """Loads or updates macros defined in config.yaml."""
        if not config_macros:
            return
        count = 0
        for m_data in config_macros:
            try:
                if isinstance(m_data, dict):
                    macro = Macro(**m_data)
                elif isinstance(m_data, Macro):
                    macro = m_data
                else:
                    continue
                self._macros[macro.name.lower()] = macro
                count += 1
            except Exception as e:
                logger.warning(f"[MacroManager] Failed to load macro from config: {e}")
        logger.info(f"[MacroManager] Loaded/Merged {count} macros from config.")

    def add_macro(self, name: str, triggers: List[str], commands: List[str], description: str = "", enabled: bool = True) -> Macro:
        """Registers a new macro or overwrites an existing one."""
        macro = Macro(
            name=name,
            triggers=triggers,
            commands=commands,
            description=description,
            enabled=enabled
        )
        self._macros[name.lower().strip()] = macro
        self.save_stored_macros()
        logger.info(f"[MacroManager] Added macro '{name}' with {len(triggers)} triggers and {len(commands)} commands.")
        return macro

    def update_macro(
        self,
        name: str,
        new_name: Optional[str] = None,
        triggers: Optional[List[str]] = None,
        commands: Optional[List[str]] = None,
        description: Optional[str] = None,
        enabled: Optional[bool] = None
    ) -> Optional[Macro]:
        """Modifies an existing macro."""
        key = name.lower().strip()
        macro = self._macros.get(key)
        if not macro:
            return None

        target_name = (new_name or macro.name).strip()
        if triggers is not None:
            macro.triggers = triggers
        if commands is not None:
            macro.commands = commands
        if description is not None:
            macro.description = description
        if enabled is not None:
            macro.enabled = enabled

        # If renamed, update dictionary key
        if target_name.lower() != key:
            macro.name = target_name
            del self._macros[key]
            self._macros[target_name.lower()] = macro
        else:
            macro.name = target_name

        self.save_stored_macros()
        logger.info(f"[MacroManager] Updated macro '{name}' (now '{target_name}').")
        return macro

    def delete_macro(self, name: str) -> bool:
        """Deletes a macro by name."""
        key = name.lower().strip()
        if key in self._macros:
            del self._macros[key]
            self.save_stored_macros()
            logger.info(f"[MacroManager] Deleted macro '{name}'.")
            return True
        return False

    def get_macro(self, name: str) -> Optional[Macro]:
        return self._macros.get(name.lower().strip())

    def list_macros(self) -> List[Macro]:
        return list(self._macros.values())

    def get_macros_context_prompt(self) -> str:
        """
        Formats all active user macros as structured context for LLM NLU prompts.
        This guarantees the classifier AI is always fully aware of all custom user macros.
        """
        enabled_macros = [m for m in self._macros.values() if m.enabled]
        if not enabled_macros:
            return ""

        lines = ["MACROS CONFIGURADOS POR EL USUARIO (ACCIONES SECUENCIALES PREDEFINIDAS):"]
        for m in enabled_macros:
            trigs_str = ", ".join([f"'{t}'" for t in m.triggers])
            cmds_str = " -> ".join([f"'{c}'" for c in m.commands])
            desc = f" ({m.description})" if m.description else ""
            lines.append(f"- Macro '{m.name}'{desc}:")
            lines.append(f"  * Frases clave / Triggers: [{trigs_str}]")
            lines.append(f"  * Acciones a ejecutar: [{cmds_str}]")
        return "\n".join(lines)

    def match_trigger(self, text: str) -> Optional[Macro]:
        """
        Fast pattern matching for macro execution.
        Requires a complete and exact match of the trigger phrase or a full command clause
        (e.g., 'inicia modo trabajo', 'activa modo trabajo', 'modo trabajo', 'modo relax por favor').
        Avoids partial/substring accidental triggers.
        """
        if not text or not self._macros:
            return None

        norm_text = _normalize_text(text)
        if not norm_text:
            return None

        # Clean conversational prefixes and suffixes for full-phrase detection
        prefix_pattern = r"^(?:oye\s+koko|koko|por\s+favor|hola\s+koko|inicia|iniciar|activa|activar|ejecuta|ejecutar|pon|poner|cambia\s+a|entra\s+en|lanza|lanzar|el\s+macro|la\s+macro|un\s+macro|macro|modo)\s+"
        clean_command = norm_text
        while True:
            new_cmd = re.sub(prefix_pattern, "", clean_command).strip()
            if new_cmd == clean_command:
                break
            clean_command = new_cmd
        clean_command = re.sub(r"\s+(?:por\s+favor|ya|ahora|ahorita|plz|please)$", "", clean_command).strip()

        # Check all enabled macros
        for macro in self._macros.values():
            if not macro.enabled:
                continue

            for trigger in macro.triggers:
                norm_trigger = _normalize_trigger(trigger)
                if not norm_trigger:
                    continue

                # 1. Exact full text match
                if norm_text == norm_trigger:
                    logger.info(f"[MacroManager] Exact trigger match for macro '{macro.name}': '{trigger}'")
                    return macro

                # 2. Stripped command match (e.g. 'activa modo trabajo' -> 'modo trabajo')
                if clean_command == norm_trigger or f"modo {clean_command}" == norm_trigger or clean_command == f"modo {norm_trigger}":
                    logger.info(f"[MacroManager] Command-phrase match for macro '{macro.name}': '{trigger}' in '{text}'")
                    return macro

                # 3. Macro name exact match (e.g. 'modo_trabajo' or 'modo trabajo')
                norm_name = _normalize_text(macro.name)
                if clean_command == norm_name or norm_text == norm_name or f"modo {clean_command}" == norm_name or clean_command == f"modo {norm_name}":
                    logger.info(f"[MacroManager] Name match for macro '{macro.name}'")
                    return macro

                # 4. Parameterized trigger match (e.g., 'modo trabajo en {proyecto}')
                if "{" in norm_trigger and "}" in norm_trigger:
                    param_pattern = re.escape(norm_trigger)
                    param_pattern = re.sub(r"\\\{([a-zA-Z0-9_]+)\\\}", r"(?P<\1>.+)", param_pattern)
                    m = re.match(f"^{param_pattern}$", norm_text) or re.match(f"^{param_pattern}$", clean_command)
                    if m:
                        logger.info(f"[MacroManager] Parameterized match for macro '{macro.name}': {m.groupdict()}")
                        return macro

        return None

    def matches_query(self, macro: Macro, text: str) -> bool:
        """
        Validates whether user text is a full, valid match for the given macro
        (exact trigger, exact macro name, or valid command phrase).
        Returns False for partial, loose, or single-word token overlaps.
        """
        if not macro or not text:
            return False

        norm_text = _normalize_text(text)
        if not norm_text:
            return False

        norm_name = _normalize_text(macro.name)
        if norm_text == norm_name:
            return True

        prefix_pattern = r"^(?:oye\s+koko|koko|por\s+favor|hola\s+koko|inicia|iniciar|activa|activar|ejecuta|ejecutar|pon|poner|cambia\s+a|entra\s+en|lanza|lanzar|el\s+macro|la\s+macro|un\s+macro|macro|modo)\s+"
        clean_command = norm_text
        while True:
            new_cmd = re.sub(prefix_pattern, "", clean_command).strip()
            if new_cmd == clean_command:
                break
            clean_command = new_cmd
        clean_command = re.sub(r"\s+(?:por\s+favor|ya|ahora|ahorita|plz|please)$", "", clean_command).strip()

        if clean_command == norm_name or f"modo {clean_command}" == norm_name or clean_command == f"modo {norm_name}":
            return True

        for trigger in macro.triggers:
            norm_trigger = _normalize_trigger(trigger)
            if not norm_trigger:
                continue
            if norm_text == norm_trigger or clean_command == norm_trigger or f"modo {clean_command}" == norm_trigger or clean_command == f"modo {norm_trigger}":
                return True
            if "{" in norm_trigger and "}" in norm_trigger:
                param_pattern = re.escape(norm_trigger)
                param_pattern = re.sub(r"\\\{([a-zA-Z0-9_]+)\\\}", r"(?P<\1>.+)", param_pattern)
                if re.match(f"^{param_pattern}$", norm_text) or re.match(f"^{param_pattern}$", clean_command):
                    return True

        return False

    def resolve_commands(self, macro: Macro, text: str) -> List[str]:
        """
        Resolves macro commands substituting any dynamic parameters from user input.
        """
        params: Dict[str, str] = {}
        norm_text = _normalize_text(text)
        clean_command = re.sub(
            r"^(?:oye\s+koko|koko|por\s+favor|hola\s+koko|inicia|iniciar|activa|activar|ejecuta|ejecutar|pon|poner|cambia\s+a|entra\s+en|modo)\s+",
            "",
            norm_text
        ).strip()

        for trigger in macro.triggers:
            norm_trigger = _normalize_trigger(trigger)
            if "{" in norm_trigger and "}" in norm_trigger:
                param_pattern = re.escape(norm_trigger)
                param_pattern = re.sub(r"\\\{([a-zA-Z0-9_]+)\\\}", r"(?P<\1>.+)", param_pattern)
                m = re.match(f"^{param_pattern}$", norm_text) or re.match(f"^{param_pattern}$", clean_command)
                if m:
                    params.update(m.groupdict())
                    break

        if not params:
            return macro.commands

        resolved = []
        for cmd in macro.commands:
            formatted_cmd = cmd
            for k, v in params.items():
                formatted_cmd = formatted_cmd.replace(f"{{{k}}}", v.strip())
            resolved.append(formatted_cmd)
        return resolved
