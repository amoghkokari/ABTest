# ABTest design system

This is the visual language for ABTest's user-facing surfaces. It is
implemented end-to-end in `docs/ui-mock.html` (a self-contained results
console with real numbers from `examples/run_demo.py`); the goal is that any
future front-end (Streamlit theme, web app, or report template) follows the
same tokens so the product looks like one product.

## Principles

1. **Numbers first.** The user comes for a decision, so the decision is the
   first thing on screen, evidence is one glance below it, and every
   statistic is rendered in tabular numerals.
2. **Calm, dense, dark.** Experiment consoles are read daily; the palette is
   low-contrast dark with one accent, not decorative gradients.
3. **Honest statistics.** p-values are never shown without their test,
   adjusted p-values accompany raw ones, and sequential boundaries are
   drawn, not just summarized.

## Tokens

| Token | Value | Use |
|-------|-------|-----|
| `--bg` | `#0c0f16` | page background |
| `--surface` | `#141926` | cards, panels |
| `--surface-2` | `#1a2032` | hovered nav, inline code chips |
| `--border` | `#262e44` | table rules, strong dividers |
| `--border-soft` | `#1d2436` | card outlines |
| `--text` | `#e8ecf4` | primary text |
| `--muted` | `#8b95ab` | labels, secondary text |
| `--faint` | `#5c667d` | hints, axis ticks |
| `--accent` | `#7c8cff` | interactive highlight, power curve |
| `--control` | `#4f8cff` | control arm series everywhere |
| `--treatment` | `#34d399` | treatment arm, success, ship decisions |
| `--danger` | `#f87171` | stop markers, rejected-at-look states |
| `--warning` | `#fbbf24` | caution notes (use sparingly) |
| `--radius` | `14px` | card corners; `8px` for pills/inputs |
| spacing | 8 px grid; card padding 20 px; grid gap 14 px | |
| type | Inter / system sans; `ui-monospace` for numbers and code | |

Arm colors are semantic and stable: control is always blue, treatment is
always green, in every chart, table, and badge.

## Components

- **Decision banner.** Green-tinted surface, "SHIP B" pill, one-paragraph
  evidence summary citing z, p, P(B>A), credible interval, and the
  sequential early-stop look. The answer to "what do we do?" fits in one
  screen with zero clicks.
- **KPI cards.** Label (11.5 px uppercase, muted), value (26 px, semibold,
  tabular), hint (11.5 px, faint). Five across on desktop, two on mobile.
- **Charts.** Inline SVG, no chart library: gridlines `#232b40`, axis text
  10.5 px faint, series 2 px, markers 2.6 px (5 px for highlighted looks).
  Log-scale y axis for anything spanning p from 1e-12 to 1. Tooltips are
  native `<title>` elements so they work with zero JS dependencies.
- **Stat strip.** A single row of `label over bold value` pairs under the
  main chart: z, p, CI, planned n, achieved power.
- **Tables.** Uppercase 11.5 px headers, 13 px tabular cells, no vertical
  rules; highlighted rows get a 3 px left inset of `--treatment` plus a 5%
  green wash.
- **Pills.** `ok` (green) for rejections/ship, `no` (gray) for not
  significant / continue, `stop` (red) for sequential stop states.
- **Calculator.** Range sliders (accent-colored) with live mono outputs;
  results recompute on input. The sample-size math is the same pooled
  normal approximation as `abtest.experiment_stats.required_sample_size`
  (verified: n=3,841 and power 0.958 reproduce the Python values).

## Streamlit mapping

Until a dedicated front-end exists, the Streamlit app should adopt what it
can: `.streamlit/config.toml` with `primaryColor #7c8cff`, dark theme
background `#0c0f16`, font sans-serif; arm colors via `plotly`/`matplotlib`
color arguments; decision summaries rendered before charts; metrics in
columns of five max. `marketing_app.py` already follows the decision-first
ordering via `abtest.results_view.summarize_results`.

## Accessibility

- Text contrast on `--bg`: `--text` 15.8:1, `--muted` 7.1:1, `--faint`
  4.6:1 (faint is reserved for non-essential hints).
- Color is never the only signal: verdicts carry text pills
  ("rejected", "STOP"), and stopped looks are drawn larger as well as red.
- Charts are `role="img"` with per-point `<title>` descriptions.
