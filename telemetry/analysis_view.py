"""In-memory session analysis for the desktop Pit Wall."""
from collections import deque
from dataclasses import dataclass
import math
import tkinter as tk
from tkinter import ttk

BG, CARD, EDGE = "#0a0e15", "#111925", "#263347"
WHITE, MUTE, RED, GREEN, BLUE = "#f2f5fa", "#a7b4c7", "#ff5867", "#4fe0a6", "#61adff"
WINDOW = 12


@dataclass(frozen=True)
class Lap:
    number: int
    milliseconds: int
    invalid: bool


def lap_time(ms):
    return f"{ms // 60000}:{(ms % 60000) / 1000:06.3f}"


class SessionAnalysis:
    def __init__(self):
        self.reset()

    def reset(self):
        self.samples = deque(maxlen=240)
        self.laps = {}
        self.current_lap = None
        self.current_invalid = False

    def add_controls(self, now, *values):
        if all(isinstance(v, (int, float)) and math.isfinite(v) for v in values):
            throttle, brake, steer = values
            self.samples.append((now, max(0, min(1, throttle)), max(0, min(1, brake)),
                                 max(-1, min(1, steer))))

    def expire(self, now):
        while self.samples and now - self.samples[0][0] > WINDOW:
            self.samples.popleft()

    def observe_lap(self, current, last_ms, invalid):
        if not current or current == 255:
            return
        previous = self.current_lap
        if previous == current:
            self.current_invalid |= bool(invalid)
            return
        if previous is not None and current == previous + 1 and last_ms and last_ms > 0:
            self.laps[previous] = Lap(previous, last_ms, self.current_invalid)
        elif previous is not None and current < previous:
            # A rewind must not retain laps beyond the rewind point.
            self.laps = {n: lap for n, lap in self.laps.items() if n < current}
        self.current_lap = current
        self.current_invalid = bool(invalid)

    @property
    def best(self):
        return min((lap for lap in self.laps.values() if not lap.invalid),
                   key=lambda lap: (lap.milliseconds, lap.number), default=None)


