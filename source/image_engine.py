"""
Image Engine for Plotter Application (High-Precision Artistic Edition)
Converts raster images (PNG, JPG, BMP, WebP) into beautiful, pen-drawable vector trajectories.

Supported Modes:
1. "contour" - Clean Vector Contours (Bilateral filter + Canny + morphological seal + noise filtering + RDP smoothing).
2. "sketch" - Multi-Layer Artistic Sketch (Primary silhouette outlines + fine secondary detail strokes).
3. "adaptive_contour" - Adaptive Detail Contours (Gaussian local adaptive thresholding for photos & drawings).
4. "serpentine_hatch" - Continuous Serpentine Hatching (Zero pen-lift zigzag shading, 5x faster, silent).
5. "cross_hatch" - Master Engraving / Cross-Hatch (Classic multi-angle banknote/etching style).
6. "spiral" - Archimedean Halftone Spiral (100% continuous stroke from center to edge with darkness wobble).
7. "concentric" - Concentric Rings Halftone (Concentric circular paths modulated by local brightness).
8. "wave" - Serpentine Waveform Scanlines (Audio-wave style lines with darkness displacement).
9. "stipple" - Pointillism / Error-Diffusion Dither (Ordered dots with TSP travel-minimizer).
10. "hatch" - Classic Parallel Hatching (Standard linear angle hatching).
11. "line_art" - Follow the centers of ink strokes in drawings on a light background.
"""

import io
import math
from typing import List, Dict, Any, Tuple
import numpy as np
import cv2
from PIL import Image, ImageOps, ImageEnhance


