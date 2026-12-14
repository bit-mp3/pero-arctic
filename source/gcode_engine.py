"""
G-Code Engine for Plotter Application
Optimizes stroke trajectories (minimizing air travel distance)
and generates high-speed G-code for Grbl 1.3a without speed restrictions.
"""

import math
from typing import List, Dict, Any, Tuple

from page_geometry import rotate_page
from paper_skew import rotate as rotate_skew
from print_paths import prepare, serpentine


def calculate(strokes, engine, feed_rate, travel_speed, pen_up_z, pen_down_z, *,
              prepared=False, optimize=False, rotation=0, width=0, height=0,
              initial_y=None, first_letter=None, skew=0, line_ranges=()):
    """Prepare print trajectories and emit the controller's G-code in Python."""
    speeds = (feed_rate, travel_speed, pen_up_z, pen_down_z, engine.pen_speed,
              engine.tool_on_delay_ms, engine.tool_off_delay_ms)
    if (not all(map(math.isfinite, speeds)) or min(feed_rate, travel_speed, engine.pen_speed) < 1
            or max(feed_rate, travel_speed, engine.pen_speed) > 100000
            or max(abs(pen_up_z), abs(pen_down_z)) > 100 or round(pen_up_z, 2) == round(pen_down_z, 2)):
        raise ValueError('Проверьте скорости печати и параметры пера.')
    source_points = sum(map(len, strokes))
    if not all(len(point) == 2 and all(map(math.isfinite, point)) for stroke in strokes for point in stroke):
        raise ValueError('Некорректные координаты штриха.')
    if line_ranges:
        strokes = serpentine(strokes, [
            {'stroke_start': start, 'stroke_end': end} for start, end in line_ranges
        ])
    strokes, _, _ = rotate_page(strokes, width, height, rotation)
    if initial_y is not None:
        strokes = [[[x, round(y - initial_y, 6)] for x, y in stroke] for stroke in strokes]
    if first_letter is not None:
        origin_x, final_y = first_letter
        baseline = initial_y or 0
        strokes = [[[round(x - origin_x, 6), round(y + baseline - final_y, 6)]
                    for x, y in stroke] for stroke in strokes]
    if not prepared:
        strokes = prepare(strokes)
    if optimize:
        strokes = engine.optimize_strokes(strokes)
    if skew:
        strokes = rotate_skew(strokes, skew)
    gcode, stats = engine.generate_gcode(strokes, feed_rate, travel_speed, pen_up_z, pen_down_z, prepared=True)
    stats['source_points'] = source_points
    return strokes, gcode, stats