class AnalysisView(tk.Frame):
    def __init__(self, master, model):
        super().__init__(master, bg=BG)
        self.model = model
        self.last_render = -math.inf
        self.table_key = None
        for col in range(2):
            self.columnconfigure(col, weight=1, uniform="plots")
        for row in range(2):
            self.rowconfigure(row, weight=1, uniform="plots", minsize=190)
        pedals = self.panel("PEDAL INPUTS  /  LAST 12 S", 0, 0)
        self.legend(pedals, (("Throttle", GREEN), ("Brake", RED)))
        self.pedals = self.canvas(pedals)
        steering = self.panel("STEERING  /  LAST 12 S", 0, 1)
        self.legend(steering, (("Left  −100%   |   Right  +100%", BLUE),))
        self.steer = self.canvas(steering)
        pace = self.panel("LAP PACE  /  LAST 12 COMPLETED", 1, 0)
        self.legend(pace, (("Timed", BLUE), ("Best", GREEN), ("Invalid", RED)))
        self.pace = self.canvas(pace)
        lap_panel = self.panel("COMPLETED LAPS", 1, 1)
        self.summary = self.label(lap_panel, "No laps captured yet")
        self.summary.pack(fill="x", padx=12, pady=(0, 5))
        box = tk.Frame(lap_panel, bg=CARD)
        box.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        style = ttk.Style(self)
        style.configure("Pit.Treeview", background=CARD, foreground=WHITE,
                        fieldbackground=CARD, rowheight=23, borderwidth=0)
        style.configure("Pit.Treeview.Heading", font=("Helvetica", 10, "bold"))
        self.table = ttk.Treeview(box, columns=("lap", "time", "delta", "status"),
                                  show="headings", height=5, style="Pit.Treeview")
        for key, title, width in (("lap", "Lap", 44), ("time", "Time", 83),
                                  ("delta", "To best", 72), ("status", "Status", 70)):
            self.table.heading(key, text=title)
            self.table.column(key, width=width, minwidth=width, anchor="center")
        self.table.tag_configure("best", foreground=GREEN)
        self.table.tag_configure("invalid", foreground=RED)
        scroll = ttk.Scrollbar(box, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.table.pack(side="left", fill="both", expand=True)

    @staticmethod
    def label(parent, text, colour=MUTE, bold=False):
        return tk.Label(parent, text=text, bg=CARD, fg=colour, anchor="w",
                        font=("Helvetica", 10, "bold" if bold else "normal"))

    def panel(self, title, row, col):
        card = tk.Frame(self, bg=CARD, highlightbackground=EDGE, highlightthickness=1)
        card.grid(row=row, column=col, sticky="nsew", padx=6, pady=6)
        self.label(card, title, WHITE, True).pack(fill="x", padx=12, pady=(10, 3))
        return card

    def legend(self, parent, items):
        legend = tk.Frame(parent, bg=CARD)
        legend.pack(fill="x", padx=12)
        for text, colour in items:
            self.label(legend, "●  " + text, colour).pack(side="left", padx=(0, 12))

    @staticmethod
    def canvas(parent):
        graph = tk.Canvas(parent, bg=CARD, highlightthickness=0, height=70)
        graph.pack(fill="both", expand=True, padx=9, pady=(2, 8))
        return graph

    @staticmethod
    def axes(c, labels, low, high, left=43):
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if w < left + 30 or h < 45:
            return None
        right, top, bottom = w - 11, 9, h - 20
        def y(value):
            return bottom - (bottom - top) * (value - low) / (high - low)
        for value, label in labels:
            yy = y(value)
            c.create_line(left, yy, right, yy, fill=EDGE)
            c.create_text(left - 5, yy, text=label, anchor="e", fill=MUTE,
                          font=("Helvetica", 9))
        return left, right, bottom, y

    def draw_inputs(self, c, now, series, low, high):
        axes = self.axes(c, [(v, (f"{v:+.0%}" if low < 0 and v else f"{v:.0%}"))
                            for v in (low, (low + high) / 2, high)], low, high)
        if axes is None:
            return
        left, right, bottom, y = axes
        c.create_text(left, bottom + 12, text="−12 s", anchor="w", fill=MUTE)
        c.create_text(right, bottom + 12, text="Now", anchor="e", fill=MUTE)
        if not self.model.samples:
            c.create_text((left + right) / 2, bottom / 2, text="Waiting for driver inputs", fill=MUTE)
            return
        def draw_segment(points, colour):
            if len(points) > 2:
                c.create_line(*points, fill=colour, width=2)
            elif points:
                x, yy = points
                c.create_oval(x-2, yy-2, x+2, yy+2, fill=colour, outline="")
        for index, colour in series:
            points, prev = [], None
            for entry in self.model.samples:
                age = now - entry[0]
                if age > WINDOW:
                    continue
                if prev is not None and entry[0] - prev > 0.5:
                    draw_segment(points, colour)
                    points = []
                points.extend((right - (right - left) * age / WINDOW, y(entry[index])))
                prev = entry[0]
            draw_segment(points, colour)

    def draw_pace(self, laps, best):
        c = self.pace
        c.delete("all")
        if not laps:
            c.create_text(c.winfo_width() / 2, c.winfo_height() / 2,
                          text="Cross the start/finish line to add lap times", fill=MUTE)
            return
        values = [lap.milliseconds / 1000 for lap in laps]
        margin = max(0.35, (max(values) - min(values)) * .14)
        low, high = min(values) - margin, max(values) + margin
        axes = self.axes(c, [(v, f"{v:.1f} s") for v in (low, (low+high)/2, high)],
                         low, high, left=59)
        if not axes:
            return
        left, right, bottom, y = axes
        spacing = (right - left) / len(laps)
        points = [(left + (i + .5) * spacing, y(value)) for i, value in enumerate(values)]
        for i in range(1, len(points)):
            if not (laps[i-1].invalid or laps[i].invalid):
                c.create_line(*points[i-1], *points[i], fill=BLUE, width=2)
        for lap, (x, yy) in zip(laps, points):
            color = RED if lap.invalid else GREEN if lap == best else BLUE
            c.create_oval(x-4, yy-4, x+4, yy+4, fill=color, outline="")
            c.create_text(x, bottom + 12, text=str(lap.number), fill=MUTE,
                          font=("Helvetica", 9))

    def render(self, now, force=False):
        if not force and now - self.last_render < .12:
            return
        self.last_render = now
        laps = tuple(self.model.laps[n] for n in sorted(self.model.laps))
        best = self.model.best
        if self.table_key != laps:
            self.table_key = laps
            rows = self.table.get_children()
            if rows:
                self.table.delete(*rows)
            for lap in reversed(laps):
                tag = "invalid" if lap.invalid else "best" if lap == best else "timed"
                delta = (f"+{(lap.milliseconds - best.milliseconds) / 1000:.3f} s"
                         if best is not None and not lap.invalid else "—")
                self.table.insert("", "end", values=(lap.number, lap_time(lap.milliseconds),
                                  delta, tag.title()), tags=(tag,))
            best_text = f"Best {lap_time(best.milliseconds)}  /  Lap {best.number}" if best else "No valid time yet"
            self.summary.configure(text=f"{len(laps)} captured  •  {best_text}" if laps else "No laps captured yet")
        self.draw_inputs(self.pedals, now, ((1, GREEN), (2, RED)), 0, 1)
        self.draw_inputs(self.steer, now, ((3, BLUE),), -1, 1)
        self.draw_pace(laps[-12:], best)
