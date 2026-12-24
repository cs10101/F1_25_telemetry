import argparse
import socket
import struct
import time
import tkinter as tk
import unittest

import desktop_dashboard as dashboard
import live_telemetry as telemetry


class DecoderTests(unittest.TestCase):
    def test_demo_packets_use_receiver(self):
        packets = dashboard.demo_packets(3.5)
        self.assertEqual([telemetry.parse_packet_header(p) for p in packets],
                         [(29, i, 0) for i in (6, 2, 7, 0)])
        for packet in packets:
            self.assertTrue(telemetry.update_dashboard_from_packet(packet, render=None))
        self.assertEqual(telemetry.state.position, 4)
        self.assertEqual(telemetry.state.sector, 2)
        self.assertEqual(telemetry.state.tyre_compound, "Medium")
        self.assertGreater(telemetry.state.speed, 0)
        self.assertIsNotNone(telemetry.state.world_z)

    def test_f1_25_unsupported_packet_never_uses_legacy_layout(self):
        packet = dashboard.demo_packets(1)[0]
        packet[5], packet[6] = 0, 5
        self.assertIsNone(telemetry.parse_packet_header(packet))

    def test_nonzero_player_index(self):
        car = dashboard.demo_packets(1)[0]
        car[27] = 1
        car[29:29] = bytes(60)
        self.assertTrue(telemetry.update_dashboard_from_packet(car, render=None))
        self.assertGreater(telemetry.state.speed, 0)


class DesktopIntegrationTests(unittest.TestCase):
    def test_loopback_live_and_signal_loss(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No desktop display: {error}")
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        app = dashboard.PitWall(root, argparse.Namespace(
            demo=False, record=False, bind="127.0.0.1", port=port))
        self.addCleanup(app.close)
        self.assertIn("WAITING", app.connection.cget("text"))
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            for lap_time in (1.0, 1.5):
                for packet in dashboard.demo_packets(lap_time):
                    struct.pack_into("<Q", packet, 7, 10)
                    sender.sendto(packet, ("127.0.0.1", port))
        deadline = time.monotonic() + 1
        while app.last_packet is None and time.monotonic() < deadline:
            root.update()
            time.sleep(0.01)
        self.assertIn("LIVE", app.connection.cget("text"))
        self.assertEqual(app.readings["position"].cget("text"), "P4")
        self.assertEqual(app.readings["tyre"].cget("text"), "Medium")
        self.assertGreaterEqual(len(app.track), 2)
        app.last_packet -= 3
        root.after_cancel(app.after)
        app.tick()
        self.assertIn("SIGNAL LOST", app.connection.cget("text"))
        self.assertEqual(app.readings["position"].cget("text"), "P4")
        packet = dashboard.demo_packets(2)[0]
        struct.pack_into("<Q", packet, 7, 11)
        app.receive(packet, time.monotonic())
        self.assertFalse(app.track)
        self.assertIsNone(telemetry.state.position)
