"""Full-sized binary packet fixtures and actual local desktop UDP integration."""
import argparse
import math
import socket
import struct
import time
import tkinter as tk
import unittest

import desktop_dashboard as dashboard
from telemetry.race_field import RaceField, SIZES, HEADER, CAR_COUNT, LAP_SIZE

GAPS = [0, 4, 8, 12, 16, 20, 24, 28, 32, 38, 42, 46, 50, 54, 58, 62, 66, 70, 74, 78, 82, 86]


def packet(packet_id, uid=42, frame=1, player=3):
    data = bytearray(SIZES[packet_id])
    struct.pack_into("<H", data, 0, 2025)
    data[2], data[5], data[6], data[27], data[28] = 25, 1, packet_id, player, 255
    struct.pack_into("<Q", data, 7, uid)
    struct.pack_into("<I", data, 23, frame)
    return data


def session(uid=42, frame=1, race=15, safety=0):
    data = packet(1, uid, frame)
    struct.pack_into("<H", data, 33, 5000)
    data[35], data[153] = race, safety
    return data


def participants(uid=42, frame=1):
    data = packet(4, uid, frame)
    data[29] = CAR_COUNT
    for i in range(CAR_COUNT):
        offset = 30+i*57
        name = f"Driver D{i+1:02}".encode()
        data[offset+7:offset+7+len(name)] = name
        data[offset+44:offset+48] = bytes((1, 40, 130, 220))
    return data


def laps(uid=42, frame=1, player=3):
    data = packet(2, uid, frame, player)
    for i, gap in enumerate(GAPS):
        offset = HEADER+i*LAP_SIZE
        total = 18000-gap*5000/90
        struct.pack_into("<I", data, offset, 90000)
        struct.pack_into("<ff", data, offset+20, total%5000, total)
        data[offset+32] = i+1
        data[offset+33] = int(total/5000)+1
        data[offset+44] = 4
        data[offset+45] = 2
    return data


class RaceFieldTests(unittest.TestCase):
    def setUp(self):
        self.model = RaceField()

    def load(self):
        self.assertTrue(self.model.ingest(session(), 10))
        self.assertTrue(self.model.ingest(participants(), 10))
        self.assertTrue(self.model.ingest(laps(), 10))

    def test_full_field_and_correct_offsets(self):
        self.load()
        s = self.model.snapshot(10.1)
        self.assertEqual(len(s.cars), 22)
        self.assertEqual(s.track_length, 5000)
        self.assertEqual(s.pace, 90)
        self.assertEqual(s.player, 3)
        self.assertEqual(s.cars[3].position, 4)
        self.assertEqual(s.cars[3].code, "D04")
        self.assertIsNone(s.projection_reason)
        self.assertAlmostEqual(s.cars[0].lap_distance, 3000)
        self.assertLess(s.cars[-1].total_distance, s.cars[0].total_distance)
        self.assertEqual(s.cars[0].colour, "#2882dc")

    def test_partial_and_bad_format_do_not_create_field(self):
        self.assertFalse(self.model.ingest(laps()[:-1], 10))
        self.assertFalse(self.model.snapshot(10.1).cars)
        b = laps()
        struct.pack_into("<H", b, 0, 2026)
        self.assertFalse(self.model.ingest(b, 10))
        self.assertIn("2025", self.model.snapshot(10.1).status)

    def test_stale_and_session_reset(self):
        self.load()
        self.assertFalse(self.model.snapshot(12.1).cars)
        self.model.ingest(laps(uid=43), 13)
        s = self.model.snapshot(13.1)
        self.assertIsNone(s.track_length)
        self.assertEqual(s.cars[3].code, "C04")
        self.assertIn("session", s.projection_reason)
        self.assertFalse(self.model.ingest(laps(uid=42), 13.2))
        self.assertEqual(self.model.snapshot(13.3).uid, 43)

    def test_retired_invalid_and_out_of_order(self):
        self.load()
        b = laps(frame=3)
        b[HEADER+LAP_SIZE*21+45] = 7
        struct.pack_into("<f", b, HEADER+LAP_SIZE*20+24, math.nan)
        self.model.ingest(b, 10.1)
        s = self.model.snapshot(10.2)
        self.assertEqual(len(s.cars), 20)
        self.assertIn("incomplete", s.projection_reason)
        self.assertFalse(self.model.ingest(laps(frame=2), 10.3))
        self.assertEqual(len(self.model.snapshot(10.4).cars), 20)

    def test_safety_car_and_practice(self):
        self.load()
        self.model.ingest(session(frame=2, safety=1), 10.1)
        self.assertIn("safety car",self.model.snapshot(10.2).projection_reason)
        self.model.ingest(session(frame=3,race=1), 10.2)
        self.assertIn("race sessions",self.model.snapshot(10.3).projection_reason)

    def test_no_reference_lap(self):
        self.model.ingest(session(), 10)
        b = laps()
        for i in range(CAR_COUNT):
            struct.pack_into("<I", b, HEADER+i*LAP_SIZE, 0)
        self.model.ingest(b, 10)
        self.assertIn("reference lap", self.model.snapshot(10.1).projection_reason)


class LiveStrategyIntegrationTests(unittest.TestCase):
    def test_real_udp_full_field_to_live_tab(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No desktop display: {error}")
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as probe:
            probe.bind(("127.0.0.1",0))
            port = probe.getsockname()[1]
        app = dashboard.PitWall(root, argparse.Namespace(demo=False, record=False, bind="127.0.0.1", port=port))
        self.addCleanup(app.close)
        app.show_tab("strategy")
        root.update()
        view = app.strategy_view
        self.assertEqual(len(view.table.get_children()),0)
        self.assertEqual(view.rank_text.cget("text"), "—")
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sender:
            for pkt in (session(),participants(),laps()):
                sender.sendto(pkt,("127.0.0.1",port))
        deadline = time.monotonic()+1.5
        while len(view.table.get_children()) != 22 and time.monotonic()<deadline:
            root.update()
            time.sleep(.015)
        self.assertEqual(len(view.table.get_children()),22)
        self.assertEqual(view.selected.get(),"D04")
        self.assertEqual(view.rank_text.cget("text"),"P4  →  P9")
        self.assertGreater(len(view.canvas.find_all()),45)
        self.assertIn("LIVE",app.connection.cget("text"))
        view.loss.set(0)
        view.refresh()
        self.assertEqual(view.rank_text.cget("text"),"P4  →  P4")
        # Changing selection and having no pit estimate before a valid lap.
        view.selected.set("D01")
        view.refresh()
        self.assertEqual(view.rank_text.cget("text"),"P1  →  P1")
        app.race_field.last_lap_packet -= 3
        view.render(time.monotonic(),force=True)
        self.assertFalse(view.table.get_children())
        self.assertIn("signal lost", view.field_badge.cget("text"))
        app.show_tab("live")
        app.show_tab("analysis")
        root.update()
