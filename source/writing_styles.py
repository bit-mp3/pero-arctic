"""UTF-16 text styles shared by the handwriting and typeset canvas views."""
from bisect import bisect_left
from collections import namedtuple
import math

from ink_studio import number


Face = namedtuple('Face', 'scale italic bold underline strike wavy', defaults=(False,))
PLAIN = Face(1., False, False, False, False)


class WritingStyles:
    def __init__(self, text, paragraphs):
        self.faces = {}
        self.heights = {}
        if not isinstance(paragraphs, list) or not any(
                isinstance(p, dict) and p.get('inline_runs') for p in paragraphs):
            return
        offset = 0
        for i, line in enumerate(text.split('\n')):
            if i >= len(paragraphs):
                break
            row = paragraphs[i]
            runs = row.get('inline_runs') if isinstance(row, dict) else None
            if line and isinstance(runs, list) and runs:
                # The editor indexes UTF-16 code units. Python indexes code points.
                positions = [0]
                for ch in line:
                    positions.append(positions[-1] + 1 + (ord(ch) > 0xffff))
                stop = 0
                for run in runs:
                    if not isinstance(run, dict):
                        continue
                    start, end = run.get('start'), run.get('end')
                    if not isinstance(start, int) or not isinstance(end, int):
                        continue
                    left = max(stop, bisect_left(positions, max(0, start)))
                    right = min(len(line), bisect_left(positions, end))
                    if right <= left:
                        continue
                    stop = right
                    wave = run.get('wavy') is True
                    face = Face(number(run.get('scale'), 1., .5, 2.5),
                                run.get('italic') is True, run.get('bold') is True,
                                not wave and run.get('underline') is True, run.get('strike') is True, wave)
                    if face != PLAIN:
                        for j in range(left, right):
                            self.faces[offset+j] = face
                        self.heights[i] = max(self.heights.get(i, 1.), face.scale)
            offset += len(line)+1

    def at(self, index):
        return self.faces.get(index, PLAIN)


def wavy_rule(left, right, y, size, paper_bottom=None):
    """One smooth pen stroke. Taper short runs and finish exactly at their edge."""
    width = right-left
    amplitude = min(width*.105, .44, max(.10, size*.047))
    pitch = min(7., max(2.2, size*.76))
    count = max(1, min(340, round(width/pitch)))
    steps = count*12
    if paper_bottom is not None:
        y = min(y, paper_bottom-amplitude-.05)
    points = []
    for i in range(steps+1):
        x = width*i/steps
        phase = i*math.tau/12
        # A small deterministic drift avoids a perfectly mechanical sine wave.
        height = math.sin(phase+.13*math.sin(phase/3)*math.sin(math.pi*i/steps))
        value = y + amplitude*height*(.91+.09*math.cos(phase/4))
        points.append([round(left+x,3), round(value,3)])
    return points


def append_rules(target, spans, base_y, paper_bottom=None, content_end=None):
    """Draw continuous rules after glyphs so they are not classified as joins."""
    for kind, values in spans.items():
        for left, right, size in values:
            if content_end is not None:
                # The following alignment shift is based on the visible text,
                # not trailing blanks that were consumed before a wrap.
                right=min(right,content_end)
            if right > left:
                if kind == 'wavy':
                    target.append(wavy_rule(left,right,base_y+size*.24,size,paper_bottom))
                    continue
                y = round(base_y + size * (.24 if kind == 'underline' else -.33), 3)
                target.append([[round(left,3),y],[round(right,3),y]])
        values.clear()


def extend_rules(spans, face, x0, x1, size):
    if not (face.underline or face.strike or face.wavy):
        return
    for key in ('underline','strike','wavy'):
        if not getattr(face,key):
            continue
        lines = spans[key]
        if lines and abs(lines[-1][1]-x0) < .02 and lines[-1][2] == size:
            lines[-1][1] = x1
        else:
            lines.append([x0,x1,size])
