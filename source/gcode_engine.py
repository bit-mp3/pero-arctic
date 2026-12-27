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
import stroke_motion


def calculate(strokes, engine, feed_rate, travel_speed, pen_up_z, pen_down_z, *,
              prepared=False, optimize=False, rotation=0, width=0, height=0,
              initial_y=None, first_letter=None, skew=0, line_ranges=(),
              calibration=None, sheet_size=None, sheet_origin=(0,0), physical=False,
              motion=None, glyphs=None, range_tags=None, zero_at_first_stroke=False):
    """Prepare print trajectories and emit the controller's G-code in Python."""
    speeds = (feed_rate, travel_speed, pen_up_z, pen_down_z, engine.pen_speed,
              engine.tool_on_delay_ms, engine.tool_off_delay_ms)
    if (not all(map(math.isfinite, speeds)) or min(feed_rate, travel_speed, engine.pen_speed) < 1
            or max(feed_rate, travel_speed, engine.pen_speed) > 100000
            or max(abs(pen_up_z), abs(pen_down_z)) > 100 or round(pen_up_z, 2) == round(pen_down_z, 2)):
        raise ValueError('Проверьте скорости печати и параметры пера.')
    source_points = sum(map(len, strokes))
    profile = calibration.surface if calibration and calibration.active else None
    follow = bool(profile and profile.get('continuous'))
    opts = stroke_motion.options(motion,pen_up_z,pen_down_z,force=follow)
    if opts:
        from copy import copy
        engine = copy(engine)
        if opts['dwell']:
            engine.tool_on_delay_ms = opts['dwell']
        if opts['lift_wait']:
            engine.tool_off_delay_ms = opts['lift_wait']
    if range_tags is not None:
        tags = stroke_motion.restore_tags(range_tags,len(strokes))
    else:
        tags = [glyphs.get(i) for i in range(len(strokes))] if glyphs else [None]*len(strokes)
    if not all(len(point) == 2 and all(map(math.isfinite, point)) for stroke in strokes for point in stroke):
        raise ValueError('Некорректные координаты штриха.')
    if line_ranges:
        for row, (a,b) in enumerate(line_ranges):
            if row%2:
                tags[a:b] = tags[a:b][::-1]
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
        tags = [tag for tag,st in zip(tags,strokes) if st]
        strokes = prepare(strokes)
    elif any(not s for s in strokes):
        raise ValueError('Выбраны пустые штрихи.')
    if optimize:
        original = strokes
        strokes = engine.optimize_strokes(strokes)
        tags = stroke_motion.reordered(original,strokes,tags)
    saved = 0
    if not prepared and opts.get('retrace'):
        strokes,tags,saved = stroke_motion.fewer_lifts(strokes,tags,opts['retrace'])
    # Anchor the actual first ink point *after* sorting and stroke reversal,
    # in the physical, rotated page frame. Z mapping still uses paper coordinates.
    ink_origin = None
    if zero_at_first_stroke and strokes:
        if initial_y is not None or first_letter is not None or physical or prepared:
            raise ValueError('Выберите только одну точку отсчёта.')
        x0,y0 = strokes[0][0]
        ink_origin = sheet_origin = (x0,y0)
        strokes = [[[round(x-x0,6),round(y-y0,6)] for x,y in stroke] for stroke in strokes]
    depths = matrix = None
    if calibration and calibration.active:
        from precision import apply_calibration
        strokes, depths, matrix = apply_calibration(strokes, calibration, sheet_size,
                                                   sheet_origin, pen_up_z, pen_down_z, physical)
    elif skew:
        strokes = rotate_skew(strokes, skew)
    if opts.get('glide') and not prepared:
        strokes=[stroke_motion.ramp_points(st) for st in strokes]
    extra = {'depths':depths} if depths else {}
    if opts:
        surface = None
        if matrix and profile:
            opts['low'] = 0
        if matrix and profile and profile.get('continuous', True):
            from precision import depth_function
            height_at = depth_function(calibration.surface,sheet_size,sheet_origin,pen_up_z,pen_down_z)
            a,b,c,d = matrix
            det = a*d-b*c
            def surface(x,y):
                return height_at((x*d-y*c)/det,(y*a-x*b)/det)
        extra['motion'] = stroke_motion.Pressure(opts,tags,pen_up_z,pen_down_z,surface)
    gcode, stats = engine.generate_gcode(strokes, feed_rate, travel_speed, pen_up_z, pen_down_z, prepared=True, **extra)
    if ink_origin is not None:
        stats['first_ink_origin'] = ink_origin
    if glyphs:
        stats['character_ranges'] = stroke_motion.character_ranges(tags)
    if opts:
        stats.update(saved_lifts=saved,motion=opts)
    if matrix:
        stats.update(precision_matrix=matrix, calibration_revision=calibration.revision,
                     surface_active=bool(calibration.surface),surface_continuous=follow)
        gcode.insert(0, '; PERO_SKEW '+calibration.revision)
        stats['total_lines']=len(gcode)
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
        prepared: bool = False, depths=None, motion=None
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
        cur_z, z_seconds = pen_up_z, 0.
        use_dynamic = motion and (motion.opts['direction'] or motion.opts['lighter'] or motion.opts['jitter'] or motion.opts['glide'] or motion.surface)
        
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
            base_contact = contact = depths[valid_strokes_count-1] if depths else pen_down_z
            stroke_id = valid_strokes_count-1
            ramp_length=sum(math.dist(a,b) for a,b in zip(st,st[1:])) if motion and motion.opts['glide'] else 0
            glide=ramp_length>=1.2 and len(st)>2
            progress=0.
            if use_dynamic:
                contact = motion.height(stroke_id,p_start,p_start,contact,1. if glide else 0.)
            approach = min(motion.opts['approach'],abs(contact-cur_z)) if motion else 0
            if approach and abs(contact-cur_z) > approach+.01:
                begin = round(contact-motion.sign*approach,2)
                lines.append(f"G1 Z{begin:.2f} F{self.pen_speed:.0f}")
                z_seconds += abs(begin-cur_z)*60/self.pen_speed
                cur_z = begin
            descent = max(1, round(self.pen_speed*.4)) if approach else self.pen_speed
            lines.append(f"G1 Z{contact:.2f} F{descent:.0f}")
            z_seconds += max(.105,abs(cur_z-contact)*60/descent)
            cur_z = round(contact,2)
            last_feed = None
            if self.tool_on_delay_ms > 0:
                lines.append(f"G4 P{self.tool_on_delay_ms / 1000.0:.3f}")
                
            # Draw stroke points
            prev_pt = p_start
            for segment_index,pt in enumerate(st[1:]):
                d = math.hypot(pt[0] - prev_pt[0], pt[1] - prev_pt[1])
                total_draw_mm += d
                draw_segments_count += 1
                zword = ''
                speed = feed_rate
                if use_dynamic:
                    progress+=d
                    edge=max(0.,1.-max(0.,min(progress,ramp_length-progress))/.4) if glide else 0.
                    z = motion.height(stroke_id,pt,prev_pt,base_contact,edge)
                    if z != cur_z and d >= .01:
                        zword = f" Z{z:.2f}"
                        # Limit the Z component of coordinated moves to the set pen feed.
                        dz = abs(z-cur_z)
                        speed = min(speed, math.floor(self.pen_speed*math.hypot(d,dz)/dz))
                        cur_z = z
                lines.append(f"G1 X{pt[0]:.3f} Y{pt[1]:.3f}" + zword + (f" F{speed:.0f}" if last_feed!=speed else ""))
                last_feed = speed
                prev_pt = pt
                
            # Lift pen
            lift = motion.lift(stroke_id,st,strokes[valid_strokes_count] if valid_strokes_count<len(strokes) else None,cur_z) if motion else pen_up_z
            lines.append(f"G1 Z{lift:.2f} F{self.pen_speed:.0f}")
            z_seconds += max(.105,abs(cur_z-lift)*60/self.pen_speed)
            cur_z = lift
            if self.tool_off_delay_ms > 0:
                lines.append(f"G4 P{self.tool_off_delay_ms / 1000.0:.3f}")
                
            cur_x, cur_y = prev_pt[0], prev_pt[1]
            
        # A normal finish always raises the pen. Stop never queues a return.
        lines.append(f"G1 Z{pen_up_z:.2f} F{self.pen_speed:.0f}")
        if not (motion and motion.opts['stay']):
            lines.append(f"G1 X0 Y0 F{travel_speed:.0f}")
        lines.append("; --- End of Job ---")
        
        # Antigravity's estimate: short segments slow effective XY speed;
        # pen lifts and controller command throughput can dominate small jobs.
        z_travel = abs(pen_down_z - pen_up_z)
        t_flip = max(0.105, z_travel / max(10.0, self.pen_speed / 60.0))
        z_time_sec = valid_strokes_count * (t_flip * 2.0 + (self.tool_on_delay_ms + self.tool_off_delay_ms) / 1000.0)
        if motion:
            z_time_sec = z_seconds + valid_strokes_count*(self.tool_on_delay_ms+self.tool_off_delay_ms)/1000.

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
            "time_parts": [round(t,1) for t in (draw_time_sec, travel_time_sec, z_time_sec,
                                                 max(0., throughput_sec-kinematic_total_sec))],
            "estimated_sec": round(total_sec, 1),
            "estimated_str": f"{int(total_sec // 60)} мин {int(total_sec % 60):02d} сек"
        }
        
        return lines, stats
