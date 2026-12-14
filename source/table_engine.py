"""
Table Engine for Pero Arctic
Generates single-stroke vector grid lines and renders handwritten text inside table cells.
Perfect for laboratory reports, student notebooks, and engineering sheets.
"""

from typing import List, Dict, Any, Optional
import math


class TableEngine:
    def __init__(self):
        pass

    def render_table(
        self,
        cols: int = 3,
        rows: int = 3,
        col_widths_mm: Optional[List[float]] = None,
        row_height_mm: float = 10.0,
        x_mm: float = 25.0,
        y_mm: float = 25.0,
        cells_data: Optional[List[List[str]]] = None,
        font_glyphs: Optional[Dict[str, Any]] = None,
        cap_height: float = 20.0,
        stroke_width_mm: float = 0.35,
        header_row: bool = True
    ) -> Dict[str, Any]:
        """
        Renders table borders and handwritten text in cells.
        Returns dictionary with strokes, width_mm, and height_mm.
        """
        cols = max(1, min(10, int(cols)))
        rows = max(1, min(25, int(rows)))
        row_height_mm = max(6.0, float(row_height_mm))
        
        # Default column widths (e.g. 25mm each, snapping to 5mm notebook squares)
        if not col_widths_mm or len(col_widths_mm) != cols:
            col_widths_mm = [25.0] * cols
        else:
            col_widths_mm = [max(10.0, float(w)) for w in col_widths_mm[:cols]]
            while len(col_widths_mm) < cols:
                col_widths_mm.append(25.0)

        total_width = sum(col_widths_mm)
        total_height = rows * row_height_mm

        table_strokes: List[List[List[float]]] = []

        # 1. Outer table border (rectangle)
        x0, y0 = round(x_mm, 2), round(y_mm, 2)
        x1, y1 = round(x_mm + total_width, 2), round(y_mm + total_height, 2)
        
        table_strokes.append([[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]])

        # 2. Horizontal divider lines between rows
        cur_y = y0
        for r in range(1, rows):
            cur_y = round(y0 + r * row_height_mm, 2)
            table_strokes.append([[x0, cur_y], [x1, cur_y]])
            # Double line under header row if requested
            if r == 1 and header_row and row_height_mm >= 8.0:
                table_strokes.append([[x0, cur_y + 0.8], [x1, cur_y + 0.8]])

        # 3. Vertical divider lines between columns
        cur_x = x0
        for c in range(1, cols):
            cur_x = round(cur_x + col_widths_mm[c - 1], 2)
            table_strokes.append([[cur_x, y0], [cur_x, y1]])

        # 4. Render cell texts
        if cells_data and font_glyphs:
            target_font_size = min(row_height_mm * 0.55, 6.5)
            font_scale = target_font_size / max(1.0, cap_height)

            cur_cell_y = y0
            for r in range(rows):
                cur_cell_x = x0
                row_cells = cells_data[r] if r < len(cells_data) else []
                
                # Baseline is positioned ~65% down the cell height
                baseline_y = cur_cell_y + (row_height_mm * 0.68)
                
                for c in range(cols):
                    col_w = col_widths_mm[c]
                    cell_text = str(row_cells[c]).strip() if c < len(row_cells) else ""
                    
                    if cell_text:
                        # Render letters of cell_text
                        letter_x = cur_cell_x + 2.5 # 2.5mm left padding
                        
                        for ch in cell_text:
                            g = font_glyphs.get(ch) or font_glyphs.get(ch.lower())
                            if not g:
                                letter_x += 4.0 * font_scale
                                continue
                            
                            char_strokes = g.get("strokes", [])
                            char_w = float(g.get("width", 12.0)) * font_scale
                            
                            # Clip if exceeding cell width
                            if letter_x + char_w > cur_cell_x + col_w - 1.0:
                                break

                            for st in char_strokes:
                                if not st or len(st) < 1:
                                    continue
                                stroke_pts = []
                                for pt in st:
                                    px = letter_x + float(pt[0]) * font_scale
                                    py = baseline_y - float(pt[1]) * font_scale
                                    stroke_pts.append([round(px, 3), round(py, 3)])
                                if len(stroke_pts) >= 2:
                                    table_strokes.append(stroke_pts)
                                elif len(stroke_pts) == 1:
                                    p0 = stroke_pts[0]
                                    table_strokes.append([[p0[0], p0[1]], [p0[0] + 0.1, p0[1] + 0.1]])

                            letter_x += char_w + 0.4

                    cur_cell_x += col_w
                cur_cell_y += row_height_mm

        return {
            "success": True,
            "strokes": table_strokes,
            "width_mm": total_width,
            "height_mm": total_height
        }


table_engine = TableEngine()
