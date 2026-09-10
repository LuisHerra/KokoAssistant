import dataclasses
import json
import logging
import os
import time
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclasses.dataclass
class TurnMetrics:
    mode: str
    stt_latency_ms: float = 0.0
    nlu_latency_ms: float = 0.0
    tool_latency_ms: float = 0.0
    total_latency_ms: float = 0.0
    intent: Optional[str] = None
    success: bool = True
    timestamp: float = dataclasses.field(default_factory=time.time)

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "TurnMetrics":
        fields = {f.name for f in dataclasses.fields(cls)}
        filtered = {k: v for k, v in data.items() if k in fields}
        return cls(**filtered)


class TelemetryTracker:
    """
    Tracks and persists per-turn execution latencies and system performance metrics.
    Saves append-only records to ~/.koko/telemetry.jsonl.
    """

    def __init__(self, log_path: Optional[Path] = None, max_in_memory: int = 200):
        if log_path:
            self.log_path = Path(log_path)
        else:
            koko_dir = Path.home() / ".koko"
            koko_dir.mkdir(parents=True, exist_ok=True)
            self.log_path = koko_dir / "telemetry.jsonl"

        self.max_in_memory = max_in_memory
        self.history: List[TurnMetrics] = []
        self._load_recent()

    def _load_recent(self):
        """Loads recent telemetry entries from disk."""
        if not self.log_path.exists():
            return
        try:
            entries = []
            with open(self.log_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            entries.append(TurnMetrics.from_dict(json.loads(line)))
                        except Exception:
                            pass
            self.history = entries[-self.max_in_memory:]
        except Exception as e:
            logger.warning(f"[TelemetryTracker] Failed to load telemetry log: {e}")

    def record_turn(self, metrics: TurnMetrics):
        """Records a turn in memory and appends to persistent storage."""
        self.history.append(metrics)
        if len(self.history) > self.max_in_memory:
            self.history = self.history[-self.max_in_memory:]

        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(metrics.to_dict(), ensure_ascii=False) + "\n")
        except Exception as e:
            logger.error(f"[TelemetryTracker] Failed to persist turn metrics: {e}")

    def get_summary(self) -> dict:
        """Returns comprehensive telemetry statistics."""
        if not self.history:
            return {
                "total_turns": 0,
                "avg_total_latency_ms": 0.0,
                "avg_nlu_latency_ms": 0.0,
                "avg_tool_latency_ms": 0.0,
                "intent_counts": {},
                "success_rate": 100.0,
                "latest_mode": "unknown",
            }

        count = len(self.history)
        avg_total = sum(m.total_latency_ms for m in self.history) / count
        avg_nlu = sum(m.nlu_latency_ms for m in self.history) / count
        avg_tool = sum(m.tool_latency_ms for m in self.history) / count
        success_count = sum(1 for m in self.history if m.success)
        success_rate = (success_count / count) * 100.0

        intent_counts: Dict[str, int] = {}
        for m in self.history:
            it = m.intent or "unknown"
            intent_counts[it] = intent_counts.get(it, 0) + 1

        top_intents = sorted(intent_counts.items(), key=lambda x: x[1], reverse=True)[:5]

        return {
            "total_turns": count,
            "avg_total_latency_ms": round(avg_total, 2),
            "avg_nlu_latency_ms": round(avg_nlu, 2),
            "avg_tool_latency_ms": round(avg_tool, 2),
            "success_rate": round(success_rate, 1),
            "top_intents": dict(top_intents),
            "latest_mode": self.history[-1].mode if self.history else "unknown",
        }

    def get_spoken_summary(self, lang: str = "es") -> str:
        """Generates a natural, spoken summary of system telemetry."""
        summary = self.get_summary()
        total = summary["total_turns"]
        if total == 0:
            return (
                "Aún no tengo datos de telemetría registrados en esta sesión."
                if lang != "en" else
                "I don't have any telemetry data recorded yet in this session."
            )

        avg_lat = summary["avg_total_latency_ms"]
        avg_nlu = summary["avg_nlu_latency_ms"]
        success = summary["success_rate"]
        top = list(summary.get("top_intents", {}).keys())
        top_str = ", ".join(top[:3]) if top else "ninguno"

        if lang == "en":
            return (
                f"System telemetry report: {total} total queries processed with a {success}% success rate. "
                f"Average total latency is {avg_lat:.0f} milliseconds, with {avg_nlu:.0f} milliseconds for intent classification. "
                f"Most frequent commands: {top_str}."
            )
        else:
            return (
                f"Resumen de telemetría: he procesado {total} consultas con una tasa de éxito del {success}%. "
                f"La latencia promedio total es de {avg_lat:.0f} milisegundos, de los cuales {avg_nlu:.0f} milisegundos corresponden a la clasificación NLU. "
                f"Las herramientas más utilizadas han sido: {top_str}."
            )
