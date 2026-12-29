# ABTest design system (v2, light)

This is the visual language for ABTest's user-facing surfaces. It is
implemented end-to-end in `docs/ui-mock.html` (a self-contained results
console with real numbers from the abtest package); any future front-end
(Streamlit theme, web app, report template) should follow the same tokens so
the product looks like one product.

**What changed in v2, and why.** The first mock was dark, low-contrast and
dense: in review it read as *gloomy and confusing*. v2 switches to a light,
warm palette, a question-first page structure, and plain-language labels for
every statistic. Two rules came out of that review:

1. **Answer first, evidence second, jargon never naked.** The page opens with
   the question ("does the new page convert better?") and its answer ("yes,
   ship it"). Every statistic carries a one-line plain-English hint
   (a p-value is "the chance this is luck"; a z-score is "evidence strength").
2. **Charts must be readable without a statistics degree.** The sequential
   monitor is drawn in z-space as *our evidence vs the safety line* (a rising
   green line crossing a descending dashed red line), not as a log-scale
   p-value soup. Variant comparisons are bars against a baseline, not tables
   alone.

## Principles

1. **Numbers first.** The user comes for a decision: the decision banner is
   the first screen, evidence one glance below.
2. **Light, warm, calm.** Off-white background, white cards, one indigo
   accent. Dark dashboards are reserved for domain tools that request them.
3. **Honest statistics.** p-values always name their test, corrected
   p-values accompany raw ones, and sequential boundaries are drawn as a
   line, not buried in a table.

## Tokens

| Token | Value | Use |
|-------|-------|-----|
| `--bg` | `#f6f7fb` | page background |
| `--surface` | `#ffffff` | cards, panels, top bar |
| `--surface-2` | `#f0f2f8` | hovered nav, inline code chips |
| `--border` | `#e4e8f1` | card outlines, table rules |
| `--text` | `#1c2434` | primary text |
| `--muted` | `#5f6b81` | labels, secondary text |
| `--faint` | `#8a94a8` | hints, axis ticks |
| `--accent` | `#4f5fe0` | interactive highlight, power curve, plan markers |
| `--control` | `#3b82f6` | control / old-page series everywhere |
| `--treatment` | `#0fa97e` | treatment / new-page, success, ship decisions |
| `--danger` | `#e5484d` | safety lines, stop markers, "required evidence" |
| `--radius` | `16px` | cards; `14px` KPI tiles; `10px` nav pills |
| shadows | `0 1px 2px rgba(28,36,52,.06), 0 4px 16px rgba(28,36,52,.05)` | cards float, softly |
| spacing | 8 px grid; card padding 22 px; grid gap 16 px | |
| type | Inter / system sans, base 15 px; `ui-monospace` for numbers and code | |

Arm colors are semantic and stable: the old page / control is always blue,
the new page / treatment is always green, in every chart, table, and badge.
Red is reserved for thresholds and requirements, never for data itself.

## Components

- **Question banner.** Small uppercase kicker with the question, then the
  answer as the H1 ("Yes, ship it." in green), then a 3-sentence plain
  summary with the key numbers bolded.
- **KPI tiles.** Label (12 px uppercase, muted), value (27 px bold, tabular),
  hint (12 px, faint, includes the raw counts: "613 of 6,650 users").
- **Charts.** Inline SVG, no chart library: gridlines `#eceef4`, axis text
  11 px `--faint`, series 2.5 px rounded caps, white-filled dots, larger
  dots for highlighted events, endpoint value labels at the right edge.
  Tooltips are native `<title>` elements (zero dependencies).
- **Sequential monitor.** Two lines in z-space: green rising ("our
  evidence"), red dashed descending ("evidence required to stop"), with the
  crossing point ringed and annotated. The log-scale p/boundary chart from
  v1 was retired as unreadable to non-statisticians.
- **Variant bars.** Horizontal bars against a dashed baseline; the true
  winner in solid green, non-winners in neutral `#c3cde0`. The Holm table
  below uses "real winner" / "no real difference" pills instead of
  "rejected / not significant".
- **Stat meaning grid.** Five `label / bold value / hint` cells under the
  main chart: evidence strength, luck probability, credible interval, sample
  needed, achieved power, each with a one-line explanation.
- **Calculator.** Range sliders (accent color) with live mono outputs and
  plain labels ("chance of catching a real change" instead of "power").
  The sample-size math is the same pooled normal approximation as
  `abtest.experiment_stats.required_sample_size` (verified: n = 3,841 and
  power 0.958 reproduce the Python values exactly in-browser).

## Streamlit mapping

`.streamlit/config.toml` carries the same tokens as a light theme
(`base = "light"`, `primaryColor #4f5fe0`, `backgroundColor #f6f7fb`,
`secondaryBackgroundColor #ffffff`, `textColor #1c2434`).
`marketing_app.py` should keep decision-first ordering via
`abtest.results_view.summarize_results` and prefer plain-language captions.

## Accessibility

- Text contrast on `--bg`: `--text` 14.6:1, `--muted` 6.0:1, `--faint`
  3.4:1 (faint is reserved for non-essential hints only).
- Color is never the only signal: verdicts carry text pills ("real
  winner", "call it: ship B"), and the crossing point is ringed and
  annotated in words.
- Charts are `role="img"` with per-point `<title>` descriptions.
