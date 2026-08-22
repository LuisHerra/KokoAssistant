import dataclasses
import time
from typing import List, Optional

@dataclasses.dataclass
class TurnMetrics:
    mode: str
    stt_latency_ms: float = 0.0
    nlu_latency_ms: float = 0.0
    tool_latency_ms: float = 0.0
    total_latency_ms: float = 0.0
    intent: Optional[str] = None


class TelemetryTracker:
    """
    Tracks per-turn execution latencies and system performance metrics.
    """

    def __init__(self):
        self.history: List[TurnMetrics] = []

    def record_turn(self, metrics: TurnMetrics):
        self.history.append(metrics)

    def get_summary(self) -> dict:
        if not self.history:
            return {"total_turns": 0, "avg_total_latency_ms": 0.0}

        avg_lat = sum(m.total_latency_ms for m in self.history) / len(self.history)
        return {
            "total_turns": len(self.history),
            "avg_total_latency_ms": round(avg_lat, 2),
            "latest_mode": self.history[-1].mode if self.history else "unknown"
        }
