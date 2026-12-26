import argparse
import tkinter as tk
import unittest
from unittest.mock import patch
import desktop_dashboard as dashboard
from telemetry.circle_of_doom import FIELD, project, ring_point, LAP_TIME


class ProjectionTests(unittest.TestCase):
    def test_zero_loss_keeps_position(self):
        for i, d in enumerate(FIELD, 1):
            self.assertEqual(project(FIELD, d.code, 0).rank, i)

    def test_pit_window(self):
        p = project(FIELD, "HAM", 22)
        self.assertEqual((p.rank, p.ahead.code, p.behind.code), (9, "SAI", "ALB"))
        self.assertAlmostEqual(p.gap_ahead, 3.5)
        self.assertAlmostEqual(p.gap_behind, 2.8)
        self.assertEqual(len(p.passed), 5)

    def test_wrap_not_used_for_rank(self):
        self.assertEqual(project(FIELD, "BOT", 40).rank, 22)
        a, b = ring_point(0, 0, 10, -2), ring_point(0, 0, 10, LAP_TIME-2)
        for x, y in zip(a, b):
            self.assertAlmostEqual(x, y)

    def test_exact_tie_and_invalid_loss(self):
        self.assertEqual(project(FIELD, "HAM", 3.8).rank, 5)
        with self.assertRaises(ValueError):
            project(FIELD, "HAM", -1)


class RecorderResolutionTests(unittest.TestCase):
    def setUp(self):
        t = dashboard.telemetry
        self.saved = (dict(t.state.__dict__), dict(t.latest_lap), t.previous_lap_distance)
        self.addCleanup(self.restore)

    def restore(self):
        t = dashboard.telemetry
        state, lap, distance = self.saved
        t.state.__dict__.clear()
        t.state.__dict__.update(state)
        t.latest_lap.clear()
        t.latest_lap.update(lap)
        t.previous_lap_distance = distance

    def test_quiet_listener_records_when_started(self):
        packet = dashboard.demo_packets(1)[1]
        with patch.object(dashboard.telemetry.recorder, "writer", object()), \
             patch.object(dashboard.telemetry.recorder, "record") as record:
            self.assertTrue(dashboard.telemetry.update_dashboard_from_packet(packet, render=None))
            record.assert_called_once()

    def test_demo_does_not_use_terminal_recorder(self):
        packet = dashboard.demo_packets(1)[1]
        with patch.object(dashboard.telemetry.recorder, "writer", None), \
             patch.object(dashboard.telemetry.recorder, "record") as record:
            self.assertTrue(dashboard.telemetry.update_dashboard_from_packet(packet, render=None))
            record.assert_not_called()


class DemoIntegrationTests(unittest.TestCase):
    def test_strategy_tab_and_controls(self):
        try:
            root = tk.Tk()
        except tk.TclError as e:
            self.skipTest(str(e))
        app = dashboard.PitWall(root, argparse.Namespace(demo=True, record=False, bind="127.0.0.1", port=20777))
        self.addCleanup(app.close)
        app.show_tab("strategy")
        root.update()
        v = app.strategy_view
        self.assertIsNone(app.sock)
        self.assertIsNone(app.csv)
        self.assertIsNone(dashboard.telemetry.recorder.writer)
        self.assertEqual(len(v.table.get_children()), 22)
        self.assertEqual(v.rank_text.cget("text"), "P4  →  P9")
        self.assertGreater(len(v.canvas.find_all()), 40)
        v.loss.set(0)
        v.refresh()
        self.assertEqual(v.rank_text.cget("text"), "P4  →  P4")
        v.toggle()
        self.assertFalse(v.running)
        app.show_tab("analysis")
        app.show_tab("live")
        root.update()
