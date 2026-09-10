import os
import shutil
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path

from koko.core.session_manager import SessionManager, Session
from koko.core.telemetry import TelemetryTracker, TurnMetrics
from koko.nlu.intent_parser import IntentParser
from koko.nlu.schemas import IntentType, ParsedIntent
from koko.tools.timer_tool import TimerTool, _compute_next_fire_at
from koko.pipeline.orchestrator import KokoOrchestrator


class TestHighPriorityFeatures(unittest.TestCase):

    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.session_dir = Path(self.test_dir) / "sessions"
        self.telemetry_file = Path(self.test_dir) / "telemetry.jsonl"

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    # ── 1. Session Manager & Multi-Turn Memory ──────────────────────────────
    def test_session_creation_and_persistence(self):
        sm = SessionManager(storage_dir=self.session_dir)
        session = sm.create_session(title="Sesión de prueba")
        self.assertTrue(session.id.startswith("session_"))
        self.assertEqual(session.title, "Sesión de prueba")

        # Add turns
        sm.add_turn("Hola Koko", "¡Hola! ¿En qué puedo ayudarte?")
        sm.add_turn("Explícame qué es Python", "Python es un lenguaje de programación...")

        # Re-instantiate SessionManager and check loaded session
        sm2 = SessionManager(storage_dir=self.session_dir)
        loaded = sm2.get_session(session.id)
        self.assertIsNotNone(loaded)
        self.assertEqual(len(loaded.turns), 2)
        self.assertEqual(loaded.turns[0].user, "Hola Koko")

        # Check LLM history format
        history = sm2.get_history_for_llm(max_turns=5)
        self.assertEqual(len(history), 4)  # 2 user + 2 assistant messages
        self.assertEqual(history[0], {"role": "user", "content": "Hola Koko"})
        self.assertEqual(history[1], {"role": "assistant", "content": "¡Hola! ¿En qué puedo ayudarte?"})

    def test_session_restore_by_date(self):
        sm = SessionManager(storage_dir=self.session_dir)
        s1 = sm.create_session(title="Sesión especial 2026-08-25")
        s1.date_str = "2026-08-25"
        sm._save_session(s1)

        # Restore by explicit ISO date
        restored = sm.restore_session_by_date("2026-08-25")
        self.assertIsNotNone(restored)
        self.assertEqual(restored.id, s1.id)

        # Restore by Spanish date "25 de agosto"
        restored2 = sm.restore_session_by_date("25 de agosto")
        self.assertIsNotNone(restored2)
        self.assertEqual(restored2.id, s1.id)

    # ── 2. NLU Intent Parser for Session Control & Recurrence ─────────────────
    def test_nlu_session_control_patterns(self):
        parser = IntentParser()

        # Create session
        p1 = parser.parse_intent_list("crea una nueva sesión")
        self.assertEqual(len(p1), 1)
        self.assertEqual(p1[0].intent, IntentType.SESSION_CONTROL)
        self.assertEqual(p1[0].parameters.get("action"), "create")

        # Restore session by date
        p2 = parser.parse_intent_list("regresa a la sesión del día 25 de agosto")
        self.assertEqual(len(p2), 1)
        self.assertEqual(p2[0].intent, IntentType.SESSION_CONTROL)
        self.assertEqual(p2[0].parameters.get("action"), "restore")
        self.assertIn("25 de agosto", p2[0].parameters.get("query", ""))

        # List sessions
        p3 = parser.parse_intent_list("lista mis sesiones")
        self.assertEqual(len(p3), 1)
        self.assertEqual(p3[0].intent, IntentType.SESSION_CONTROL)
        self.assertEqual(p3[0].parameters.get("action"), "list")

        # Clear memory
        p4 = parser.parse_intent_list("olvida lo anterior")
        self.assertEqual(len(p4), 1)
        self.assertEqual(p4[0].intent, IntentType.SESSION_CONTROL)
        self.assertEqual(p4[0].parameters.get("action"), "clear_current")

    def test_nlu_recurring_timer_patterns(self):
        parser = IntentParser()

        # Daily alarm
        p1 = parser.parse_intent_list("despiértame todos los días a las 7 de la mañana")
        self.assertEqual(p1[0].intent, IntentType.TIMER_ALARM)
        self.assertEqual(p1[0].parameters.get("type"), "alarm")
        self.assertEqual(p1[0].parameters.get("repeat"), "daily")

        # Contextual reminder
        p2 = parser.parse_intent_list("recuérdame tomar agua a las 8 de la tarde")
        self.assertEqual(p2[0].intent, IntentType.TIMER_ALARM)
        self.assertEqual(p2[0].parameters.get("label"), "tomar agua")

    # ── 3. Timer Tool Recurring Rescheduling ──────────────────────────────────
    def test_recurring_alarm_computation(self):
        now_ts = time.time()
        # Daily: exactly 1 day after
        next_daily = _compute_next_fire_at(now_ts, "daily")
        self.assertAlmostEqual(next_daily - now_ts, 86400, delta=60)

        # Interval: exactly interval_seconds after
        next_interval = _compute_next_fire_at(now_ts, "interval", interval_seconds=7200)
        self.assertAlmostEqual(next_interval - now_ts, 7200, delta=10)

    # ── 4. Persistent Telemetry Tracker ───────────────────────────────────────
    def test_telemetry_persistence_and_spoken_summary(self):
        tracker = TelemetryTracker(log_path=self.telemetry_file)
        tracker.record_turn(TurnMetrics(
            mode="desktop",
            stt_latency_ms=120.0,
            nlu_latency_ms=250.0,
            tool_latency_ms=80.0,
            total_latency_ms=450.0,
            intent="system_action",
            success=True,
        ))
        tracker.record_turn(TurnMetrics(
            mode="desktop",
            stt_latency_ms=100.0,
            nlu_latency_ms=300.0,
            tool_latency_ms=50.0,
            total_latency_ms=450.0,
            intent="timer_alarm",
            success=True,
        ))

        # Re-instantiate to verify disk reading
        tracker2 = TelemetryTracker(log_path=self.telemetry_file)
        summary = tracker2.get_summary()
        self.assertEqual(summary["total_turns"], 2)
        self.assertEqual(summary["avg_total_latency_ms"], 450.0)
        self.assertEqual(summary["success_rate"], 100.0)

        spoken_es = tracker2.get_spoken_summary(lang="es")
        self.assertIn("Resumen de telemetría", spoken_es)
        self.assertIn("450 milisegundos", spoken_es)

        spoken_en = tracker2.get_spoken_summary(lang="en")
        self.assertIn("System telemetry report", spoken_en)

    # ── 5. Orchestrator Session & Telemetry Execution ─────────────────────────
    def test_orchestrator_session_voice_commands(self):
        orchestrator = KokoOrchestrator(play_audio=False)
        # Override session manager storage to test dir
        orchestrator.session_manager = SessionManager(storage_dir=self.session_dir)

        # 1. Create new session
        res1 = orchestrator.process_user_input("crea una nueva sesión")
        self.assertTrue(res1.success)
        self.assertIn("Nueva sesión", res1.result_text)

        # 2. Add queries and test history context accumulation
        res2 = orchestrator.process_user_input("pon el volumen al 50%")
        self.assertTrue(res2.success)
        active_sess = orchestrator.session_manager.get_active_session()
        self.assertEqual(len(active_sess.turns), 2)  # session creation + volume turn

        # 3. Request telemetry summary
        res3 = orchestrator.process_user_input("dime tus estadísticas de telemetría")
        self.assertTrue(res3.success)
        self.assertIn("telemetría", res3.result_text.lower())


if __name__ == "__main__":
    unittest.main()
