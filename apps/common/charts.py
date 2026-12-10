"""Server-side SVG charts for the admin dashboard.

No chart library and nothing loaded from outside this server: each function returns a finished
<svg> string. Every label is escaped, so the markup is safe to output with mark_safe. Hover
tooltips come from `data-tip` attributes (read by common/admin/dashboard.js) with a <title>
fallback, so the numbers are still there without JavaScript.
"""
import math

from django.utils.html import escape
from django.utils.safestring import mark_safe

# Draw each chart at about the size it is shown (wide: the full centre column, half: one of two
# columns) so the 11px axis text stays about 11px on screen.
WIDE, HALF = 1080, 540
H = 240
PAD_L, PAD_R, PAD_T, PAD_B = 36, 16, 16, 28
GRID = "#f1eeea"
AXIS_TEXT = "#8a8580"

# Brand red, charcoal, then warm greys and tints: the order categories are coloured in.
PALETTE = ["#e10613", "#252525", "#8a8580", "#f4a3a8", "#c9c4be", "#a3040d", "#5c5753", "#e8e4df"]


def nice_max(value, ticks=4):
    """A round axis maximum (1, 2, 2.5, 5 x 10^n per step) that fits `value` in `ticks` steps."""
    if value <= 0:
        return ticks
    raw = value / ticks
    power = 10 ** math.floor(math.log10(raw))
    step = next(m * power for m in (1, 2, 2.5, 5, 10) if m * power >= raw)
    step = max(1, math.ceil(step))  # counts: whole-number steps only
    return step * ticks


def _grid(top, W, ticks=4):
    plot_h = H - PAD_T - PAD_B
    out = []
    for i in range(ticks + 1):
        y = PAD_T + plot_h - plot_h * i / ticks
        dash = "" if i == 0 else ' stroke-dasharray="3 4"'
        out.append(f'<line x1="{PAD_L}" y1="{y:.1f}" x2="{W - PAD_R}" y2="{y:.1f}" stroke="{GRID}"{dash}/>')
        out.append(f'<text x="{PAD_L - 8}" y="{y + 4:.1f}" text-anchor="end" font-size="11" '
                   f'fill="{AXIS_TEXT}">{top * i / ticks:g}</text>')
    return out


def _smooth_path(points, floor_y):
    """Catmull-Rom spline through the points as cubic Bezier segments. Control points are kept
    above the baseline so the curve never dips below zero between two days."""
    if len(points) < 2:
        return "M" + " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    d = [f"M{points[0][0]:.1f},{points[0][1]:.1f}"]
    for i in range(len(points) - 1):
        p0 = points[i - 1] if i else points[i]
        p1, p2 = points[i], points[i + 1]
        p3 = points[i + 2] if i + 2 < len(points) else p2
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, min(floor_y, p1[1] + (p2[1] - p0[1]) / 6))
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, min(floor_y, p2[1] - (p3[1] - p1[1]) / 6))
        d.append(f"C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}")
    return " ".join(d)


