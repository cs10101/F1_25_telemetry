"""Full-field F1 25 (2025 mode) UDP decoder, independent of player telemetry.

Offsets and packet sizes follow docs/F1 25 Telemetry Output Structures.txt.
Never substitute demo drivers, guessed positions or a fixed lap length.
"""
from dataclasses import dataclass
import math
import statistics
import struct

HEADER = 29
CAR_COUNT = 22
LAP_SIZE = 57
PARTICIPANT_SIZE = 57
SIZES = {1: 753, 2: HEADER + CAR_COUNT * LAP_SIZE + 2,
         4: HEADER + 1 + CAR_COUNT * PARTICIPANT_SIZE}
RACE_TYPES = {15, 16, 17}


@dataclass(frozen=True)
class Car:
    index: int
    position: int
    lap: int
    lap_distance: float
    total_distance: float
    last_lap: float
    pit: int
    code: str
    colour: str


@dataclass(frozen=True)
class Snapshot:
    uid: int | None
    cars: tuple
    track_length: int | None
    pace: float | None
    player: int | None
    status: str
    projection_reason: str | None
    count: int


class RaceField:
    def __init__(self):
        self.uid = None
        self.old_uids = []
        self.reset()
        self.unsupported = False

    def reset(self):
        self.frames = {}
        self.names = {}
        self.cars = ()
        self.active_count = 0
        self.incomplete = False
        self.track_length = None
        self.session_type = None
        self.safety_car = None
        self.player = None
        self.last_lap_packet = None

    def ingest(self, data, now):
        if len(data) < HEADER:
            return False
        fmt = struct.unpack_from("<H", data)[0]
        if fmt == 2026:
            self.unsupported = True
            return False
        if fmt != 2025:
            return False
        packet = data[6]
        if data[5] != 1 or packet not in SIZES or len(data) != SIZES[packet]:
            return False
        uid = struct.unpack_from("<Q", data, 7)[0]
        frame = struct.unpack_from("<I", data, 23)[0]
        if self.uid != uid:
            if uid in self.old_uids:
                return False
            if self.uid is not None:
                self.old_uids = (self.old_uids + [self.uid])[-8:]
            self.uid = uid
            self.reset()
        previous = self.frames.get(packet)
        if previous is not None and ((frame - previous) & 0xffffffff) >= 0x80000000:
            return False
        self.frames[packet] = frame
        self.unsupported = False
        self.player = data[27] if data[27] < CAR_COUNT else None
        if packet == 1:
            length = struct.unpack_from("<H", data, 33)[0]
            self.track_length = length if 500 <= length <= 30000 else None
            self.session_type = data[35]
            self.safety_car = data[153]
        elif packet == 4:
            count = data[29]
            if count > CAR_COUNT:
                return False
            names = {}
            # Entries remain indexed by car slot; a count is not a slot limit.
            for i in range(CAR_COUNT):
                offset = 30 + i * PARTICIPANT_SIZE
                name = data[offset+7:offset+39].split(b"\0", 1)[0].decode("utf-8", "replace").strip()
                name = "".join(ch for ch in name if ch.isprintable())
                code = name.split()[-1][:3].upper() if name else f"C{i+1:02}"
                rgb = tuple(data[offset+45:offset+48])
                colour = "#%02x%02x%02x" % rgb if data[offset+44] and max(rgb) >= 95 else "#a7b4c7"
                names[i] = (code, colour)
            self.names = names
        else:
            cars = []
            incomplete = False
            active_count = 0
            for i in range(CAR_COUNT):
                offset = HEADER + i * LAP_SIZE
                pos, lap, pit = data[offset+32:offset+35]
                status = data[offset+45]
                if status != 2:
                    continue  # garage, finished, retired, invalid, etc.
                active_count += 1
                lap_distance, total = struct.unpack_from("<ff", data, offset+20)
                if not 1 <= pos <= CAR_COUNT or not all(math.isfinite(v) for v in (lap_distance, total)):
                    incomplete = True
                    continue
                last = struct.unpack_from("<I", data, offset)[0] / 1000
                cars.append((i, pos, lap, lap_distance, total, last, pit))
            self.cars = tuple(sorted(cars, key=lambda row: row[1]))
            self.incomplete = incomplete or len({row[1] for row in cars}) != len(cars)
            self.active_count = active_count
            self.last_lap_packet = now
        return True

    def snapshot(self, now):
        if self.last_lap_packet is None or now - self.last_lap_packet >= 2 or self.unsupported:
            status = ("Unsupported UDP format • select F1 25 (2025)" if self.unsupported else
                      "Waiting for full-field lap data" if self.last_lap_packet is None else "Full-field signal lost")
            return Snapshot(self.uid, (), self.track_length, None, self.player, status, status, 0)
        codes = [self.names.get(row[0], (f"C{row[0]+1:02}", "#a7b4c7"))[0] for row in self.cars]
        cars = []
        used = set()
        for row, code in zip(self.cars, codes):
            if codes.count(code) > 1:
                code = f"{code}{row[0]+1}"
            while code in used:
                code += "*"
            used.add(code)
            colour = self.names.get(row[0], ("", "#a7b4c7"))[1]
            cars.append(Car(*row, code, colour))
        pace_values = [c.last_lap for c in cars if 35 <= c.last_lap <= 240 and c.pit == 0 and c.lap >= 2]
        pace = statistics.median(pace_values) if pace_values else None
        reason = None
        if not cars:
            reason = "Waiting for active cars"
        elif not self.track_length:
            reason = "Waiting for session / track length"
        elif self.session_type not in RACE_TYPES:
            reason = "Pit projection available in race sessions"
        elif self.safety_car != 0:
            reason = "Pit projection paused under safety car / formation lap"
        elif not pace:
            reason = "Waiting for a completed reference lap"
        elif self.incomplete or [c.position for c in cars] != list(range(1, len(cars)+1)):
            reason = "Race order incomplete • estimate withheld"
        elif any(c.lap < 1 or c.total_distance < 0 for c in cars):
            reason = "Waiting for the race start"
        elif any(cars[i].total_distance + 0.5 < cars[i+1].total_distance for i in range(len(cars)-1)):
            reason = "Distance and race order disagree • estimate withheld"
        status = f"LIVE FIELD • {len(cars)} active car(s)"
        return Snapshot(self.uid, tuple(cars), self.track_length, pace, self.player,
                        status, reason, self.active_count)
