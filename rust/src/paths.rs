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

    let last = stroke.len() - 1;
    let mut keep = vec![false; stroke.len()];
    keep[0] = true;
    keep[last] = true;
    let mut stack = vec![(0, last)];
    while let Some((start, end)) = stack.pop() {
        let [x, y] = stroke[start];
        let dx = stroke[end][0] - x;
        let dy = stroke[end][1] - y;
        let length_squared = dx * dx + dy * dy;
        let mut best = TOLERANCE_MM * TOLERANCE_MM;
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
                best = distance;
                chosen = Some(start + 1 + offset);
            }
        }
        if let Some(chosen) = chosen {
            keep[chosen] = true;
            stack.extend([(start, chosen), (chosen, end)]);
        }
    }

    let mut keep = keep.into_iter();
    stroke.retain(|_| keep.next().unwrap_or(false));
    stroke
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
