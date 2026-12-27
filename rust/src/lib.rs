mod gcode;
mod glyphs;
mod line_profile;
mod paths;

use gcode::{Settings, Stats};
use paths::{Point, Stroke};
use std::{panic::catch_unwind, slice};

const PREPARED: u32 = 1;
const OPTIMIZE: u32 = 2;
const Y_ORIGIN: u32 = 4;
const FIRST_LETTER: u32 = 8;
const SKEW: u32 = 16;

#[repr(C)]
pub struct Geometry {
    flags: u32,
    rotation: u32,
    width: f64,
    height: f64,
    initial_y: f64,
    origin_x: f64,
    final_y: f64,
    skew_cos: f64,
    skew_sin: f64,
}

pub struct Job {
    points: Vec<Point>,
    ends: Vec<usize>,
    gcode: String,
    stats: Stats,
    source_points: usize,
}

#[repr(C)]
pub struct JobView {
    points: *const Point,
    point_count: usize,
    ends: *const usize,
    stroke_count: usize,
    gcode: *const u8,
    gcode_len: usize,
    source_points: usize,
    ink_strokes: usize,
    total_lines: usize,
    draw_length_mm: f64,
    travel_length_mm: f64,
    estimated_sec: f64,
    minutes: u64,
    seconds: u64,
}

fn rounded_coordinate(value: f64) -> f64 {
    // Decimal rounding matches Python's round(value, 6), including half cases.
    format!("{value:.6}").parse().expect("finite coordinate")
}

fn calculate(
    points: &[Point],
    ends: &[usize],
    lines: &[[usize; 2]],
    settings: &Settings,
    geometry: &Geometry,
) -> Option<Job> {
    if ends.last().copied().unwrap_or_default() != points.len()
        || points.iter().flatten().any(|x| !x.is_finite())
        || !matches!(geometry.rotation, 0 | 90 | 180 | 270)
    {
        return None;
    }
    let mut start = 0;
    let mut strokes: Vec<Stroke> = Vec::with_capacity(ends.len());
    for &end in ends {
        strokes.push(points.get(start..end)?.to_vec());
        start = end;
    }
    if !lines.is_empty() {
        let ranges: Vec<_> = lines.iter().map(|&[start, end]| (start, end)).collect();
        strokes = paths::serpentine(strokes, &ranges).ok()?;
    }
    if geometry.rotation != 0 || geometry.flags & (Y_ORIGIN | FIRST_LETTER) != 0 {
        for point in strokes.iter_mut().flatten() {
            let [mut x, mut y] = match (geometry.rotation, *point) {
                (90, [x, y]) => [geometry.height - y, x],
                (180, [x, y]) => [geometry.width - x, geometry.height - y],
                (270, [x, y]) => [y, geometry.width - x],
                (_, point) => point,
            };
            if geometry.flags & Y_ORIGIN != 0 {
                y = rounded_coordinate(y - geometry.initial_y);
            }
            if geometry.flags & FIRST_LETTER != 0 {
                x = rounded_coordinate(x - geometry.origin_x);
                y = rounded_coordinate(y + geometry.initial_y - geometry.final_y);
            }
            *point = [x, y];
        }
    }
    if geometry.flags & PREPARED == 0 {
        strokes = paths::prepare(strokes);
    }
    if geometry.flags & OPTIMIZE != 0 {
        strokes = paths::optimize(strokes);
    }
    if geometry.flags & SKEW != 0 {
        let (c, s) = (geometry.skew_cos, geometry.skew_sin);
        for point in strokes.iter_mut().flatten() {
            let [x, y] = *point;
            *point = [
                rounded_coordinate(x * c - y * s),
                rounded_coordinate(x * s + y * c),
            ];
        }
    }

    let (gcode, stats) = gcode::generate(&strokes, settings);
    let mut points_out = Vec::with_capacity(strokes.iter().map(Vec::len).sum());
    let mut ends_out = Vec::with_capacity(strokes.len());
    for stroke in strokes {
        points_out.extend(stroke);
        ends_out.push(points_out.len());
    }
    Some(Job {
        points: points_out,
        ends: ends_out,
        gcode,
        stats,
        source_points: points.len(),
    })
}

/// Simplify one batch without generating any motion commands.
///
/// # Safety
/// The caller owns aligned buffers of point_count pairs, stroke_count ends
/// and point_count writable mask bytes. The output must not alias an input.
#[no_mangle]
pub unsafe extern "C" fn pero_preparation_mask(
    points: *const Point,
    point_count: usize,
    ends: *const usize,
    stroke_count: usize,
    mask: *mut u8,
) -> u32 {
    if points.is_null() || ends.is_null() || mask.is_null()
        || point_count > isize::MAX as usize / std::mem::size_of::<Point>()
        || stroke_count > isize::MAX as usize / std::mem::size_of::<usize>()
    {
        return 0;
    }
    catch_unwind(|| {
        paths::preparation_mask(
            slice::from_raw_parts(points, point_count),
            slice::from_raw_parts(ends, stroke_count),
            slice::from_raw_parts_mut(mask, point_count),
        ) as u32
    })
    .unwrap_or(0)
}

// The caller supplies valid, contiguous buffers for the duration of this call.
#[no_mangle]
pub unsafe extern "C" fn pero_calculate(
    points: *const Point,
    point_count: usize,
    ends: *const usize,
    stroke_count: usize,
    lines: *const [usize; 2],
    line_count: usize,
    settings: *const Settings,
    geometry: *const Geometry,
) -> *mut Job {
    catch_unwind(|| {
        calculate(
            slice::from_raw_parts(points, point_count),
            slice::from_raw_parts(ends, stroke_count),
            slice::from_raw_parts(lines, line_count),
            &*settings,
            &*geometry,
        )
        .map_or(std::ptr::null_mut(), |job| Box::into_raw(Box::new(job)))
    })
    .unwrap_or(std::ptr::null_mut())
}

// Views remain valid until the corresponding job is freed.
#[no_mangle]
pub unsafe extern "C" fn pero_view(job: *const Job, out: *mut JobView) {
    let job = &*job;
    out.write(JobView {
        points: job.points.as_ptr(),
        point_count: job.points.len(),
        ends: job.ends.as_ptr(),
        stroke_count: job.ends.len(),
        gcode: job.gcode.as_ptr(),
        gcode_len: job.gcode.len(),
        source_points: job.source_points,
        ink_strokes: job.stats.stroke_count,
        total_lines: job.stats.total_lines,
        draw_length_mm: job.stats.draw_length_mm,
        travel_length_mm: job.stats.travel_length_mm,
        estimated_sec: job.stats.estimated_sec,
        minutes: job.stats.minutes,
        seconds: job.stats.seconds,
    });
}

#[no_mangle]
pub unsafe extern "C" fn pero_free(job: *mut Job) {
    if !job.is_null() {
        drop(Box::from_raw(job));
    }
}
