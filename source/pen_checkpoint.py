"""Position-based hints for resuming a sheet. No automatic movement or replay."""
from collections import deque
import math


class PenCheckpoint:
    """Trace recent accepted G1 segments, not the end of the controller's buffer.

    GRBL reports absolute working coordinates. A point can occur several times
    (crossing strokes, dots, backtracking); take the earliest plausible one.
    Unknown, stale or implausible reports leave the last hint unchanged.
    """
    def __init__(self, queue, up, start):
        self.queue = queue
        self.up = float(up)
        self.index = self.line = self.lifts = self._count = 0
        self._stroke_started = False
        self._point = tuple(start[:3]) if len(start) >= 3 else (0.,0.,self.up)
        self._recent = deque(maxlen=144)

    def advance(self, completed):
        while self.index < min(completed, len(self.queue)):
            line = self.queue[self.index]
            self.index += 1
            if not line.startswith("G1 "):
                continue
            start = self._point
            dst = list(start)
            for word in line.split()[1:]:
                if word and word[0] in "XYZ":
                    dst["XYZ".index(word[0])] = float(word[1:])
            self._point = end = tuple(dst)
            self._recent.append((self.index, start, end, self._count))
            if line.startswith("G1 Z"):
                if abs(end[2]-self.up)+.005 < abs(start[2]-self.up):
                    if self._stroke_started:
                        self._count += 1
                    self._stroke_started = False
                elif abs(end[2]-self.up) > .005:
                    self._stroke_started = True

    def observe(self, point, completed):
        if len(point) != 3 or not all(math.isfinite(x) for x in point):
            return
        self.advance(completed)
        x,y,z = point
        for line, (x0,y0,z0), (x1,y1,z1), prior in self._recent:
            if line <= self.line:
                continue
            dx,dy,dz = x1-x0,y1-y0,z1-z0
            d2 = dx*dx+dy*dy+dz*dz
            t = ((x-x0)*dx+(y-y0)*dy+(z-z0)*dz)/d2 if d2 else 0
            t = max(0.,min(1.,t))
            if math.hypot(x-x0-t*dx, y-y0-t*dy, z-z0-t*dz) <= .075:
                self.line, self.lifts = line-1, prior
                return

    def idle_at_lift(self, n):
        self.advance(n)
        self.line, self.lifts = self.index, self._count


def next_full_lift(queue, sent, up):
    """Stop only at an existing full-height command. Never insert an extra move."""
    if not (0 <= sent < len(queue)):
        return None
    for i in range(max(0,sent-1),len(queue)-1):
        command = queue[i]
        if command.startswith('G1 Z'):
            try:
                if abs(float(command.split()[1][1:])-up) <= .0051:
                    return i+1
            except (ValueError,IndexError):
                return None
    return None
