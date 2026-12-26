"""Circle of Doom: a simulated, time-equivalent pit strategy preview.

The ring shows simultaneous positions at equal lap pace. The ghost subtracts
the estimated pit loss from the selected driver's phase; it is not a literal
pit-exit location. Rank is computed from unwrapped gaps, never ring order.
"""
from dataclasses import dataclass
import math
import time
import tkinter as tk
from tkinter import ttk

BG, CARD, EDGE = "#0a0e15", "#111925", "#263347"
WHITE, MUTE, RED, GREEN, BLUE = "#f2f5fa", "#a7b4c7", "#ff5867", "#4fe0a6", "#61adff"
GOLD = "#f7c56b"
LAP_TIME = 90.0


@dataclass(frozen=True)
class Driver:
    code: str
    gap: float
    colour: str


# Deliberately fictional timing snapshot; names are illustrative, not results.
FIELD = tuple(Driver(*row) for row in (
    ("NOR", 0.0, "#ff8700"), ("VER", 3.8, "#5579f7"),
    ("LEC", 7.6, "#e94b49"), ("HAM", 11.0, "#e94b49"),
    ("PIA", 14.8, "#ff8700"), ("RUS", 18.5, "#2bdbcc"),
    ("ANT", 22.0, "#2bdbcc"), ("ALO", 25.7, "#37b891"),
    ("SAI", 29.5, "#5b9cfb"), ("ALB", 35.8, "#5b9cfb"),
    ("GAS", 39.1, "#ee83bc"), ("BEA", 43.4, "#becbd6"),
    ("OCO", 47.7, "#becbd6"), ("STR", 51.3, "#37b891"),
    ("HUL", 55.0, "#b7c6dc"), ("BOR", 58.9, "#b7c6dc"),
    ("HAD", 62.4, "#5579f7"), ("LAW", 66.0, "#9ab5ff"),
    ("COL", 70.0, "#ee83bc"), ("LIN", 73.7, "#9ab5ff"),
    ("PER", 77.7, "#c0b9d8"), ("BOT", 81.8, "#c0b9d8"),
))


@dataclass(frozen=True)
class Projection:
    rank: int
    target_gap: float
    ahead: Driver | None
    behind: Driver | None
    gap_ahead: float | None
    gap_behind: float | None
    passed: tuple[str, ...]


def project(field, selected, loss):
    """Equal-pace, same-lap estimate; ties count conservatively against us."""
    if not math.isfinite(loss) or loss < 0:
        raise ValueError("Pit loss must be finite and nonnegative")
    driver = next(d for d in field if d.code == selected)
    target = driver.gap + loss
    others = sorted((d for d in field if d != driver), key=lambda d: d.gap)
    ahead = [d for d in others if d.gap <= target + 1e-9]
    behind = [d for d in others if d.gap > target + 1e-9]
    a, b = ahead[-1] if ahead else None, behind[0] if behind else None
    return Projection(len(ahead) + 1, target, a, b,
                      target - a.gap if a else None, b.gap - target if b else None,
                      tuple(d.code for d in ahead if d.gap > driver.gap))


def ring_point(cx, cy, radius, phase):
    angle = math.tau * (phase % LAP_TIME) / LAP_TIME - math.pi / 2
    return cx + radius * math.cos(angle), cy + radius * math.sin(angle)


