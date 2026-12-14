"""
Code Engine for Pero Arctic
Renders programming code blocks with preserved indentation, optional line numbers,
notebook code frames, and handwritten font trajectories.
"""

from typing import List, Dict, Any, Optional


class CodeEngine:
    def __init__(self):
        pass

    def render_code_block(
        self,
        code_text: str,
        lang: str = "python",
        x_mm: float = 25.0,
        y_mm: float = 25.0,
        font_glyphs: Optional[Dict[str, Any]] = None,
        cap_height: float = 20.0,
        font_size_mm: float = 5.5,
        line_spacing_mm: float = 7.5,
        show_border: bool = True,
        show_line_numbers: bool = True
    ) -> Dict[str, Any]:
        """
        Renders code block strokes with preserved indentation and line numbers.
        """
        lines = [line.replace("\t", "    ") for line in code_text.strip().split("\n")]
        if not lines:
            lines = [""]

        num_lines = len(lines)
        header_h = 7.0 if (show_border and lang) else 0.0
        pad_top = 3.0
        pad_bottom = 3.0
        pad_x = 4.0

        content_h = num_lines * line_spacing_mm
        total_h = header_h + pad_top + content_h + pad_bottom

        # Estimate maximum line length
        max_chars = max(len(l) for l in lines) if lines else 10
        char_w_estimate = font_size_mm * 0.55
        line_num_w = (len(str(num_lines)) * char_w_estimate + 4.0) if show_line_numbers else 0.0
        total_w = max(60.0, pad_x * 2 + line_num_w + max_chars * char_w_estimate + 8.0)

        code_strokes: List[List[List[float]]] = []

        x0, y0 = round(x_mm, 2), round(y_mm, 2)
        x1, y1 = round(x_mm + total_w, 2), round(y_mm + total_h, 2)

        # 1. Outer Border / Frame
        if show_border:
            # Outer box
            code_strokes.append([[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]])
            if header_h > 0:
                # Header separator line
                hdr_y = round(y0 + header_h, 2)
                code_strokes.append([[x0, hdr_y], [x1, hdr_y]])
                
            if show_line_numbers and line_num_w > 0:
                # Vertical line separating line numbers from code
                ln_sep_x = round(x0 + pad_x + line_num_w - 1.5, 2)
                top_ln = y0 + header_h if header_h > 0 else y0
                code_strokes.append([[ln_sep_x, top_ln], [ln_sep_x, y1]])

        # 2. Render Header Language Badge
        font_scale = font_size_mm / max(1.0, cap_height)
        if font_glyphs and show_border and lang:
            hdr_text = f"// {lang.upper()}"
            cur_hx = x0 + pad_x + 1.0
            hdr_baseline = y0 + (header_h * 0.72)
            hdr_scale = (header_h * 0.45) / max(1.0, cap_height)
            
            for ch in hdr_text:
                g = font_glyphs.get(ch) or font_glyphs.get(ch.lower())
                if g:
                    char_w = float(g.get("width", 12.0)) * hdr_scale
                    for st in g.get("strokes", []):
                        if not st: continue
                        s_pts = [[round(cur_hx + float(pt[0]) * hdr_scale, 3), round(hdr_baseline - float(pt[1]) * hdr_scale, 3)] for pt in st]
                        if len(s_pts) >= 2: code_strokes.append(s_pts)
                    cur_hx += char_w + 0.3
                else:
                    cur_hx += 3.0 * hdr_scale

        # 3. Render Lines of Code
        if font_glyphs:
            start_content_y = y0 + header_h + pad_top
            
            for l_idx, line_str in enumerate(lines):
                line_baseline = start_content_y + (l_idx + 1) * line_spacing_mm - (line_spacing_mm * 0.28)
                
                # Render line number
                if show_line_numbers:
                    num_str = str(l_idx + 1)
                    nx = x0 + pad_x + 0.5
                    num_scale = font_scale * 0.85
                    for nch in num_str:
                        ng = font_glyphs.get(nch)
                        if ng:
                            nw = float(ng.get("width", 12.0)) * num_scale
                            for st in ng.get("strokes", []):
                                if not st: continue
                                s_pts = [[round(nx + float(pt[0]) * num_scale, 3), round(line_baseline - float(pt[1]) * num_scale, 3)] for pt in st]
                                if len(s_pts) >= 2: code_strokes.append(s_pts)
                            nx += nw + 0.2
                        else:
                            nx += 3.0 * num_scale

                # Render code line text with preserved spaces
                cx = x0 + pad_x + line_num_w + 2.0
                fixed_space_w = font_size_mm * 0.48
                
                for ch in line_str:
                    if ch == " ":
                        cx += fixed_space_w
                        continue
                        
                    g = font_glyphs.get(ch) or font_glyphs.get(ch.lower())
                    if not g:
                        cx += fixed_space_w
                        continue

                    char_w = float(g.get("width", 12.0)) * font_scale
                    for st in g.get("strokes", []):
                        if not st: continue
                        s_pts = []
                        for pt in st:
                            px = cx + float(pt[0]) * font_scale
                            py = line_baseline - float(pt[1]) * font_scale
                            s_pts.append([round(px, 3), round(py, 3)])
                        if len(s_pts) >= 2:
                            code_strokes.append(s_pts)
                        elif len(s_pts) == 1:
                            code_strokes.append([[s_pts[0][0], s_pts[0][1]], [s_pts[0][0] + 0.1, s_pts[0][1] + 0.1]])

                    cx += char_w + 0.35

        return {
            "success": True,
            "strokes": code_strokes,
            "width_mm": total_w,
            "height_mm": total_h
        }


code_engine = CodeEngine()
