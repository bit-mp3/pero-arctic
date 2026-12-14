use crate::paths::Point;
use std::slice;

#[repr(C)]
pub struct GlyphTransform {
    pen_x: f64,
    pen_y: f64,
    jitter_x: f64,
    jitter_y: f64,
    scale_x: f64,
    scale_y: f64,
    slant: f64,
    amplitude: f64,
    phase: f64,
    cap_height: f64,
    cosine: f64,
    sine: f64,
    rotate: u32,
    on_baseline: u32,
}

fn round_mm(value: f64) -> f64 {
    let scaled = value * 1000.0;
    // Near decimal midpoints the binary multiplication can obscure which side
    // the original value lies on. Format the original value in those cases.
    if scaled.abs() >= 4e15
        || (scaled.fract().abs() - 0.5).abs() <= f64::EPSILON * scaled.abs()
    {
        return format!("{value:.3}").parse().unwrap_or(value);
    }
    scaled.round() / 1000.0
}

impl GlyphTransform {
    fn apply(&self, input: &[Point], output: &mut [Point]) {
        let phase_y = self.phase * 0.7;
        let phase_x_sine = self.phase.sin();
        let phase_y_sine = phase_y.sin();
        for (&[x, y], target) in input.iter().zip(output) {
            let mut ink_x = x + y * self.slant;
            let mut ink_y = y;
            if self.amplitude != 0.0 {
                ink_x += self.amplitude * ((y / self.cap_height * 17.0 + self.phase).sin() - phase_x_sine);
                let wave_y = self.amplitude * 0.65 * ((x / self.cap_height * 21.0 + phase_y).sin() - phase_y_sine);
                ink_y += wave_y;
                if self.on_baseline != 0 {
                    ink_y -= wave_y;
                }
            }
            let px = ink_x * self.scale_x;
            let py = -ink_y * self.scale_y;
            let (px, py) = if self.rotate != 0 {
                (px * self.cosine - py * self.sine, px * self.sine + py * self.cosine)
            } else {
                (px, py)
            };
            *target = [round_mm(self.pen_x + px + self.jitter_x), round_mm(self.pen_y + py + self.jitter_y)];
        }
    }
}

/// The caller owns distinct input and output buffers of `length` points and a
/// live transform for the duration of this call.
#[no_mangle]
pub unsafe extern "C" fn pero_transform_glyph(
    input: *const Point,
    output: *mut Point,
    length: usize,
    transform: *const GlyphTransform,
) {
    let input = slice::from_raw_parts(input, length);
    let output = slice::from_raw_parts_mut(output, length);
    (*transform).apply(input, output);
}