def area_chart(labels, values, tips=None, color="#e10613", label_every=5, title="", W=WIDE, gid="a"):
    """A smooth line with a fading area under it, one hover point per label.
    tips: optional tooltip text per point (defaults to "label: value")."""
    n = len(values)
    top = nice_max(max(values, default=0))
    plot_w, plot_h = W - PAD_L - PAD_R, H - PAD_T - PAD_B
    floor_y = PAD_T + plot_h
    step = plot_w / max(n - 1, 1)
    pts = [(PAD_L + i * step, floor_y - plot_h * v / top) for i, v in enumerate(values)]
    parts = [f'<defs><linearGradient id="g-{gid}" x1="0" y1="0" x2="0" y2="1">'
             f'<stop offset="0" stop-color="{color}" stop-opacity="0.28"/>'
             f'<stop offset="1" stop-color="{color}" stop-opacity="0"/></linearGradient></defs>']
    parts += _grid(top, W)
    if pts:
        line = _smooth_path(pts, floor_y)
        parts.append(f'<path d="{line} L{pts[-1][0]:.1f},{floor_y:.1f} L{pts[0][0]:.1f},{floor_y:.1f} Z" '
                     f'fill="url(#g-{gid})"/>')
        parts.append(f'<path d="{line}" fill="none" stroke="{color}" stroke-width="2.5" '
                     'stroke-linejoin="round" stroke-linecap="round"/>')
    for i, ((x, y), label, v) in enumerate(zip(pts, labels, values, strict=True)):
        tip = escape(tips[i] if tips else f"{label}: {v}")
        # a tall invisible band per point makes hovering easy; the dot shows which point it is
        band = max(step, 6)
        parts.append(f'<g class="et-pt" data-tip="{tip}"><title>{tip}</title>'
                     f'<rect x="{x - band / 2:.1f}" y="{PAD_T}" width="{band:.1f}" height="{plot_h}" fill="transparent"/>'
                     f'<line class="et-pt-guide" x1="{x:.1f}" y1="{PAD_T}" x2="{x:.1f}" y2="{floor_y:.1f}"/>'
                     f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{4 if v else 2.5}" fill="#fff" stroke="{color}" '
                     'stroke-width="2"/></g>')
        if i % label_every == 0 or i == n - 1:
            anchor = "end" if i == n - 1 else ("start" if i == 0 else "middle")
            parts.append(f'<text x="{x:.1f}" y="{H - 8}" text-anchor="{anchor}" font-size="11" '
                         f'fill="{AXIS_TEXT}">{escape(label)}</text>')
    return _svg(parts, title, W, H)


def donut(segments, center_value, center_label, size=200, title=""):
    """Ring chart. segments: [{"label", "value", "color", "url"(optional)}]; zero values are left out."""
    total = sum(s["value"] for s in segments)
    r, stroke = 70, 26
    c = size / 2
    circ = 2 * math.pi * r
    parts = [f'<circle cx="{c}" cy="{c}" r="{r}" fill="none" stroke="#f1eeea" stroke-width="{stroke}"/>']
    offset = 0.0
    gap = 2.0 if sum(1 for s in segments if s["value"]) > 1 else 0.0  # thin white gap between slices
    for s in segments:
        if not s["value"]:
            continue
        length = circ * s["value"] / total
        pct = round(100 * s["value"] / total)
        tip = escape(f'{s["label"]}: {s["value"]} ({pct}%)')
        arc = (f'<circle class="et-slice" cx="{c}" cy="{c}" r="{r}" fill="none" stroke="{s["color"]}" '
               f'stroke-width="{stroke}" stroke-dasharray="{max(length - gap, 0.5):.2f} {circ:.2f}" '
               f'stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 {c} {c})" data-tip="{tip}">'
               f'<title>{tip}</title></circle>')
        parts.append(f'<a href="{escape(s["url"])}">{arc}</a>' if s.get("url") else arc)
        offset += length
    parts.append(f'<text x="{c}" y="{c + 4}" text-anchor="middle" font-size="30" font-weight="700" '
                 f'fill="#252525">{escape(str(center_value))}</text>')
    parts.append(f'<text x="{c}" y="{c + 24}" text-anchor="middle" font-size="11" letter-spacing="1" '
                 f'fill="{AXIS_TEXT}">{escape(center_label.upper())}</text>')
    return _svg(parts, title, size, size, extra_class="et-donut")


def _svg(parts, title, W, height, extra_class=""):
    cls = f"et-chart-svg {extra_class}".strip()
    return mark_safe(  # noqa: S308 - built above from numbers and escaped labels only
        f'<svg class="{cls}" viewBox="0 0 {W} {height}" role="img" aria-label="{escape(title)}" '
        f'xmlns="http://www.w3.org/2000/svg">{"".join(parts)}</svg>')


def bar_rows(rows):
    """Horizontal bars as plain data: [{"label", "value", "url"}] -> adds "pct" (0-100) of the largest."""
    top = max((r["value"] for r in rows), default=0) or 1
    return [{**r, "pct": round(100 * r["value"] / top, 1)} for r in rows]


def with_colors(rows, other_label="Other", limit=5):
    """Top `limit` rows plus one "Other" slice for the rest, each with a palette colour."""
    rows = list(rows)
    head, tail = rows[:limit], rows[limit:]
    if tail:
        head.append({"label": other_label, "value": sum(r["value"] for r in tail), "url": None})
    return [{**r, "color": PALETTE[i % len(PALETTE)]} for i, r in enumerate(head)]
