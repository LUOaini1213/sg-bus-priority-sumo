"""Small geometry helpers (planar coordinates in metres)."""
import math


def bearing(p, q):
    """Compass bearing in degrees from p to q (x east, y north)."""
    return math.degrees(math.atan2(q[0] - p[0], q[1] - p[1])) % 360.0


def compass(brg):
    """Eight-point compass name of a bearing in degrees."""
    return ("N", "NE", "E", "SE", "S", "SW", "W", "NW")[int(((brg % 360.0) + 22.5) // 45) % 8]


def angle_diff(a, b):
    """Smallest absolute difference between two bearings, 0..180."""
    d = abs(a - b) % 360.0
    return min(d, 360.0 - d)


def polyline_length(shape):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(shape, shape[1:]))


def project(point, shape):
    """Project a point onto a polyline.

    Returns (offset along the polyline, perpendicular distance, bearing of the segment hit, side) where side is
    +1 if the point lies to the left of the direction of travel and -1 if to the right.
    """
    best = None
    run = 0.0
    px, py = point
    for a, b in zip(shape, shape[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        seg = math.hypot(dx, dy)
        if seg == 0:
            continue
        t = max(0.0, min(1.0, ((px - a[0]) * dx + (py - a[1]) * dy) / (seg * seg)))
        cx, cy = a[0] + t * dx, a[1] + t * dy
        dist = math.hypot(px - cx, py - cy)
        if best is None or dist < best[1]:
            cross = dx * (py - a[1]) - dy * (px - a[0])
            best = (run + t * seg, dist, bearing(a, b), 1 if cross > 0 else -1)
        run += seg
    return best


def interval_overlap(intervals, lo, hi):
    """Total length of [lo, hi] covered by the union of the given intervals."""
    clipped = sorted((max(lo, a), min(hi, b)) for a, b in intervals if b > lo and a < hi)
    total, cur_a, cur_b = 0.0, None, None
    for a, b in clipped:
        if cur_b is None or a > cur_b:
            if cur_b is not None:
                total += cur_b - cur_a
            cur_a, cur_b = a, b
        else:
            cur_b = max(cur_b, b)
    if cur_b is not None:
        total += cur_b - cur_a
    return total