class GCodeEngine:
    def __init__(
        self,
        pen_up_z: float = 0.0,
        pen_down_z: float = 5.0,
        pen_speed: float = 8000.0,
        draw_feed: float = 8000.0,
        travel_feed: float = 10000.0,
        tool_on_delay_ms: int = 0,
        tool_off_delay_ms: int = 0
    ):
        self.pen_up_z = pen_up_z
        self.pen_down_z = pen_down_z
        self.pen_speed = pen_speed
        self.draw_feed = draw_feed
        self.travel_feed = travel_feed
        self.tool_on_delay_ms = tool_on_delay_ms
        self.tool_off_delay_ms = tool_off_delay_ms

    def optimize_strokes(self, strokes: List[List[List[float]]]) -> List[List[List[float]]]:
        """
        Greedy Nearest-Neighbor TSP optimization for strokes.
        Significantly minimizes rapid travel (pen-up air time).
        Can reverse stroke direction if the end point is closer.
        """
        if not strokes:
            return []
            
        remaining = list(strokes)
        optimized = []
        cur_pos = [0.0, 0.0]
        
        while remaining:
            best_idx = 0
            best_dist_sq = float("inf")
            best_reverse = False
            
            cx, cy = cur_pos
            for i, st in enumerate(remaining):
                if not st:
                    continue
                # Distance to start of stroke
                d_start = (st[0][0] - cx)**2 + (st[0][1] - cy)**2
                # Distance to end of stroke
                d_end = (st[-1][0] - cx)**2 + (st[-1][1] - cy)**2
                
                if d_start < best_dist_sq:
                    best_dist_sq = d_start
                    best_idx = i
                    best_reverse = False
                    
                if d_end < best_dist_sq:
                    best_dist_sq = d_end
                    best_idx = i
                    best_reverse = True
                    
            chosen = remaining.pop(best_idx)
            if best_reverse:
                chosen = list(reversed(chosen))
            optimized.append(chosen)
            cur_pos = chosen[-1]
            
        return optimized

    def generate_gcode(
        self,
        strokes: List[List[List[float]]],
        feed_rate: float = 8000.0,
        travel_speed: float = 10000.0,
        pen_up_z: float = 0.0,
        pen_down_z: float = 5.0,
        optimize: bool = False,
        *,
        prepared: bool = False
    ) -> Tuple[List[str], Dict[str, Any]]:
        """
        Generates G-code lines and calculates accurate execution statistics.
        """
        source_points=sum(len(st) for st in strokes)
        if not prepared:
            strokes = prepare(strokes)
        prepared_points=sum(len(st) for st in strokes)
        if optimize:
            strokes = self.optimize_strokes(strokes)
            
        lines = [
            "; --- Generated by Pero Arctic ---",
            "G21 ; Units in millimeters",
            "G90 ; Absolute positioning",
            "G94 ; Feed in units per minute",
            f"G1 Z{pen_up_z:.2f} F{self.pen_speed:.0f} ; Ensure Pen is UP",
            ""
        ]
        
        total_draw_mm = 0.0
        total_travel_mm = 0.0
        draw_segments_count = 0
        valid_strokes_count = 0
        cur_x, cur_y = 0.0, 0.0
        
        for st in strokes:
            if not st:
                continue
            valid_strokes_count += 1
            p_start = st[0]
            
            # Pen-up travel at the requested feed rate.
            travel_dist = math.hypot(p_start[0] - cur_x, p_start[1] - cur_y)
            total_travel_mm += travel_dist
            
            lines.append(f"G1 X{p_start[0]:.3f} Y{p_start[1]:.3f} F{travel_speed:.0f}")
            
            # Drop pen
            lines.append(f"G1 Z{pen_down_z:.2f} F{self.pen_speed:.0f}")
            if self.tool_on_delay_ms > 0:
                lines.append(f"G4 P{self.tool_on_delay_ms / 1000.0:.3f}")
                
            # Draw stroke points
            prev_pt = p_start
            for segment_index,pt in enumerate(st[1:]):
                d = math.hypot(pt[0] - prev_pt[0], pt[1] - prev_pt[1])
                total_draw_mm += d
                draw_segments_count += 1
                lines.append(f"G1 X{pt[0]:.3f} Y{pt[1]:.3f}" + (f" F{feed_rate:.0f}" if segment_index==0 else ""))
                prev_pt = pt
                
            # Lift pen
            lines.append(f"G1 Z{pen_up_z:.2f} F{self.pen_speed:.0f}")
            if self.tool_off_delay_ms > 0:
                lines.append(f"G4 P{self.tool_off_delay_ms / 1000.0:.3f}")
                
            cur_x, cur_y = prev_pt[0], prev_pt[1]
            
        # Finish: lift pen and return to zero
        lines.append(f"G1 Z{pen_up_z:.2f} F{self.pen_speed:.0f}")
        lines.append(f"G1 X0 Y0 F{travel_speed:.0f}")
        lines.append("; --- End of Job ---")
        
        # Antigravity's estimate: short segments slow effective XY speed;
        # pen lifts and controller command throughput can dominate small jobs.
        z_travel = abs(pen_down_z - pen_up_z)
        t_flip = max(0.105, z_travel / max(10.0, self.pen_speed / 60.0))
        z_time_sec = valid_strokes_count * (t_flip * 2.0 + (self.tool_on_delay_ms + self.tool_off_delay_ms) / 1000.0)

        avg_draw_seg = total_draw_mm / max(1, draw_segments_count) if draw_segments_count else 1.2
        derated_feed_limit = math.sqrt(max(0.1, avg_draw_seg)) * 4200.0
        eff_draw_feed = min(feed_rate, max(1200.0, derated_feed_limit))
        draw_time_sec = (total_draw_mm / eff_draw_feed) * 60.0

        avg_travel_seg = total_travel_mm / max(1, valid_strokes_count) if valid_strokes_count else 5.0
        travel_feed_limit = math.sqrt(max(0.5, avg_travel_seg)) * 2600.0
        eff_travel_feed = min(travel_speed, max(1800.0, min(7000.0, travel_feed_limit)))
        travel_time_sec = (total_travel_mm / eff_travel_feed) * 60.0

        kinematic_total_sec = draw_time_sec + travel_time_sec + z_time_sec
        throughput_sec = len(lines) / 24.8
        total_sec = max(kinematic_total_sec, throughput_sec)

        stats = {
            "source_points":source_points,"prepared_points":prepared_points,"path_tolerance_mm":.02,
            "stroke_count": valid_strokes_count,
            "total_lines": len(lines),
            "draw_length_mm": round(total_draw_mm, 1),
            "travel_length_mm": round(total_travel_mm, 1),
            "estimated_sec": round(total_sec, 1),
            "estimated_str": f"{int(total_sec // 60)} мин {int(total_sec % 60):02d} сек"
        }
        
        return lines, stats
