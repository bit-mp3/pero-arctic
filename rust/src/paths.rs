pub type Point = [f64; 2];
pub type Stroke = Vec<Point>;

const TOLERANCE_MM: f64 = 0.02;
const INVALID_LINE: &str = "Некорректные границы строки для печати змейкой";

pub fn prepare(strokes: Vec<Stroke>) -> Vec<Stroke> {
    strokes
        .into_iter()
        .filter(|stroke| !stroke.is_empty())
        .map(simplify)
        .collect()
}

fn simplify(mut stroke: Stroke) -> Stroke {
    stroke.dedup();
    if stroke.len() <= 2 {
        return stroke;
    }

    let mut keep = vec![0; stroke.len()];
    mark(&stroke, &mut keep, &mut Vec::new());
    let mut keep = keep.into_iter();
    stroke.retain(|_| keep.next() == Some(1));
    stroke
}

// The older all-Rust job uses the original multiply-based decision. For the
// Python editor we also flag close calls: x**2 may round differently from x*x.
// In those cases let the reference implementation choose the entire stroke.
fn mark(stroke: &[Point], keep: &mut [u8], stack: &mut Vec<(usize, usize)>) -> bool {
    let last = stroke.len() - 1;
    keep[0] = 1;
    keep[last] = 1;
    let mut precise = true;
    stack.push((0, last));
    while let Some((start, end)) = stack.pop() {
        if end <= start + 1 {
            continue;
        }
        let [x, y] = stroke[start];
        let dx = stroke[end][0] - x;
        let dy = stroke[end][1] - y;
        let length_squared = dx * dx + dy * dy;
        let mut best = TOLERANCE_MM * TOLERANCE_MM;
        let mut runner_up = 0.0;
        let mut chosen = None;
        for (offset, &[px, py]) in stroke[start + 1..end].iter().enumerate() {
            let px = px - x;
            let py = py - y;
            let t = if length_squared == 0.0 {
                0.0
            } else {
                ((px * dx + py * dy) / length_squared).clamp(0.0, 1.0)
            };
            let distance = squared_distance([px, py], [t * dx, t * dy]);
            if distance > best {
                runner_up = best;
                best = distance;
                chosen = Some(start + 1 + offset);
            } else if distance > runner_up {
                runner_up = distance;
            }
        }
        if best - runner_up <= best * (32.0 * f64::EPSILON) {
            precise = false;
        }
        if let Some(chosen) = chosen {
            keep[chosen] = 1;
            stack.extend([(start, chosen), (chosen, end)]);
        }
    }
    precise
}

/// One byte per input point. 0 removes, 1 keeps, 2 at a stroke's first
/// point requests a Python retry. Output refers to the original input,
/// including coordinates that are integral or negative zero.
pub fn preparation_mask(points: &[Point], ends: &[usize], mask: &mut [u8]) -> bool {
    if mask.len() != points.len() || ends.last().copied() != Some(points.len()) {
        return false;
    }
    // Outside normal page geometry, defer to Python. This also keeps integer
    // subtractions and dot products exactly representable as doubles.
    if points.iter().flatten().any(|v| !v.is_finite() || v.abs() > 1_000_000.0) {
        return false;
    }
    mask.fill(0);
    let mut stack = Vec::new();
    let mut start = 0;
    for &end in ends {
        let Some(stroke) = points.get(start..end) else {
            return false;
        };
        if !stroke.is_empty() {
            // The common case (handwriting) has no repeated point. Leave
            // deduplication including signed-zero handling to Python otherwise.
            if stroke.windows(2).any(|p| p[0] == p[1])
                || !mark(stroke, &mut mask[start..end], &mut stack)
            {
                mask[start] = 2;
            }
        }
        start = end;
    }
    true
}

fn squared_distance(a: Point, b: Point) -> f64 {
    let dx = a[0] - b[0];
    let dy = a[1] - b[1];
    dx * dx + dy * dy
}

pub fn optimize(mut strokes: Vec<Stroke>) -> Vec<Stroke> {
    strokes.retain(|stroke| !stroke.is_empty());
    let mut optimized = Vec::with_capacity(strokes.len());
    let mut current = [0.0, 0.0];
    while !strokes.is_empty() {
        let mut best_index = 0;
        let mut best_distance = f64::INFINITY;
        let mut reverse = false;
        for (index, stroke) in strokes.iter().enumerate() {
            let start_distance = squared_distance(stroke[0], current);
            let end_distance = squared_distance(stroke[stroke.len() - 1], current);
            if start_distance < best_distance {
                best_index = index;
                best_distance = start_distance;
                reverse = false;
            }
            if end_distance < best_distance {
                best_index = index;
                best_distance = end_distance;
                reverse = true;
            }
        }

        // Keep the remaining order, so equal distances keep the first candidate.
        let mut stroke = strokes.remove(best_index);
        if reverse {
            stroke.reverse();
        }
        current = stroke[stroke.len() - 1];
        optimized.push(stroke);
    }
    optimized
}

