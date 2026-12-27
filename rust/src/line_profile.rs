//! Horizontal half-millimetre bins for line_compaction.profile.
use crate::paths::Point;
use std::{panic::catch_unwind, slice};

const BIN: f64 = 0.5;

// Python's min and max keep the first value in a tie, including signed zeros.
fn include(bounds: &mut Point, y: f64) {
    if y < bounds[0] {
        bounds[0] = y;
    }
    if y > bounds[1] {
        bounds[1] = y;
    }
}

fn key(x: f64) -> i32 {
    (x / BIN).floor() as i32
}

fn profile(
    points: &[Point],
    ends: &[usize],
    radius: usize,
    keys: &mut [i32],
    bounds: &mut [Point],
) -> Option<usize> {
    if points.is_empty() || ends.last() != Some(&points.len()) || radius > 64 {
        return None;
    }
    let (mut first, mut last) = (i32::MAX, i32::MIN);
    for &[x, y] in points {
        if !x.is_finite() || !y.is_finite() || x.abs() > 1e6 || y.abs() > 1e6 {
            return None;
        }
        let k = key(x);
        first = first.min(k);
        last = last.max(k);
    }
    let width = (last - first + 1) as usize;
    let padded = width + 2 * radius;
    if padded > keys.len() || padded > bounds.len() {
        return None;
    }
    let mut raw = vec![[f64::INFINITY, f64::NEG_INFINITY]; width];
    let mut order = Vec::with_capacity(width);
    let mut start = 0;
    for &end in ends {
        let stroke = points.get(start..end)?;
        start = end;
        if stroke.is_empty() {
            continue;
        }
        // A dot is one zero-length segment.
        for i in 0..(stroke.len() - 1).max(1) {
            let [x1, y1] = stroke[i];
            let [x2, y2] = stroke[(i + 1).min(stroke.len() - 1)];
            let (lo, hi) = if x2 < x1 { (x2, x1) } else { (x1, x2) };
            for k in key(lo)..=key(hi) {
                let index = (k - first) as usize;
                let slot = &mut raw[index];
                if slot[0] == f64::INFINITY {
                    order.push(index);
                }
                if (x2 - x1).abs() < 1e-9 {
                    include(slot, y1);
                    include(slot, y2);
                } else {
                    let left = f64::from(k) * BIN;
                    let right = f64::from(k + 1) * BIN;
                    let a = if left > lo { left } else { lo };
                    let b = if right < hi { right } else { hi };
                    // Keep the Python operation order. A precomputed slope
                    // can change the last bit and the chosen line spacing.
                    include(slot, y1 + (a - x1) * (y2 - y1) / (x2 - x1));
                    include(slot, y1 + (b - x1) * (y2 - y1) / (x2 - x1));
                }
            }
        }
    }
    // Both passes respect dictionary insertion order, even right to left.
    let mut positions = vec![usize::MAX; padded];
    let mut used = 0;
    for index in order {
        for target in index..=index + 2 * radius {
            let position = &mut positions[target];
            if *position == usize::MAX {
                *position = used;
                keys[used] = first + target as i32 - radius as i32;
                bounds[used] = raw[index];
                used += 1;
            } else {
                include(&mut bounds[*position], raw[index][0]);
                include(&mut bounds[*position], raw[index][1]);
            }
        }
    }
    Some(used)
}

/// Returns the number of bins written, or zero to use the Python implementation.
///
/// # Safety
/// Inputs must be aligned readable buffers of point_count pairs and
/// stroke_count offsets. Outputs must be disjoint, aligned writable buffers
/// of capacity keys and capacity pairs, neither aliasing the inputs.
#[no_mangle]
pub unsafe extern "C" fn pero_line_profile(
    points: *const Point,
    point_count: usize,
    ends: *const usize,
    stroke_count: usize,
    radius: usize,
    keys: *mut i32,
    bounds: *mut Point,
    capacity: usize,
) -> usize {
    if points.is_null() || ends.is_null() || keys.is_null() || bounds.is_null()
        || capacity > 4096
        || point_count > isize::MAX as usize / std::mem::size_of::<Point>()
        || stroke_count > isize::MAX as usize / std::mem::size_of::<usize>()
    {
        return 0;
    }
    catch_unwind(|| {
        profile(
            slice::from_raw_parts(points, point_count),
            slice::from_raw_parts(ends, stroke_count),
            radius,
            slice::from_raw_parts_mut(keys, capacity),
            slice::from_raw_parts_mut(bounds, capacity),
        )
    }).ok().flatten().unwrap_or(0)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dots_descending_segments_and_inclusive_boundaries() {
        let points = [[1.0, -0.0], [0.5, 1.0], [-0.5, 3.0], [0.0, 0.0], [0.0, 4.0]];
        let mut keys = [0; 6];
        let mut bounds = [[0.; 2]; 6];
        assert_eq!(profile(&points, &[0, 1, 3, 5], 0, &mut keys, &mut bounds), Some(4));
        assert_eq!(&keys[..4], &[2, -1, 0, 1]);
        assert_eq!(bounds[0][0].to_bits(), (-0.0f64).to_bits());
        assert_eq!(&bounds[1..4], &[[2., 3.], [0., 4.], [1., 1.]]);
        assert_eq!(profile(&points, &[1, 3, 5], 1, &mut keys, &mut bounds), Some(6));
        assert_eq!(keys, [1, 2, 3, -2, -1, 0]);
        assert_eq!(bounds[0], [0., 4.]);
    }

    #[test]
    fn unsupported_ranges_and_malformed_offsets_fall_back() {
        let points = [[0.0, 0.0], [2.0, 1.0]];
        let mut keys = [0; 5];
        let mut bounds = [[0.; 2]; 5];
        for ends in [&[2, 1, 2][..], &[3, 2], &[0], &[]] {
            assert!(profile(&points, ends, 0, &mut keys, &mut bounds).is_none());
        }
        assert!(profile(&points, &[2], 1, &mut keys, &mut bounds).is_none());
        assert!(profile(&[[f64::NAN, 1.0]], &[1], 0, &mut keys, &mut bounds).is_none());
    }
}