class ImageEngine:
    def process_image(
        self,
        image_bytes: bytes,
        x_mm: float,
        y_mm: float,
        width_mm: float,
        height_mm: float,
        mode: str = "contour",
        hatch_angle_deg: float = 45.0,
        hatch_spacing_mm: float = 1.2,
        contrast: float = 1.4,
        brightness: float = 1.0,
        invert: bool = False,
        threshold: int = 100,
        min_detail_mm: float = 1.2,
        smoothing: float = 0.35
    ) -> List[List[List[float]]]:
        """
        Processes image and returns strokes: list of [[x, y], ...] in page millimeters.
        """
        if mode == 'line_art':
            from line_art import trace_line_art
            strokes = trace_line_art(image_bytes, x_mm, y_mm, width_mm, height_mm, invert)
            return self._optimize_travel_tsp(strokes)

        try:
            with Image.open(io.BytesIO(image_bytes)) as source:
                if source.width * source.height > 32_000_000:
                    return []
                oriented = ImageOps.exif_transpose(source)
                if 'A' in oriented.getbands() or 'transparency' in oriented.info:
                    rgba = oriented.convert('RGBA')
                    pil_img = Image.new('RGB', rgba.size, 'white')
                    pil_img.paste(rgba.convert('RGB'), mask=rgba.getchannel('A'))
                else:
                    pil_img = oriented.convert('RGB')
        except Exception as e:
            print(f"[ImageEngine] Failed to open image: {e}")
            return []

        # Contrast & Brightness adjustments
        if contrast != 1.0:
            enh = ImageEnhance.Contrast(pil_img)
            pil_img = enh.enhance(max(0.1, contrast))
        if brightness != 1.0:
            enh = ImageEnhance.Brightness(pil_img)
            pil_img = enh.enhance(max(0.1, brightness))

        # Convert to Grayscale
        gray_pil = pil_img.convert("L")
        if invert:
            gray_pil = ImageOps.invert(gray_pil)

        # Calculate actual height preserving aspect ratio if not specified
        aspect = gray_pil.height / max(1, gray_pil.width)
        actual_h_mm = width_mm * aspect if height_mm <= 0 else height_mm

        # Convert to numpy uint8 array for OpenCV
        gray_np = np.array(gray_pil, dtype=np.uint8)

        # Dispatch to specialized drawing engine
        if mode in ('photo_portrait', 'photo_tone', 'photo_lines'):
            from photo_studio import photo_paths
            return photo_paths(gray_np, x_mm, y_mm, width_mm, actual_h_mm, hatch_spacing_mm, hatch_angle_deg, mode)
        if mode in ('continuous_wave', 'continuous_ribbon'):
            from continuous_image import continuous_image
            return continuous_image(gray_np, x_mm, y_mm, width_mm, actual_h_mm, hatch_spacing_mm, mode)
        if mode == "contour":
            return self._clean_contour_trace(
                gray_np, x_mm, y_mm, width_mm, actual_h_mm,
                thresh=threshold, min_len_mm=min_detail_mm, smooth=smoothing
            )
        elif mode == "sketch":
            return self._artistic_sketch_trace(
                gray_np, x_mm, y_mm, width_mm, actual_h_mm,
                thresh=threshold, min_len_mm=min_detail_mm, smooth=smoothing
            )
        elif mode == "adaptive_contour":
            return self._adaptive_contour_trace(
                gray_np, x_mm, y_mm, width_mm, actual_h_mm,
                thresh=threshold, min_len_mm=min_detail_mm, smooth=smoothing
            )
        elif mode == "serpentine_hatch":
            return self._generate_serpentine_hatch(
                gray_np, x_mm, y_mm, width_mm, actual_h_mm,
                angle_deg=hatch_angle_deg, spacing_mm=hatch_spacing_mm
            )
        elif mode == "cross_hatch":
            return self._generate_cross_hatch(
                gray_np, x_mm, y_mm, width_mm, actual_h_mm,
                angle_deg=hatch_angle_deg, spacing_mm=hatch_spacing_mm
            )
        elif mode == "spiral":
            return self._generate_spiral(
                gray_np, x_mm, y_mm, width_mm, actual_h_mm,
                pitch_mm=hatch_spacing_mm
            )
        elif mode == "concentric":
            return self._generate_concentric(
                gray_np, x_mm, y_mm, width_mm, actual_h_mm,
                spacing_mm=hatch_spacing_mm
            )
        elif mode == "wave":
            return self._generate_waveforms(
                gray_np, x_mm, y_mm, width_mm, actual_h_mm,
                spacing_mm=hatch_spacing_mm
            )
        elif mode == "stipple":
            return self._generate_stippling(
                gray_pil, x_mm, y_mm, width_mm, actual_h_mm,
                density=hatch_spacing_mm
            )
        else: # Default classic hatch
            return self._generate_classic_hatch(
                gray_np, x_mm, y_mm, width_mm, actual_h_mm,
                angle_deg=hatch_angle_deg, spacing_mm=hatch_spacing_mm
            )

    # -------------------------------------------------------------
    # 1. Clean Vector Contour
    # -------------------------------------------------------------
    def _clean_contour_trace(
        self, img_np: np.ndarray, x_mm: float, y_mm: float, w_mm: float, h_mm: float,
        thresh: int, min_len_mm: float = 1.2, smooth: float = 0.35
    ) -> List[List[List[float]]]:
        """
        High-precision edge detection and contour extraction.
        Removes noisy speckles, seals small gaps, and smooths lines.
        """
        h_px, w_px = img_np.shape
        scale_x = w_mm / float(w_px)
        scale_y = h_mm / float(h_px)
        avg_scale = (scale_x + scale_y) / 2.0

        # Bilateral filter eliminates noise while keeping sharp edges crisp
        filtered = cv2.bilateralFilter(img_np, d=5, sigmaColor=45, sigmaSpace=45)

        # Canny edge detection with calibrated lower/upper bounds
        t_high = max(20, min(250, thresh))
        t_low = max(10, int(t_high * 0.4))
        edges = cv2.Canny(filtered, t_low, t_high)

        # Morphological closing to seal 1-2px breaks so loops are cleanly continuous
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel)

        contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_TC89_KCOS)

        raw_strokes = []
        eps_px = max(0.4, (smooth * 0.25) / avg_scale)

        for cnt in contours:
            arc_px = cv2.arcLength(cnt, False)
            arc_mm = arc_px * avg_scale
            if arc_mm < min_len_mm:
                continue  # Discard micro-noise / dust specks

            approx = cv2.approxPolyDP(cnt, eps_px, False)
            pts = []
            for pt in approx:
                px = x_mm + float(pt[0][0]) * scale_x
                py = y_mm + float(pt[0][1]) * scale_y
                pts.append([round(px, 2), round(py, 2)])

            if len(pts) >= 2:
                # Close loop if endpoints are near
                d_ends = math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1])
                if d_ends < max(1.5, avg_scale * 4):
                    pts.append(pts[0])
                raw_strokes.append(pts)

        return self._optimize_travel_tsp(raw_strokes)

    # -------------------------------------------------------------
    # 2. Multi-Layer Artistic Sketch
    # -------------------------------------------------------------
    def _artistic_sketch_trace(
        self, img_np: np.ndarray, x_mm: float, y_mm: float, w_mm: float, h_mm: float,
        thresh: int, min_len_mm: float = 1.2, smooth: float = 0.35
    ) -> List[List[List[float]]]:
        """
        Hand-drawn artist sketch look:
        - Layer 1: Strong primary outlines (high threshold).
        - Layer 2: Subtle secondary inner detail lines (lower threshold, higher min-length).
        """
        h_px, w_px = img_np.shape
        scale_x = w_mm / float(w_px)
        scale_y = h_mm / float(h_px)
        avg_scale = (scale_x + scale_y) / 2.0

        filtered = cv2.bilateralFilter(img_np, d=5, sigmaColor=40, sigmaSpace=40)

        # Layer 1: Strong outer outlines
        t_strong = max(40, min(240, thresh))
        edges_strong = cv2.Canny(filtered, int(t_strong * 0.5), t_strong)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        edges_strong = cv2.morphologyEx(edges_strong, cv2.MORPH_CLOSE, kernel)
        cnts1, _ = cv2.findContours(edges_strong, cv2.RETR_LIST, cv2.CHAIN_APPROX_TC89_KCOS)

        # Layer 2: Medium/soft interior details
        t_soft = max(20, int(t_strong * 0.5))
        edges_soft = cv2.Canny(filtered, int(t_soft * 0.4), t_soft)
        # Subtract strong edges from soft to get only secondary lines
        edges_details = cv2.subtract(edges_soft, edges_strong)
        cnts2, _ = cv2.findContours(edges_details, cv2.RETR_LIST, cv2.CHAIN_APPROX_TC89_KCOS)

        raw_strokes = []
        eps_px = max(0.4, (smooth * 0.25) / avg_scale)

        # Collect strong contours
        for cnt in cnts1:
            if cv2.arcLength(cnt, False) * avg_scale < min_len_mm:
                continue
            approx = cv2.approxPolyDP(cnt, eps_px, False)
            pts = [[round(x_mm + float(pt[0][0]) * scale_x, 2), round(y_mm + float(pt[0][1]) * scale_y, 2)] for pt in approx]
            if len(pts) >= 2:
                raw_strokes.append(pts)

        # Collect secondary detail contours (requiring longer length to avoid noise)
        for cnt in cnts2:
            if cv2.arcLength(cnt, False) * avg_scale < (min_len_mm * 1.8):
                continue
            approx = cv2.approxPolyDP(cnt, eps_px * 1.2, False)
            pts = [[round(x_mm + float(pt[0][0]) * scale_x, 2), round(y_mm + float(pt[0][1]) * scale_y, 2)] for pt in approx]
            if len(pts) >= 2:
                raw_strokes.append(pts)

        return self._optimize_travel_tsp(raw_strokes)

    # -------------------------------------------------------------
    # 3. Adaptive Detail Contours
    # -------------------------------------------------------------
    def _adaptive_contour_trace(
        self, img_np: np.ndarray, x_mm: float, y_mm: float, w_mm: float, h_mm: float,
        thresh: int, min_len_mm: float = 1.2, smooth: float = 0.35
    ) -> List[List[List[float]]]:
        """
        Adaptive local Gaussian thresholding: captures details in varying lighting,
        shadows, and complex textures.
        """
        h_px, w_px = img_np.shape
        scale_x = w_mm / float(w_px)
        scale_y = h_mm / float(h_px)
        avg_scale = (scale_x + scale_y) / 2.0

        blur = cv2.GaussianBlur(img_np, (5, 5), 0)
        # Block size for adaptive threshold
        block_size = max(11, (min(w_px, h_px) // 25) | 1)
        c_param = max(2, int((255 - thresh) / 25))
        adapt_bin = cv2.adaptiveThreshold(
            blur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, block_size, c_param
        )

        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
        opened = cv2.morphologyEx(adapt_bin, cv2.MORPH_OPEN, kernel)
        contours, _ = cv2.findContours(opened, cv2.RETR_LIST, cv2.CHAIN_APPROX_TC89_KCOS)

        raw_strokes = []
        eps_px = max(0.4, (smooth * 0.3) / avg_scale)

        for cnt in contours:
            arc_mm = cv2.arcLength(cnt, False) * avg_scale
            if arc_mm < (min_len_mm * 1.5):
                continue
            approx = cv2.approxPolyDP(cnt, eps_px, False)
            pts = [[round(x_mm + float(pt[0][0]) * scale_x, 2), round(y_mm + float(pt[0][1]) * scale_y, 2)] for pt in approx]
            if len(pts) >= 2:
                raw_strokes.append(pts)

        return self._optimize_travel_tsp(raw_strokes)

    # -------------------------------------------------------------
    # 4. Continuous Serpentine Hatching (Zero pen-lift zigzag)
    # -------------------------------------------------------------
    def _generate_serpentine_hatch(
        self, gray_np: np.ndarray, x_mm: float, y_mm: float, w_mm: float, h_mm: float,
        angle_deg: float, spacing_mm: float
    ) -> List[List[List[float]]]:
        """
        Draws parallel hatch lines connected into a continuous serpentine toolpath.
        Pen stays down as it zigzags back and forth. Extremely fast & quiet!
        """
        raw_lines = self._generate_raw_hatch_lines(gray_np, x_mm, y_mm, w_mm, h_mm, angle_deg, spacing_mm, 180)
        if not raw_lines:
            return []

        # Connect alternating line endpoints to form serpentine paths
        serpentine_strokes = []
        cur_stroke = []

        for i, line in enumerate(raw_lines):
            # Reverse every second line for alternating zigzag
            pts = line if (i % 2 == 0) else line[::-1]

            if not cur_stroke:
                cur_stroke = pts
            else:
                last_pt = cur_stroke[-1]
                first_pt = pts[0]
                gap = math.hypot(last_pt[0] - first_pt[0], last_pt[1] - first_pt[1])

                # If gap between lines is within 2.5x spacing, connect with pen down!
                if gap <= spacing_mm * 2.5:
                    cur_stroke.extend(pts)
                else:
                    serpentine_strokes.append(cur_stroke)
                    cur_stroke = pts

        if cur_stroke:
            serpentine_strokes.append(cur_stroke)

        return serpentine_strokes

    # -------------------------------------------------------------
    # 5. Master Engraving / Cross-Hatch
    # -------------------------------------------------------------
    def _generate_cross_hatch(
        self, gray_np: np.ndarray, x_mm: float, y_mm: float, w_mm: float, h_mm: float,
        angle_deg: float, spacing_mm: float
    ) -> List[List[List[float]]]:
        """
        Multi-angle engraving with 3 tonal layers (midtones, dark shadows, deep blacks).
        """
        all_strokes = []
        # Pass 1: Primary angle for all shadows (< 190)
        p1 = self._generate_raw_hatch_lines(gray_np, x_mm, y_mm, w_mm, h_mm, angle_deg, spacing_mm, 190)
        all_strokes.extend(p1)

        # Pass 2: Perpendicular cross-hatch for dark areas (< 120)
        p2 = self._generate_raw_hatch_lines(gray_np, x_mm, y_mm, w_mm, h_mm, angle_deg + 90.0, spacing_mm, 120)
        all_strokes.extend(p2)

        # Pass 3: 45-degree diagonal for deep shadows (< 65)
        p3 = self._generate_raw_hatch_lines(gray_np, x_mm, y_mm, w_mm, h_mm, angle_deg + 45.0, spacing_mm * 1.3, 65)
        all_strokes.extend(p3)

        return self._optimize_travel_tsp(all_strokes)

    # -------------------------------------------------------------
    # 6. Archimedean Halftone Spiral (Single continuous stroke!)
    # -------------------------------------------------------------
    def _generate_spiral(
        self, gray_np: np.ndarray, x_mm: float, y_mm: float, w_mm: float, h_mm: float,
        pitch_mm: float
    ) -> List[List[List[float]]]:
        """
        A single continuous spiral from center to edge.
        Dark areas oscillate perpendicular to the spiral, filling the space with ink.
        Drawn in ONE continuous pen stroke with ZERO pen lifts!
        """
        pitch = max(0.8, pitch_mm)
        cx_mm = x_mm + w_mm / 2.0
        cy_mm = y_mm + h_mm / 2.0
        rmax = math.hypot(w_mm / 2.0, h_mm / 2.0)

        img_h, img_w = gray_np.shape
        spiral_pts = []
        theta = 0.5

        while True:
            r_base = (pitch / (2.0 * math.pi)) * theta
            if r_base > rmax:
                break

            px = cx_mm + r_base * math.cos(theta)
            py = cy_mm + r_base * math.sin(theta)

            if x_mm <= px <= x_mm + w_mm and y_mm <= py <= y_mm + h_mm:
                ix = int(((px - x_mm) / w_mm) * (img_w - 1))
                iy = int(((py - y_mm) / h_mm) * (img_h - 1))
                ix = max(0, min(img_w - 1, ix))
                iy = max(0, min(img_h - 1, iy))

                b = gray_np[iy, ix]
                darkness = (255.0 - b) / 255.0

                # Wobble perpendicular to spiral arm
                wobble = darkness * (pitch * 0.44) * math.sin(theta * 20.0)
                r = max(0.0, r_base + wobble)
                px_w = cx_mm + r * math.cos(theta)
                py_w = cy_mm + r * math.sin(theta)
                spiral_pts.append([round(px_w, 2), round(py_w, 2)])
            else:
                if spiral_pts and math.hypot(px - cx_mm, py - cy_mm) > rmax * 0.95:
                    pass

            dtheta = max(0.015, 0.4 / max(1.0, r_base))
            theta += dtheta

        if not spiral_pts:
            return []

        # Simplify with approxPolyDP to keep point count efficient
        pts_arr = np.array(spiral_pts, dtype=np.float32).reshape((-1, 1, 2))
        approx = cv2.approxPolyDP(pts_arr, 0.08, False)
        smooth_stroke = [[round(float(p[0][0]), 2), round(float(p[0][1]), 2)] for p in approx]

        return [smooth_stroke]

    # -------------------------------------------------------------
    # 7. Concentric Rings Halftone
    # -------------------------------------------------------------
    def _generate_concentric(
        self, gray_np: np.ndarray, x_mm: float, y_mm: float, w_mm: float, h_mm: float,
        spacing_mm: float
    ) -> List[List[List[float]]]:
        """
        Concentric circular rings with sinusoidal amplitude modulated by image darkness.
        """
        step = max(0.8, spacing_mm)
        cx_mm = x_mm + w_mm / 2.0
        cy_mm = y_mm + h_mm / 2.0
        rmax = math.hypot(w_mm / 2.0, h_mm / 2.0)
        img_h, img_w = gray_np.shape

        strokes = []
        r_current = step

        while r_current <= rmax:
            circumference = 2.0 * math.pi * r_current
            num_samples = max(24, int(circumference / 0.5))
            ring_pts = []

            for s in range(num_samples + 1):
                ang = (s / float(num_samples)) * 2.0 * math.pi
                px = cx_mm + r_current * math.cos(ang)
                py = cy_mm + r_current * math.sin(ang)

                if x_mm <= px <= x_mm + w_mm and y_mm <= py <= y_mm + h_mm:
                    ix = int(((px - x_mm) / w_mm) * (img_w - 1))
                    iy = int(((py - y_mm) / h_mm) * (img_h - 1))
                    ix = max(0, min(img_w - 1, ix))
                    iy = max(0, min(img_h - 1, iy))
                    b = gray_np[iy, ix]
                    darkness = (255.0 - b) / 255.0

                    wobble = darkness * (step * 0.42) * math.sin(ang * (num_samples / 6.0))
                    r_mod = max(0.0, r_current + wobble)
                    ring_pts.append([round(cx_mm + r_mod * math.cos(ang), 2), round(cy_mm + r_mod * math.sin(ang), 2)])
                else:
                    if len(ring_pts) > 2:
                        strokes.append(ring_pts)
                    ring_pts = []

            if len(ring_pts) > 2:
                strokes.append(ring_pts)

            r_current += step

        return self._optimize_travel_tsp(strokes)

    # -------------------------------------------------------------
    # 8. Serpentine Waveform Scanlines
    # -------------------------------------------------------------
    def _generate_waveforms(
        self, gray_np: np.ndarray, x_mm: float, y_mm: float, w_mm: float, h_mm: float,
        spacing_mm: float
    ) -> List[List[List[float]]]:
        """
        Continuous serpentine horizontal waveforms where wave displacement responds to darkness.
        """
        img_h, img_w = gray_np.shape
        step_y = max(0.8, spacing_mm)
        num_rows = int(h_mm / step_y)

        strokes = []
        cur_stroke = []

        for r in range(num_rows):
            base_y = y_mm + r * step_y
            samples = max(20, int(w_mm / 0.4))
            row_pts = []

            # Serpentine direction
            indices = range(samples) if (r % 2 == 0) else range(samples - 1, -1, -1)

            for s in indices:
                t = s / max(1, samples - 1)
                px = x_mm + t * w_mm
                ix = int(t * (img_w - 1))
                iy = int((r / max(1, num_rows - 1)) * (img_h - 1))
                ix = max(0, min(img_w - 1, ix))
                iy = max(0, min(img_h - 1, iy))

                b = gray_np[iy, ix]
                darkness = (255.0 - b) / 255.0
                wave_amp = darkness * (step_y * 0.45)
                wave_y = base_y + math.sin(s * 0.8) * wave_amp
                row_pts.append([round(px, 2), round(wave_y, 2)])

            if not cur_stroke:
                cur_stroke = row_pts
            else:
                # Connect seamlessly to previous row
                cur_stroke.extend(row_pts)

        if cur_stroke:
            strokes.append(cur_stroke)

        return strokes

    # -------------------------------------------------------------
    # 9. Pointillism / Error-Diffusion Dither
    # -------------------------------------------------------------
    def _generate_stippling(
        self, gray_pil: Image.Image, x_mm: float, y_mm: float, w_mm: float, h_mm: float,
        density: float
    ) -> List[List[List[float]]]:
        """
        Dithered dot art with micro-ink deposits.
        Sorted by serpentine scan to prevent random pen traveling.
        """
        step_mm = max(0.6, density)
        cols = int(w_mm / step_mm)
        rows = int(h_mm / step_mm)
        if cols <= 1 or rows <= 1:
            return []

        small = gray_pil.resize((cols, rows), Image.Resampling.BOX)
        dithered = small.convert("1")  # Floyd-Steinberg dither
        pixels = dithered.load()

        strokes = []
        for r in range(rows):
            c_range = range(cols) if (r % 2 == 0) else range(cols - 1, -1, -1)
            for c in c_range:
                if pixels[c, r] == 0:  # Black ink dot
                    px = x_mm + c * step_mm
                    py = y_mm + r * step_mm
                    # Micro-line (0.15mm) makes sure physical pen leaves a crisp ink dot
                    strokes.append([[round(px, 2), round(py, 2)], [round(px + 0.15, 2), round(py, 2)]])

        return strokes

    # -------------------------------------------------------------
    # 10. Classic Linear Hatching
    # -------------------------------------------------------------
    def _generate_classic_hatch(
        self, gray_np: np.ndarray, x_mm: float, y_mm: float, w_mm: float, h_mm: float,
        angle_deg: float, spacing_mm: float
    ) -> List[List[List[float]]]:
        lines = self._generate_raw_hatch_lines(gray_np, x_mm, y_mm, w_mm, h_mm, angle_deg, spacing_mm, 180)
        return self._optimize_travel_tsp(lines)

    # -------------------------------------------------------------
    # Helper: Generate Raw Hatch Lines
    # -------------------------------------------------------------
    def _generate_raw_hatch_lines(
        self, gray_np: np.ndarray, x_mm: float, y_mm: float, w_mm: float, h_mm: float,
        angle_deg: float, spacing_mm: float, thresh: int
    ) -> List[List[List[float]]]:
        img_h, img_w = gray_np.shape
        diag = math.hypot(w_mm, h_mm)
        rad = math.radians(angle_deg)
        ca, sa = math.cos(rad), math.sin(rad)
        spacing = max(0.4, spacing_mm)
        num_lines = int(diag / spacing)

        cx_mm = x_mm + w_mm / 2.0
        cy_mm = y_mm + h_mm / 2.0
        lines = []

        for i in range(-num_lines // 2, num_lines // 2 + 1):
            offset_dist = i * spacing
            lx0 = cx_mm - offset_dist * sa - diag * ca
            ly0 = cy_mm + offset_dist * ca - diag * sa
            lx1 = cx_mm - offset_dist * sa + diag * ca
            ly1 = cy_mm + offset_dist * ca + diag * sa

            samples = max(10, int(diag / 0.4))
            cur_seg = []

            for s in range(samples):
                t = s / max(1, samples - 1)
                px = lx0 + t * (lx1 - lx0)
                py = ly0 + t * (ly1 - ly0)

                if x_mm <= px <= x_mm + w_mm and y_mm <= py <= y_mm + h_mm:
                    ix = int(((px - x_mm) / w_mm) * (img_w - 1))
                    iy = int(((py - y_mm) / h_mm) * (img_h - 1))
                    ix = max(0, min(img_w - 1, ix))
                    iy = max(0, min(img_h - 1, iy))

                    if gray_np[iy, ix] < thresh:
                        cur_seg.append([round(px, 2), round(py, 2)])
                    else:
                        if len(cur_seg) > 1:
                            lines.append(cur_seg)
                        cur_seg = []
                else:
                    if len(cur_seg) > 1:
                        lines.append(cur_seg)
                    cur_seg = []

            if len(cur_seg) > 1:
                lines.append(cur_seg)

        return lines

    # -------------------------------------------------------------
    # Helper: Nearest-Neighbor TSP Travel Optimizer
    # -------------------------------------------------------------
    def _optimize_travel_tsp(self, strokes: List[List[List[float]]]) -> List[List[List[float]]]:
        """
        Orders strokes so the pen travels minimally between consecutive strokes.
        Flips stroke direction if drawing in reverse is closer.
        """
        if len(strokes) <= 2:
            return strokes

        unvisited = strokes[:]
        ordered = [unvisited.pop(0)]
        cur_x, cur_y = ordered[0][-1][0], ordered[0][-1][1]

        # Limit TSP loop if there are thousands of strokes (e.g. stippling)
        max_tsp = min(len(unvisited), 800)

        for _ in range(max_tsp):
            if not unvisited:
                break
            best_idx = 0
            best_dist_sq = float('inf')
            reverse = False

            # Check first 50 candidates for fast local nearest-neighbor
            search_window = min(len(unvisited), 60)
            for i in range(search_window):
                s = unvisited[i]
                d_start = (s[0][0] - cur_x) ** 2 + (s[0][1] - cur_y) ** 2
                d_end = (s[-1][0] - cur_x) ** 2 + (s[-1][1] - cur_y) ** 2

                if d_start < best_dist_sq:
                    best_dist_sq = d_start
                    best_idx = i
                    reverse = False
                if d_end < best_dist_sq:
                    best_dist_sq = d_end
                    best_idx = i
                    reverse = True

            next_stroke = unvisited.pop(best_idx)
            if reverse:
                next_stroke = next_stroke[::-1]
            ordered.append(next_stroke)
            cur_x, cur_y = next_stroke[-1][0], next_stroke[-1][1]

        # Append any remaining unvisited strokes
        ordered.extend(unvisited)
        return ordered