pub fn serpentine(
    mut strokes: Vec<Stroke>,
    lines: &[(usize, usize)],
) -> Result<Vec<Stroke>, &'static str> {
    let mut cursor = 0;
    let mut reverse = false;
    for &(start, end) in lines {
        if end <= start {
            continue;
        }
        if start < cursor || end > strokes.len() {
            return Err(INVALID_LINE);
        }
        if reverse {
            let group = &mut strokes[start..end];
            group.reverse();
            for stroke in group {
                stroke.reverse();
            }
        }
        cursor = end;
        reverse = !reverse;
    }
    Ok(strokes)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn preparation_handles_empty_strokes_and_preserves_input_order() {
        let p = [[0., 0.], [1., 0.01], [2., 0.], [3., 1.], [4., 1.1], [5., 1.], [6., 0.]];
        let mut mask = [99; 7];
        assert!(preparation_mask(&p, &[0, 3, 3, 6, 7], &mut mask));
        assert_eq!(mask, [1, 0, 1, 1, 1, 1, 1]);
        assert!(!preparation_mask(&p, &[3, 2, 7], &mut mask));
        assert!(!preparation_mask(&p, &[12, 7], &mut mask));
        assert!(!preparation_mask(&p, &[6], &mut mask));
        assert!(!preparation_mask(&p, &[7], &mut mask[..4]));
    }

    #[test]
    fn python_decides_ties_and_tolerance_boundary() {
        let mut mask = [0; 9];
        let p = [
            [0., 0.], [0.5, 0.02], [1., 0.],
            [0., 0.], [0.4, 0.03], [0.6, 0.03], [1., 0.],
            [0., -0.], [0., 0.],
        ];
        assert!(preparation_mask(&p, &[3, 7, 9], &mut mask));
        assert_eq!([mask[0], mask[3], mask[7]], [2, 2, 2]);
    }

    #[test]
    fn prepare_drops_empty_strokes_and_consecutive_duplicates() {
        let origin = [0.0, 0.0];
        let endpoint = [1.0, 0.0];
        assert_eq!(
            prepare(vec![
                vec![],
                vec![origin, origin],
                vec![origin, origin, [0.5, 0.02], endpoint, endpoint],
                vec![origin, endpoint, origin],
            ]),
            vec![
                vec![origin],
                vec![origin, endpoint],
                vec![origin, endpoint, origin],
            ],
        );
    }

    #[test]
    fn prepare_keeps_first_equal_deviation_and_checks_segment_endpoints() {
        let origin = [0.0, 0.0];
        let endpoint = [1.0, 0.0];
        assert_eq!(
            prepare(vec![
                vec![origin, [0.45, 0.03], [0.55, 0.03], endpoint],
                vec![origin, [-0.1, 0.0], endpoint],
            ]),
            vec![
                vec![origin, [0.45, 0.03], endpoint],
                vec![origin, [-0.1, 0.0], endpoint],
            ],
        );
    }

    #[test]
    fn optimize_preserves_ties_and_reverses_a_closer_endpoint() {
        let first = vec![[-1.0, 0.0], [0.0, 1.0]];
        let second = vec![[1.0, 0.0], [0.0, -1.0]];
        let nearest = vec![[6.0, 3.0], [0.0, 1.1]];
        assert_eq!(
            optimize(vec![vec![], first.clone(), second.clone(), nearest]),
            vec![first, vec![[0.0, 1.1], [6.0, 3.0]], second],
        );
    }

    #[test]
    fn serpentine_reverses_alternate_nonempty_ranges_and_preserves_gaps() {
        let strokes: Vec<_> = (0..8)
            .map(|index| vec![[index as f64, 0.0], [index as f64, 1.0]])
            .collect();
        let mut expected = strokes.clone();
        expected.swap(4, 5);
        expected[4].reverse();
        expected[5].reverse();
        assert_eq!(
            serpentine(strokes, &[(1, 2), (2, 2), (4, 3), (4, 6), (6, 7)]),
            Ok(expected),
        );
    }

    #[test]
    fn serpentine_rejects_overlaps_and_bounds() {
        let strokes = vec![vec![[0.0, 0.0]]; 3];
        assert_eq!(
            serpentine(strokes.clone(), &[(0, 2), (1, 3)]),
            Err(INVALID_LINE),
        );
        assert_eq!(serpentine(strokes, &[(2, 4)]), Err(INVALID_LINE));
    }
}
