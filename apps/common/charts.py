"""Small server-side SVG charts for the admin dashboard.

No chart library and nothing loaded from outside this server: each function returns a finished
<svg> string. Every label is escaped, so the markup is safe to output with mark_safe.
"""
import math

from django.utils.html import escape
from django.utils.safestring import mark_safe

# Draw each chart at about the size it is shown (wide: full centre column, half: one of two
# columns) so the 11px axis text stays about 11px on screen.
WIDE, HALF = 1080, 540
H = 240
PAD_L, PAD_R, PAD_T, PAD_B = 36, 12, 12, 28
GRID = "#ebe8e4"
AXIS_TEXT = "#6b6b6b"


def nice_max(value, ticks=4):
    """A round axis maximum (1, 2, 2.5, 5 x 10^n) that fits `value` in `ticks` steps."""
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
        value = top * i / ticks
        y = PAD_T + plot_h - plot_h * i / ticks
        out.append(f'<line x1="{PAD_L}" y1="{y:.1f}" x2="{W - PAD_R}" y2="{y:.1f}" stroke="{GRID}"/>')
        out.append(f'<text x="{PAD_L - 6}" y="{y + 4:.1f}" text-anchor="end" font-size="11" '
                   f'fill="{AXIS_TEXT}">{value:g}</text>')
    return out


def column_chart(labels, series, label_every=5, title="", W=WIDE):
    """Stacked columns. labels: x labels (str); series: [{"name", "color", "values"}]."""
    n = len(labels)
    totals = [sum(s["values"][i] for s in series) for i in range(n)]
    top = nice_max(max(totals, default=0))
    plot_w, plot_h = W - PAD_L - PAD_R, H - PAD_T - PAD_B
    col_w = plot_w / max(n, 1)
    bar_w = max(2.0, col_w * 0.68)
    parts = _grid(top, W)
    for i, label in enumerate(labels):
        x = PAD_L + i * col_w + (col_w - bar_w) / 2
        base = PAD_T + plot_h
        for s in series:
            v = s["values"][i]
            if not v:
                continue
            h = plot_h * v / top
            base -= h
            parts.append(
                f'<rect x="{x:.1f}" y="{base:.1f}" width="{bar_w:.1f}" height="{h:.1f}" rx="2" '
                f'fill="{s["color"]}"><title>{escape(label)}: {v} {escape(s["name"].lower())}</title></rect>')
        if i % label_every == 0 or i == n - 1:
            anchor = "end" if i == n - 1 else "middle"  # the last label must not run off the edge
            tx = x + bar_w if i == n - 1 else x + bar_w / 2
            parts.append(f'<text x="{tx:.1f}" y="{H - 8}" text-anchor="{anchor}" font-size="11" '
                         f'fill="{AXIS_TEXT}">{escape(label)}</text>')
    return _svg(parts, title, W)


def line_chart(labels, values, color="#e10613", label_every=2, title="", W=HALF):
    """One line with a tinted area under it."""
    n = len(values)
    top = nice_max(max(values, default=0))
    plot_w, plot_h = W - PAD_L - PAD_R, H - PAD_T - PAD_B
    step = plot_w / max(n - 1, 1)
    pts = [(PAD_L + i * step, PAD_T + plot_h - plot_h * v / top) for i, v in enumerate(values)]
    parts = _grid(top, W)
    if pts:
        line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        area = f"{PAD_L:.1f},{PAD_T + plot_h:.1f} {line} {pts[-1][0]:.1f},{PAD_T + plot_h:.1f}"
        parts.append(f'<polygon points="{area}" fill="{color}" fill-opacity="0.08"/>')
        parts.append(f'<polyline points="{line}" fill="none" stroke="{color}" stroke-width="2.5" '
                     'stroke-linejoin="round" stroke-linecap="round"/>')
    for i, ((x, y), label, v) in enumerate(zip(pts, labels, values, strict=True)):
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="#fff" stroke="{color}" stroke-width="2">'
                     f'<title>{escape(label)}: {v}</title></circle>')
        if i % label_every == 0 or i == n - 1:
            anchor = "end" if i == n - 1 else "middle"  # the last label must not run off the edge
            parts.append(f'<text x="{x:.1f}" y="{H - 8}" text-anchor="{anchor}" font-size="11" '
                         f'fill="{AXIS_TEXT}">{escape(label)}</text>')
    return _svg(parts, title, W)


def _svg(parts, title, W):
    return mark_safe(  # noqa: S308 - built above from numbers and escaped labels only
        f'<svg class="et-chart-svg" viewBox="0 0 {W} {H}" role="img" aria-label="{escape(title)}" '
        f'xmlns="http://www.w3.org/2000/svg">{"".join(parts)}</svg>')


def bar_rows(rows):
    """Horizontal bars as plain data: [{"label", "value", "url"}] -> adds "pct" (0-100) of the largest."""
    top = max((r["value"] for r in rows), default=0) or 1
    return [{**r, "pct": round(100 * r["value"] / top, 1)} for r in rows]
