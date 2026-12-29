"""
SVG report charts for ABTest experiment reports.

Deterministic, stdlib-only SVG generation for offline reports:
    bar_compare     two-arm conversion bars with confidence whiskers
    lift_bar        absolute lift between arms with a zero line
    power_curve     required sample size across effect sizes

Design rules (same as the rest of the package):
    - offline, deterministic, stdlib only; no network, no imaging libs
    - all labels are XML-escaped; nothing from user input reaches raw SVG
    - charts describe SYNTHETIC experiment data supplied by the caller; the
      caller is responsible for labeling outputs as synthetic
"""

import math

from .experiment_stats import (
    posterior_credible_interval,
    required_sample_size,
)

__all__ = ["bar_compare", "lift_bar", "power_curve", "svg_wrapper"]


def _esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _fmt(value):
    return f"{value:.4f}".rstrip("0").rstrip(".") or "0"


def svg_wrapper(title, body, width=420, height=260):
    """Wrap chart body fragments into a standalone <svg> document."""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{height}" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="{_esc(title)}">'
        f"<title>{_esc(title)}</title>{body}</svg>"
    )


def bar_compare(successes_a, n_a, successes_b, n_b, labels=("A", "B"),
                level=0.95, width=420, height=260):
    """Two-arm conversion comparison with equal-tailed credible whiskers."""
    for s, n in ((successes_a, n_a), (successes_b, n_b)):
        if s < 0 or n <= 0 or s > n:
            raise ValueError("counts must satisfy 0 <= successes <= n, n > 0")
    if len(labels) != 2:
        raise ValueError("labels must contain exactly two entries")

    rates = [successes_a / n_a, successes_b / n_b]
    intervals = [
        posterior_credible_interval(successes_a, n_a, level=level),
        posterior_credible_interval(successes_b, n_b, level=level),
    ]

    pad, top = 56, 30
    plot_w, plot_h = width - 2 * pad, height - top - 46
    bar_w = plot_w // 5
    xs = [pad + plot_w // 4 - bar_w // 2, pad + 3 * plot_w // 4 - bar_w // 2]
    y_zero = top + plot_h

    parts = []
    parts.append(f'<line x1="{pad}" y1="{y_zero}" x2="{width - pad}" '
                 f'y2="{y_zero}" stroke="#445" stroke-width="1"/>')
    for i in range(2):
        x, rate, (lo, hi) = xs[i], rates[i], intervals[i]
        bar_h = rate * plot_h
        parts.append(f'<rect x="{x}" y="{_fmt(y_zero - bar_h)}" '
                     f'width="{bar_w}" height="{_fmt(bar_h)}" '
                     f'fill="#6b8bd6"/>')
        wy_lo = y_zero - lo * plot_h
        wy_hi = y_zero - hi * plot_h
        cx = x + bar_w / 2
        parts.append(f'<line x1="{_fmt(cx)}" y1="{_fmt(wy_lo)}" '
                     f'x2="{_fmt(cx)}" y2="{_fmt(wy_hi)}" stroke="#222" '
                     f'stroke-width="2"/>')
        parts.append(f'<line x1="{x}" y1="{_fmt(wy_lo)}" x2="{x + bar_w}" '
                     f'y2="{_fmt(wy_lo)}" stroke="#222" stroke-width="2"/>')
        parts.append(f'<line x1="{x}" y1="{_fmt(wy_hi)}" x2="{x + bar_w}" '
                     f'y2="{_fmt(wy_hi)}" stroke="#222" stroke-width="2"/>')
        parts.append(f'<text x="{_fmt(cx)}" y="{y_zero + 20}" '
                     f'text-anchor="middle" font-size="13" fill="#445">'
                     f'{_esc(labels[i])}</text>')
        parts.append(f'<text x="{_fmt(cx)}" y="{_fmt(y_zero - bar_h - 6)}" '
                     f'text-anchor="middle" font-size="12" fill="#223">'
                     f'{_fmt(rate * 100)}%</text>')
    return svg_wrapper("Conversion rate by arm (SYNTHETIC)", "".join(parts),
                       width, height)


def lift_bar(delta, ci=None, label="lift", width=420, height=200):
    """Absolute lift bar centered on a zero line; ci is an optional (lo, hi)."""
    scale = max(abs(delta), abs(ci[0]) if ci else 0,
                abs(ci[1]) if ci else 0, 1e-9)
    if scale <= 0:
        raise ValueError("degenerate scale")
    pad, top = 56, 24
    plot_w, plot_h = width - 2 * pad, height - top - 30
    y_zero = top + plot_h / 2
    half = plot_w / 2

    parts = []
    parts.append(f'<line x1="{pad}" y1="{_fmt(y_zero)}" x2="{width - pad}" '
                 f'y2="{_fmt(y_zero)}" stroke="#445" stroke-width="1"/>')
    x_zero = pad + half
    x_end = x_zero + (delta / scale) * half
    parts.append(f'<rect x="{_fmt(min(x_zero, x_end))}" '
                 f'y="{_fmt(y_zero - plot_h / 6)}" '
                 f'width="{_fmt(abs(x_end - x_zero))}" '
                 f'height="{_fmt(plot_h / 3)}" fill="#6b8bd6"/>')
    if ci is not None:
        x_lo = x_zero + (ci[0] / scale) * half
        x_hi = x_zero + (ci[1] / scale) * half
        parts.append(f'<line x1="{_fmt(x_lo)}" y1="{_fmt(y_zero)}" '
                     f'x2="{_fmt(x_hi)}" y2="{_fmt(y_zero)}" stroke="#222" '
                     f'stroke-width="2"/>')
    parts.append(f'<text x="{x_zero}" y="{top + plot_h - 2}" '
                 f'text-anchor="middle" font-size="12" fill="#445">0</text>')
    parts.append(f'<text x="{width - pad}" y="{top + plot_h - 2}" '
                 f'text-anchor="end" font-size="12" fill="#445">'
                 f'{_esc(label)} {_fmt(delta * 100)}pp</text>')
    return svg_wrapper("Observed lift (SYNTHETIC)", "".join(parts),
                       width, height)


def power_curve(baseline, mdes, alpha=0.05, power=0.8,
                width=420, height=260):
    """Required sample size (per arm) across a list of effect sizes."""
    if not mdes:
        raise ValueError("mdes must not be empty")
    sizes = [required_sample_size(baseline, m, alpha=alpha, power=power)
             for m in mdes]
    pad, top = 56, 26
    plot_w, plot_h = width - 2 * pad, height - top - 40
    max_n = max(sizes) or 1
    y_zero = top + plot_h

    parts = []
    parts.append(f'<line x1="{pad}" y1="{y_zero}" x2="{width - pad}" '
                 f'y2="{y_zero}" stroke="#445" stroke-width="1"/>')
    step = plot_w / max(1, len(sizes) - 1)
    points = []
    for i, n in enumerate(sizes):
        x = pad + i * step
        y = y_zero - (n / max_n) * plot_h
        points.append(f"{_fmt(x)},{_fmt(y)}")
        parts.append(f'<circle cx="{_fmt(x)}" cy="{_fmt(y)}" r="4" '
                     f'fill="#6b8bd6"/>')
        parts.append(f'<text x="{_fmt(x)}" y="{y_zero + 18}" '
                     f'text-anchor="middle" font-size="11" fill="#445">'
                     f'{_fmt(mdes[i] * 100)}pp</text>')
        parts.append(f'<text x="{_fmt(x)}" y="{_fmt(y - 8)}" '
                     f'text-anchor="middle" font-size="11" fill="#223">'
                     f'{n}</text>')
    parts.append(f'<polyline points="{" ".join(points)}" fill="none" '
                 f'stroke="#6b8bd6" stroke-width="2"/>')
    return svg_wrapper("Required sample size by effect size (SYNTHETIC)",
                       "".join(parts), width, height)
