"""F1 25 Pit Wall: standalone desktop interface for live UDP telemetry."""
import argparse
from collections import deque
import math
import socket
import struct
import time
import tkinter as tk

import live_telemetry as telemetry
from telemetry.analysis_view import AnalysisView, SessionAnalysis
from telemetry.circle_of_doom import CircleOfDoomView, LiveCircleOfDoomView
from telemetry.race_field import RaceField

BG, CARD, EDGE = "#0a0e15", "#111925", "#263347"
WHITE, MUTE, RED, GREEN, BLUE = "#f2f5fa", "#a7b4c7", "#ff5867", "#4fe0a6", "#61adff"


def demo_packets(t):
    """Generate sample F1 25 packets without binding the live UDP port."""
    a = t / 9 * math.tau
    speed = int(224 + 69 * math.sin(2 * a))
    lap_number = int(t / 9) + 1
    def packet(packet_id, size):
        data = bytearray(29 + size)
        struct.pack_into("<H", data, 0, 2025)
        data[2], data[5], data[6], data[28] = 25, 1, packet_id, 255
        return data

    car = packet(6, 60)
    throttle = 0.55 + 0.42 * math.sin(2 * a)
    brake = max(0, -math.cos(2 * a)) * 0.8
    struct.pack_into("<HfffxbHB", car, 29, speed, throttle,
                     math.sin(a) * 0.38, brake, min(8, speed // 42 + 1),
                     10400 + int(1700 * math.sin(6 * a)), int(speed > 270))
    lap = packet(2, 57)
    lap_times = (83524, 82750, 84160, 81900)
    previous_ms = lap_times[(lap_number - 2) % len(lap_times)] if lap_number > 1 else 0
    current_ms = int((t % 9) / 9 * lap_times[(lap_number - 1) % len(lap_times)])
    struct.pack_into("<II", lap, 29, previous_ms, current_ms)
    lap[29 + 37] = int(lap_number % 4 == 3 and (t % 9) > 4)
    struct.pack_into("<H", lap, 29 + 14, 431)
    struct.pack_into("<H", lap, 29 + 17, 2670)
    struct.pack_into("<f", lap, 29 + 20, t % 9 / 9 * 5200)
    lap[29 + 32], lap[29 + 33], lap[29 + 36] = 4, lap_number % 255, int(t % 9 / 3)
    status = packet(7, 55)
    status[29 + 26], status[29 + 27] = 17, lap_number % 255
    motion = packet(0, 60)
    x = 450 * math.cos(a) + 75 * math.sin(2 * a)
    z = 250 * math.sin(a) + 48 * math.cos(3 * a)
    struct.pack_into("<fff", motion, 29, x, 0, z)
    return car, lap, status, motion


class PitWall:
    def __init__(self, root, args):
        self.root, self.args = root, args
        self.sock, self.after, self.csv = None, None, None
        self.started, self.last_packet = time.monotonic(), None
        self.speeds, self.track = deque(maxlen=200), deque(maxlen=5000)
        self.readings, self.bars = {}, {}
        self.error = None
        self.analysis = SessionAnalysis()
        self.race_field = RaceField()
        self.active_tab = "live"
        self.session_uid = None
        root.title("F1 25 • Pit Wall")
        root.geometry("1080x730")
        root.minsize(840, 630)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.build()
        self.last_speed_sample = None
        if not args.demo:
            try:
                self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                self.sock.bind((args.bind, args.port))
                self.sock.setblocking(False)
                if args.record:
                    self.csv = telemetry.SessionRecorder()
                    self.csv.start()
            except OSError as error:
                self.error = str(error)
                if self.sock is not None:
                    self.sock.close()
                    self.sock = None
                if self.csv is not None:
                    self.csv.stop()
                    self.csv = None
        self.tick()

    @staticmethod
    def label(parent, text="", size=11, colour=MUTE, bold=False, bg=CARD):
        return tk.Label(parent, text=text, bg=bg, fg=colour, anchor="w",
                        font=("Helvetica", size, "bold" if bold else "normal"))

    def card(self, parent, title, row, col, span=1):
        frame = tk.Frame(parent, bg=CARD, highlightbackground=EDGE, highlightthickness=1)
        frame.grid(row=row, column=col, columnspan=span, sticky="nsew", padx=6, pady=6)
        self.label(frame, title, 10, MUTE, True).pack(fill="x", padx=16, pady=(12, 4))
        return frame

    def value(self, parent, key, size=22, colour=WHITE):
        self.readings[key] = self.label(parent, "—", size, colour, True)
        self.readings[key].pack(fill="x", padx=16)

    def build(self):
        head = tk.Frame(self.root, bg=BG)
        head.pack(fill="x", padx=26, pady=(17, 7))
        self.label(head, "F1 25  /  LIVE TELEMETRY", 10, RED, True, BG).pack(anchor="w")
        self.label(head, "PIT WALL", 27, WHITE, True, BG).pack(side="left")
        self.connection = self.label(head, size=11, bold=True, bg=BG)
        self.connection.pack(side="right")
        nav = tk.Frame(self.root, bg=BG)
        nav.pack(fill="x", padx=26, pady=(0, 3))
        self.tab_buttons = {}
        tabs = [("live", "Live"), ("analysis", "Analysis")]
        tabs.append(("strategy", "Circle of Doom"))
        for key, text in tabs:
            button = tk.Button(nav, text=text, width=15 if key == "strategy" else 11,
                               command=lambda key=key: self.show_tab(key))
            button.pack(side="left", padx=(0, 8))
            self.tab_buttons[key] = button
        content = tk.Frame(self.root, bg=BG)
        content.pack(fill="both", expand=True, padx=20, pady=(0, 8))
        content.columnconfigure(0, weight=1)
        content.rowconfigure(0, weight=1)
        body = self.live_view = tk.Frame(content, bg=BG)
        body.grid(row=0, column=0, sticky="nsew")
        self.analysis_view = AnalysisView(content, self.analysis)
        self.analysis_view.grid(row=0, column=0, sticky="nsew")
        self.strategy_view = (CircleOfDoomView(content) if self.args.demo else
                              LiveCircleOfDoomView(content, self.race_field))
        self.strategy_view.grid(row=0, column=0, sticky="nsew")
        self.show_tab("live")
        for i in range(4):
            body.columnconfigure(i, weight=1, uniform="cols")
        body.rowconfigure(0, minsize=102)
        body.rowconfigure(1, minsize=145)
        body.rowconfigure(2, weight=1, minsize=165)
        for col, (title, key, accent) in enumerate((
            ("SPEED  /  KM/H", "speed", WHITE), ("GEAR", "gear", RED),
            ("ENGINE  /  RPM", "rpm", WHITE), ("RACE POSITION", "position", BLUE)
        )):
            self.value(self.card(body, title, 0, col), key, 31, accent)

        timing = self.card(body, "LAP TIMING", 1, 0, 2)
        rows = tk.Frame(timing, bg=CARD)
        rows.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        for col in range(3):
            rows.columnconfigure(col, weight=1, uniform="timing")
        for i, (title, key) in enumerate((
            ("Current lap", "current"), ("Last lap", "last"), ("Lap / sector", "lap"),
            ("Gap ahead", "ahead"), ("Gap to leader", "leader"), ("Lap validity", "valid")
        )):
            entry = tk.Frame(rows, bg=CARD)
            entry.grid(row=i // 3, column=i % 3, sticky="ew", pady=3)
            self.label(entry, title, 9).pack(fill="x")
            self.readings[key] = self.label(entry, "—", 13, WHITE, True)
            self.readings[key].pack(fill="x")
        inputs = self.card(body, "DRIVER INPUTS", 1, 2)
        for title, key, color in (("Throttle", "throttle", GREEN), ("Brake", "brake", RED),
                                  ("Steering", "steering", BLUE)):
            row = tk.Frame(inputs, bg=CARD)
            row.pack(fill="x", padx=16)
            self.label(row, title, 9).pack(side="left")
            self.readings[key] = self.label(row, "—", 9, WHITE)
            self.readings[key].pack(side="right")
            bar = tk.Canvas(inputs, bg=EDGE, height=4, highlightthickness=0)
            bar.pack(fill="x", padx=16, pady=(0, 3))
            self.bars[key] = (bar, color)
        condition = self.card(body, "CAR STATUS", 1, 3)
        self.value(condition, "tyre", 18)
        self.value(condition, "tyre_age", 10, MUTE)
        self.value(condition, "drs", 15, GREEN)
        for col, (title, attr) in enumerate((("TRACK TRACE  /  DRIVEN PATH", "map"),
                                              ("SPEED HISTORY  /  LAST 10 S", "chart"))):
            holder = self.card(body, title, 2, col * 2, 2)
            canvas = tk.Canvas(holder, bg=CARD, highlightthickness=0)
            canvas.pack(fill="both", expand=True, padx=15, pady=(0, 12))
            setattr(self, attr, canvas)
        self.footer = self.label(self.root, size=10, bg=BG)
        self.footer.pack(fill="x", padx=26, pady=(0, 13))

    def show_tab(self, name):
        self.active_tab = name
        view = {"live": self.live_view, "analysis": self.analysis_view}[name] if name != "strategy" else self.strategy_view
        view.tkraise()
        for key, button in self.tab_buttons.items():
            button.configure(relief="sunken" if key == name else "raised")
        if name == "analysis":
            self.analysis_view.render(time.monotonic(), force=True)
        elif name == "strategy":
            self.strategy_view.render(time.monotonic(), force=True)

    def clear_session(self):
        # A new game session must not inherit values or a track from the last one.
        telemetry.latest_car.clear()
        telemetry.latest_lap.clear()
        telemetry.latest_status.clear()
        state = type(telemetry.state)()
        telemetry.state.__dict__.update(state.__dict__)
        telemetry.previous_lap_distance = None
        self.track.clear()
        self.speeds.clear()
        self.analysis.reset()
        self.last_speed_sample = None
        if self.csv is not None:
            self.csv.initial_lap = None
            self.csv.recording_started = False

    def receive(self, data, now):
        # The field receives whole session/participant/lap packets, including
        # packet IDs which the existing single-player decoder does not use.
        if not self.args.demo:
            self.race_field.ingest(data, now)
            if data[:2] == b"\xea\x07":
                return  # 2026 layouts are not the existing 2025 UDP format.
        # Only actual decoded player packets refresh the connection indicator.
        header = telemetry.parse_packet_header(data)
        if header is None:
            return
        size, packet_id, _ = header
        if size == 29 and data[:2] == b"\xe9\x07":
            uid = struct.unpack_from("<Q", data, 7)[0]
            if self.session_uid is not None and uid != self.session_uid:
                self.clear_session()
            self.session_uid = uid
        if not telemetry.update_dashboard_from_packet(data, render=None):
            return
        self.last_packet = now
        s = telemetry.state
        if packet_id == telemetry.MOTION_PACKET_ID:
            point = (s.world_x, s.world_z)
            if all(math.isfinite(v) for v in point):
                if not self.track or math.dist(self.track[-1], point) > 700:
                    self.track.clear()
                    self.track.append(point)
                elif math.dist(self.track[-1], point) >= 2:
                    self.track.append(point)
        elif packet_id == telemetry.CAR_TELEMETRY_PACKET_ID:
            self.last_speed_sample = now
        elif packet_id == telemetry.LAP_DATA_PACKET_ID:
            self.analysis.observe_lap(s.lap, s.last_lap_ms, s.lap_invalid)
            if self.csv is not None:
                self.csv.record(s)

    def tick(self):
        self.after = None
        now = time.monotonic()
        if self.args.demo:
            for data in demo_packets(now - self.started):
                self.receive(data, now)
        elif self.sock is not None:
            # Limit work per frame to keep the UI responsive if packets arrive in bursts.
            for _ in range(250):
                try:
                    data, _ = self.sock.recvfrom(65535)
                    self.receive(data, now)
                except BlockingIOError:
                    break
                except OSError as error:
                    self.error = str(error)
                    self.sock.close()
                    self.sock = None
                    break
        active = self.last_packet is not None and now - self.last_packet < 2
        if self.last_speed_sample == now and telemetry.state.speed is not None:
            s = telemetry.state
            self.speeds.append((now, s.speed))
            self.analysis.add_controls(now, s.throttle, s.brake, s.steering)
        self.analysis.expire(now)
        while self.speeds and now - self.speeds[0][0] > 10:
            self.speeds.popleft()
        self.render(now, active)
        self.after = self.root.after(67, self.tick)

    def render(self, now, active):
        if self.error:
            label, color = "●  UDP ERROR", RED
            footer = self.error + "  |  Close any other listener on this port, then relaunch."
        elif self.args.demo:
            label, color = "●  DEMO DATA", BLUE
            footer = "Simulated data only  •  Launch without --demo for live PS5 telemetry"
        else:
            label, color = (("●  LIVE", GREEN) if active else
                             ("●  SIGNAL LOST", RED) if self.last_packet else
                             ("●  WAITING FOR F1 25", MUTE))
            footer = f"UDP  {self.args.bind}:{self.args.port}  •  F1 25"
            if self.csv is not None:
                footer += f"  •  CSV: {self.csv.file_path.name}"
            if self.last_packet and not active:
                footer += "  •  Showing last received values"
        self.connection.configure(text=label, fg=color)
        self.footer.configure(text=footer)
        s = telemetry.state
        lap = telemetry.latest_lap
        car = telemetry.latest_car
        gear = {-1: "R", 0: "N"}.get(s.gear, s.gear)
        items = dict(speed=s.speed, gear=gear, rpm=None if s.rpm is None else f"{s.rpm:,}",
                     position=f"P{s.position}" if s.position else None,
                     current=lap.get("current_time"), last=lap.get("last_lap"),
                     lap=f"{s.lap}  /  S{s.sector}" if s.lap and s.sector else None,
                     ahead=lap.get("gap_ahead"), leader=lap.get("gap_leader"),
                     valid=("Invalid" if s.lap_invalid else "Valid") if lap else None,
                     throttle=car.get("throttle"), brake=car.get("brake"),
                     steering=car.get("steering"), tyre=s.tyre_compound,
                     tyre_age=f"{s.tyre_age} laps old" if s.tyre_age is not None else None,
                     drs=f"DRS  {car['drs']}" if "drs" in car else None)
        for key, value in items.items():
            self.readings[key].configure(text="—" if value is None else str(value))
        self.readings["drs"].configure(fg=GREEN if s.drs else MUTE)
        self.readings["valid"].configure(fg=RED if s.lap_invalid else WHITE)
        for key, (bar, colour) in self.bars.items():
            bar.delete("all")
            v = getattr(s, key)
            w = bar.winfo_width()
            if v is not None and math.isfinite(v):
                if key == "steering":
                    bar.create_rectangle(w / 2, 0, w * (1 + max(-1, min(1, v))) / 2,
                                         4, fill=colour, width=0)
                    bar.create_line(w / 2, 0, w / 2, 4, fill=WHITE)
                else:
                    bar.create_rectangle(0, 0, w * max(0, min(1, v)), 4, fill=colour, width=0)
        if self.active_tab == "analysis":
            self.analysis_view.render(now)
        elif self.active_tab == "strategy":
            self.strategy_view.render(now)
        else:
            self.draw_track()
            self.draw_speed(now)

    def draw_track(self):
        c = self.map
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if len(self.track) < 2:
            c.create_text(w / 2, h / 2, text="Drive to draw the track trace", fill=MUTE)
            return
        xs, zs = zip(*self.track)
        xmin, xmax, zmin, zmax = min(xs), max(xs), min(zs), max(zs)
        scale = min(max(w - 30, 1) / max(xmax - xmin, 1),
                    max(h - 25, 1) / max(zmax - zmin, 1))
        points = []
        for x, z in self.track:
            points.extend((w / 2 + (x - (xmin + xmax) / 2) * scale,
                           h / 2 - (z - (zmin + zmax) / 2) * scale))
        c.create_line(*points, fill=EDGE, width=7)
        c.create_line(*points, fill=BLUE, width=2)
        x, y = points[-2:]
        c.create_oval(x - 5, y - 5, x + 5, y + 5, fill=RED, outline=WHITE)

    def draw_speed(self, now):
        c = self.chart
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        x0, y0, y1 = 32, 12, h - 19
        top = max(360, max((n for _, n in self.speeds), default=0))
        for level in (0, 120, 240, 360):
            y = y1 - (y1 - y0) * level / top
            c.create_line(x0, y, w - 3, y, fill=EDGE)
            c.create_text(x0 - 5, y, text=str(level), anchor="e", fill=MUTE,
                          font=("Helvetica", 9))
        c.create_text(x0, h - 5, text="−10 s", anchor="w", fill=MUTE)
        c.create_text(w - 3, h - 5, text="Now", anchor="e", fill=MUTE)
        if len(self.speeds) >= 2:
            points = []
            for t, speed in self.speeds:
                points.extend((x0 + (w - x0 - 3) * (1 - (now - t) / 10),
                               y1 - (y1 - y0) * speed / top))
            c.create_line(*points, fill=GREEN, width=2)
        else:
            c.create_text(w / 2, h / 2, text="Waiting for speed samples", fill=MUTE)

    def close(self):
        if self.after is not None:
            self.root.after_cancel(self.after)
        if self.sock is not None:
            self.sock.close()
        try:
            if self.csv is not None:
                self.csv.stop()
        finally:
            self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Show simulated data without the game")
    parser.add_argument("--port", type=int, default=telemetry.UDP_PORT, help="UDP port (default: 20777)")
    parser.add_argument("--bind", default=telemetry.UDP_IP, help="IP address to listen on")
    parser.add_argument("--record", action="store_true", help="Save a session CSV on live runs")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be from 1 to 65535")
    if args.demo and args.record:
        parser.error("--record is for live sessions only")
    try:
        root = tk.Tk()
    except tk.TclError as error:
        parser.exit(1, f"Could not open a desktop window: {error}\nRun this on your desktop, not in a headless SSH session.\n")
    PitWall(root, args)
    root.mainloop()


if __name__ == "__main__":
    main()