class CircleOfDoomView(tk.Frame):
    def __init__(self, master, live=False):
        super().__init__(master, bg=BG)
        self.started = time.monotonic()
        self.last_render = -math.inf
        self.phase = 28.0
        self.phase_at = self.started
        self.running = True
        self.selected = tk.StringVar(self, "" if live else "HAM")
        self.loss = tk.DoubleVar(self, 22.0)
        self.columnconfigure(0, weight=3)
        self.columnconfigure(1, weight=2, minsize=292)
        self.rowconfigure(1, weight=1)
        top = tk.Frame(self, bg=BG)
        top.grid(row=0, column=0, columnspan=2, sticky="ew", padx=8, pady=(4, 5))
        self.label(top, "RACE STRATEGY  /  LIVE TELEMETRY" if live else "RACE STRATEGY  /  SIMULATED SCENARIO", 11, BLUE, True, BG).pack(side="left")
        self.field_badge = self.label(top, "WAITING FOR FIELD" if live else "DEMO ONLY • NO LIVE FIELD", 10, GOLD, True, BG)
        self.field_badge.pack(side="right")

        plot = self.panel(0)
        head = tk.Frame(plot, bg=CARD)
        head.pack(fill="x", padx=14, pady=(10, 0))
        self.label(head, "CIRCLE OF DOOM", 17, WHITE, True).pack(side="left")
        self.play_button = tk.Button(head, text="Pause", width=8, command=self.toggle)
        if not live:
            self.play_button.pack(side="right")
        self.plot_caption = self.label(plot, "Actual lap distance • clockwise" if live else "90 s reference lap • clockwise • equal pace", 10)
        self.plot_caption.pack(fill="x", padx=14)
        self.canvas = tk.Canvas(plot, bg=CARD, height=250, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=9, pady=2)
        self.canvas.bind("<Configure>", lambda _e: self.render(time.monotonic(), force=True))
        key = tk.Frame(plot, bg=CARD)
        key.pack(fill="x", padx=14, pady=(0, 8))
        for label, colour in (("● Field", MUTE), ("● Selected car", BLUE), ("◇ Rejoin estimate", GOLD)):
            self.label(key, label, 10, colour, True).pack(side="left", padx=(0, 10))
        self.label(plot, "Rejoin marker is approximate, not a physical pit exit." if live else "Marker represents time loss, not the physical pit exit.", 10).pack(fill="x", padx=14, pady=(0, 9))

        details = self.panel(1)
        self.label(details, "PIT WINDOW", 12, WHITE, True).pack(fill="x", padx=14, pady=(10, 5))
        control = tk.Frame(details, bg=CARD)
        control.pack(fill="x", padx=14)
        self.label(control, "Driver", 10).pack(side="left")
        self.driver_picker = ttk.Combobox(control, textvariable=self.selected, state="readonly",
                                         values=[] if live else [d.code for d in FIELD], width=7)
        self.driver_picker.pack(side="right")
        self.driver_picker.bind("<<ComboboxSelected>>", lambda _e: self.refresh())
        self.loss_text = self.label(details, "", 12, GOLD, True)
        self.loss_text.pack(fill="x", padx=14, pady=(6, 0))
        self.slider = ttk.Scale(details, from_=0, to=40, variable=self.loss, orient="horizontal",
                                command=lambda _v: self.refresh())
        self.slider.pack(fill="x", padx=14, pady=(0, 4))
        self.rank_text = self.label(details, "", 26, WHITE, True)
        self.rank_text.pack(fill="x", padx=14)
        self.gap_text = self.label(details, "", 10, MUTE)
        self.gap_text.pack(fill="x", padx=14, pady=(2, 8))
        self.label(details, "CURRENT ORDER  /  EST. GAP" if live else "CURRENT ORDER  /  GAP TO LEADER", 10, WHITE, True).pack(fill="x", padx=14)
        box = tk.Frame(details, bg=CARD)
        box.pack(fill="both", expand=True, padx=12, pady=(4, 9))
        style = ttk.Style(self)
        style.configure("Strategy.Treeview", background=CARD, foreground=WHITE, fieldbackground=CARD, rowheight=19, borderwidth=0)
        style.configure("Strategy.Treeview.Heading", font=("Helvetica", 10, "bold"))
        self.table = ttk.Treeview(box, columns=("pos", "driver", "gap", "status"), show="headings", height=5, style="Strategy.Treeview")
        for col, title, width in (("pos", "Pos", 40), ("driver", "Car", 52), ("gap", "Gap", 67), ("status", "Situation", 104)):
            self.table.heading(col, text=title)
            self.table.column(col, width=width, minwidth=width, anchor="center")
        self.table.tag_configure("selected", foreground=BLUE)
        self.table.tag_configure("passed", foreground=GOLD)
        scroll = ttk.Scrollbar(box, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.table.pack(side="left", fill="both", expand=True)
        self.refresh()

    @staticmethod
    def label(parent, text, size=10, colour=MUTE, bold=False, bg=CARD):
        return tk.Label(parent, text=text, bg=bg, fg=colour, anchor="w",
                        font=("Helvetica", size, "bold" if bold else "normal"))

    def panel(self, col):
        frame = tk.Frame(self, bg=CARD, highlightbackground=EDGE, highlightthickness=1)
        frame.grid(row=1, column=col, sticky="nsew", padx=6, pady=(0, 6))
        return frame

    def toggle(self):
        now = time.monotonic()
        if self.running:
            self.phase = self.current_phase(now)
        self.phase_at = now
        self.running = not self.running
        self.play_button.configure(text="Pause" if self.running else "Resume")
        self.render(now, force=True)

    def current_phase(self, now):
        return (self.phase + (now - self.phase_at) * 3.0) % LAP_TIME if self.running else self.phase

    def refresh(self):
        if not hasattr(self, "table"):
            return
        selected = self.selected.get()
        loss = round(self.loss.get(), 1)
        result = project(FIELD, selected, loss)
        current = next(i for i, d in enumerate(FIELD, 1) if d.code == selected)
        self.loss_text.configure(text=f"Estimated pit time loss   {loss:.1f} s")
        self.rank_text.configure(text=f"P{current}  →  P{result.rank}")
        ahead = f"{result.ahead.code}  {result.gap_ahead:.1f}s ahead" if result.ahead else "Clear ahead"
        behind = f"{result.behind.code}  {result.gap_behind:.1f}s behind" if result.behind else "No car behind"
        self.gap_text.configure(text=f"{ahead}   /   {behind}\n{len(result.passed)} position(s) lost • equal pace", justify="left")
        self.table.delete(*self.table.get_children())
        for i, driver in enumerate(FIELD, 1):
            tag = "selected" if driver.code == selected else "passed" if driver.code in result.passed else ""
            status = "Selected" if tag == "selected" else "Goes ahead" if tag == "passed" else ""
            self.table.insert("", "end", iid=driver.code, values=(f"P{i}", driver.code,
                              "Leader" if not driver.gap else f"+{driver.gap:.1f}", status), tags=(tag,) if tag else ())
        self.render(time.monotonic(), force=True)

    def render(self, now, force=False):
        if not force and (not self.running or now - self.last_render < .12):
            return
        self.last_render = now
        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        if w < 100 or h < 100:
            return
        c.delete("all")
        cx, cy = w / 2, h / 2
        radius = min(w, h) / 2 - 38
        c.create_oval(cx-radius, cy-radius, cx+radius, cy+radius, outline=EDGE, width=14)
        c.create_oval(cx-radius, cy-radius, cx+radius, cy+radius, outline="#617087", width=1)
        for sec in range(0, 90, 5):
            a = ring_point(cx, cy, radius-10, sec)
            b = ring_point(cx, cy, radius-4, sec)
            c.create_line(*a, *b, fill=MUTE if sec % 15 == 0 else EDGE, width=2)
        c.create_line(cx, cy-radius-14, cx, cy-radius+12, fill=WHITE, width=2)
        c.create_text(cx, cy-radius-23, text="S/F", fill=WHITE, font=("Helvetica", 9, "bold"))
        selected = self.selected.get()
        driver = next(d for d in FIELD if d.code == selected)
        loss = round(self.loss.get(), 1)
        result = project(FIELD, selected, loss)
        phase = self.current_phase(now)
        current_phase = phase - driver.gap
        ghost_phase = phase - result.target_gap
        # Highlight the time-loss interval on an inner ring.
        if loss > 0:
            points = [ring_point(cx, cy, radius-17, current_phase-loss*i/60) for i in range(61)]
            c.create_line(*(v for point in points for v in point), fill=GOLD, width=3, dash=(4, 4))
        for d in FIELD:
            theta = phase - d.gap
            x, y = ring_point(cx, cy, radius, theta)
            lx, ly = ring_point(cx, cy, radius+23, theta)
            colour = BLUE if d.code == selected else d.colour
            dot = 7 if d.code == selected else 5
            c.create_oval(x-dot, y-dot, x+dot, y+dot, fill=colour, outline=WHITE if d.code == selected else CARD, width=2)
            c.create_text(lx, ly, text=d.code, fill=colour, font=("Helvetica", 9, "bold"))
        gx, gy = ring_point(cx, cy, radius-17, ghost_phase)
        c.create_polygon(gx, gy-8, gx+8, gy, gx, gy+8, gx-8, gy, fill=CARD, outline=GOLD, width=3)
        c.create_text(cx, cy-27, text=f"{selected}  /  PIT NOW", fill=MUTE, font=("Helvetica", 11, "bold"))
        c.create_text(cx, cy+1, text=f"P{result.rank}", fill=GOLD, font=("Helvetica", 32, "bold"))
        c.create_text(cx, cy+31, text=f"+{loss:.1f}s projected loss", fill=WHITE, font=("Helvetica", 11))


class LiveCircleOfDoomView(CircleOfDoomView):
    """Same layout as demo, but every car/position originates in the UDP field."""
    def __init__(self, master, model):
        self.model = model
        self.selected_index = None
        self.selection_uid = None
        self.code_to_index = {}
        self.table_key = None
        super().__init__(master, live=True)

    def refresh(self):
        if not hasattr(self, "table"):
            return
        if self.selected.get() in self.code_to_index:
            self.selected_index = self.code_to_index[self.selected.get()]
        self.render(time.monotonic(), force=True)

    def render(self, now, force=False):
        if not hasattr(self, "table"):
            return
        if not force and now - self.last_render < .15:
            return
        self.last_render = now
        snap = self.model.snapshot(now)
        cars = snap.cars
        if self.selection_uid != snap.uid:
            self.selection_uid = snap.uid
            self.selected_index = None
        indices = {car.index for car in cars}
        if cars and self.selected_index not in indices:
            self.selected_index = snap.player if snap.player in indices else cars[0].index
        selected = next((car for car in cars if car.index == self.selected_index), None)
        self.code_to_index = {car.code: car.index for car in cars}
        values = tuple(car.code for car in cars)
        if tuple(self.driver_picker.cget("values")) != values:
            self.driver_picker.configure(values=values)
        if self.selected.get() != (selected.code if selected else ""):
            self.selected.set(selected.code if selected else "")
        self.field_badge.configure(text=snap.status, fg=GREEN if cars else GOLD)
        self.driver_picker.configure(state="readonly" if cars else "disabled")
        self.slider.configure(state="normal" if cars else "disabled")
        loss = round(self.loss.get(), 1)
        self.loss_text.configure(text=f"Estimated pit time loss   {loss:.1f} s")
        pace, length = snap.pace, snap.track_length
        self.plot_caption.configure(text=(f"{length:,} m circuit • clockwise • {pace:.1f}s reference lap" if length and pace else
                                          f"{length:,} m circuit • clockwise" if length else "Waiting for circuit length"))

        # Unwrapped total distance prevents confusing a lapped car with one ahead.
        # A median completed lap provides a uniform average-speed approximation.
        gaps = {}
        if cars and pace and length:
            leader = cars[0].total_distance
            gaps = {car.code: (leader-car.total_distance)*pace/length for car in cars}
        result = None
        reason = snap.projection_reason
        if selected and selected.pit != 0:
            reason = "Selected car is already pitting"
        if not reason and selected and gaps:
            field = tuple(Driver(car.code, gaps[car.code], car.colour) for car in cars)
            # Treat 0 loss as the actual position, including a timing tie.
            result = project(field, selected.code, loss)
            if loss == 0:
                current_i = cars.index(selected)
                ahead = field[current_i-1] if current_i else None
                behind = field[current_i+1] if current_i+1 < len(field) else None
                result = Projection(selected.position, gaps[selected.code], ahead, behind,
                                    max(0, gaps[selected.code]-ahead.gap) if ahead else None,
                                    max(0, behind.gap-gaps[selected.code]) if behind else None, ())
        if result and selected:
            self.rank_text.configure(text=f"P{selected.position}  →  P{result.rank}")
            ahead = f"{result.ahead.code}  {max(0, result.gap_ahead):.1f}s ahead" if result.ahead else "Clear ahead"
            behind = f"{result.behind.code}  {max(0, result.gap_behind):.1f}s behind" if result.behind else "No car behind"
            self.gap_text.configure(text=f"{ahead}  /  {behind}\nEqual-pace estimate • active cars only", justify="left")
        else:
            self.rank_text.configure(text=f"P{selected.position}  →  —" if selected else "—")
            self.gap_text.configure(text=reason or "Waiting for timing", justify="left", wraplength=265)
        passed = result.passed if result else ()
        rows = []
        for car in cars:
            gap = gaps.get(car.code)
            tag = "selected" if selected and car.index == selected.index else "passed" if car.code in passed else ""
            situation = "In pits" if car.pit else "Selected" if tag == "selected" else "Goes ahead" if tag == "passed" else ""
            rows.append((car.index, (f"P{car.position}", car.code, "Leader" if car.position == 1 else
                                    f"+{gap:.1f}" if gap is not None and gap >= 0 else "—", situation), tag))
        key = tuple(rows)
        if key != self.table_key:
            self.table_key = key
            old = set(self.table.get_children())
            for i, (index, row, tag) in enumerate(rows):
                iid = str(index)
                if iid in old:
                    old.remove(iid)
                    self.table.item(iid, values=row, tags=(tag,) if tag else ())
                    self.table.move(iid, "", i)
                else:
                    self.table.insert("", i, iid=iid, values=row, tags=(tag,) if tag else ())
            if old:
                self.table.delete(*old)

        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        if w < 100 or h < 100:
            return
        c.delete("all")
        cx, cy = w/2, h/2
        radius = min(w, h)/2-38
        c.create_oval(cx-radius, cy-radius, cx+radius, cy+radius, outline=EDGE, width=14)
        c.create_oval(cx-radius, cy-radius, cx+radius, cy+radius, outline="#617087", width=1)
        for sec in range(0, 90, 5):
            c.create_line(*ring_point(cx,cy,radius-10,sec), *ring_point(cx,cy,radius-4,sec),
                          fill=MUTE if sec % 15 == 0 else EDGE, width=2)
        c.create_line(cx,cy-radius-14,cx,cy-radius+12,fill=WHITE,width=2)
        c.create_text(cx,cy-radius-23,text="S/F",fill=WHITE,font=("Helvetica",9,"bold"))
        if not length or not cars:
            c.create_text(cx,cy,text=reason or snap.status,fill=MUTE,width=max(80,radius*1.6),justify="center",font=("Helvetica",11))
            return
        def phase(car):
            return car.lap_distance / length * LAP_TIME
        if selected and result:
            current_phase = phase(selected)
            phase_loss = loss/pace*LAP_TIME
            ghost = current_phase-phase_loss
            if loss > 0:
                points = [ring_point(cx,cy,radius-17,current_phase-phase_loss*i/60) for i in range(61)]
                c.create_line(*(v for point in points for v in point),fill=GOLD,width=3,dash=(4,4))
            gx,gy = ring_point(cx,cy,radius-17,ghost)
            c.create_polygon(gx,gy-8,gx+8,gy,gx,gy+8,gx-8,gy,fill=CARD,outline=GOLD,width=3)
        # Actual cars may cluster nose-to-tail; keep dots at true positions,
        # and separate text labels vertically with small leader lines.
        label_groups = {False: [], True: []}
        for car in cars:
            theta = phase(car)
            x,y = ring_point(cx,cy,radius,theta)
            lx,ly = ring_point(cx,cy,radius+22,theta)
            colour = BLUE if car == selected else car.colour
            dot = 7 if car == selected else 4
            c.create_oval(x-dot,y-dot,x+dot,y+dot,fill=colour,outline=WHITE if car == selected else CARD,width=2)
            label_groups[lx >= cx].append((ly,lx,x,y,car,colour))
        for right, group in label_groups.items():
            group.sort(key=lambda v: v[0])
            if not group:
                continue
            spacing = min(13, (h-28)/len(group))
            ys = []
            for ly, *_ in group:
                ys.append(max(12,ly,ys[-1]+spacing if ys else 12))
            excess = max(0,ys[-1]-(h-12))
            ys = [yy-excess for yy in ys]
            if ys[0] < 12:
                ys = [12+i*spacing for i in range(len(group))]
            for yy, (ly,lx,x,y,car,colour) in zip(ys,group):
                # Keep labels outside the circle and within the canvas.
                xx = min(w-24,max(cx+radius*.45,lx)) if right else max(24,min(cx-radius*.45,lx))
                if abs(yy-ly)>5:
                    c.create_line(x,y,xx,yy,fill=EDGE)
                c.create_text(xx,yy,text=car.code,fill=colour,font=("Helvetica",9,"bold"))
        if selected:
            c.create_text(cx,cy-27,text=f"{selected.code}  /  PIT NOW",fill=MUTE,font=("Helvetica",11,"bold"))
            c.create_text(cx,cy+1,text=f"P{result.rank}" if result else "—",fill=GOLD,font=("Helvetica",32,"bold"))
            c.create_text(cx,cy+31,text=f"+{loss:.1f}s estimated loss",fill=WHITE,font=("Helvetica",11))
