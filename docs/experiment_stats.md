# Experiment statistics

Companion module for the marketing pipeline's experiment stage:
`abtest/experiment_stats.py` (stdlib only, deterministic, offline).

The workflow's experiment stage answers "how many users do I need?" with a
fixed-horizon two-proportion z-test design. This module adds the statistics an
experimentation program needs around that stage:

| Concern | API |
|---|---|
| Sequential testing (peeking) | `alpha_spending`, `sequential_check` |
| Bayesian A/B | `beta_posterior`, `posterior_mean`, `posterior_credible_interval`, `probability_b_beats_a` |
| Power analysis | `required_sample_size`, `achieved_power` |
| Multiple comparisons | `bonferroni_threshold`, `holm_bonferroni` |

## Fixed-horizon test

```python
from abtest.experiment_stats import two_proportion_z_test
res = two_proportion_z_test(100, 1000, 130, 1000)
# {'z': 2.10, 'p_two_sided': 0.0355, 'delta': 0.03}
```

Pooled-proportion z-test; invalid counts raise `ValueError`, never clamp.

## Sequential looks without inflating false positives

Peeking at a running test with the final alpha inflates the false-positive
rate. The Lan-DeMets alpha-spending approach holds the overall error budget:

```python
from abtest.experiment_stats import sequential_check
# at 25% of the maximum sample size:
sequential_check(p_value=1e-9, information_fraction=0.25)
# {'stop': True,  'cumulative_alpha': 0.0002, 'boundary_p': 0.0002, 'decision': 'reject'}
sequential_check(p_value=0.04, information_fraction=0.25)
# {'stop': False, 'cumulative_alpha': 0.0002, 'boundary_p': 0.0002, 'decision': 'continue'}
sequential_check(p_value=0.04, information_fraction=1.0)
# {'stop': True,  ...}  final look spends the full alpha
```

Two spending functions are supported:

- `obrien_fleming`: very strict early boundaries (classic choice)
- `pocock`: spends faster, more permissive early looks

Both spend exactly `overall_alpha` at 100% information and are monotone.

## Bayesian A/B

Beta-Binomial posteriors with a default uniform (Laplace) prior:

```python
from abtest.experiment_stats import (
    posterior_mean, posterior_credible_interval, probability_b_beats_a)

posterior_mean(100, 1000)                  # 101/1002 = 0.1008
posterior_credible_interval(100, 1000, level=0.95)   # tight around the mean
probability_b_beats_a(50, 100, 50, 100)    # exactly 0.5 for identical arms
probability_b_beats_a(100, 1000, 140, 1000)  # > 0.99 for a strong lift
```

`probability_b_beats_a` uses the closed-form Beta identity (lgamma-based),
no sampling, fully deterministic. Credible intervals invert the Beta CDF on a
fixed 10,001-point grid.

## Power analysis

`required_sample_size` reproduces the marketing workflow's experiment stage
formula exactly (pooled-null / unpooled-alternative normal approximation), so
both modules agree at the documented defaults:

```python
required_sample_size(0.10, 0.02, alpha=0.05, power=0.80)   # 3841 per arm
achieved_power(3841, 0.10, 0.02)                            # >= 0.80
```

## Multiple comparisons

When reading many metrics or many variants, per-test thresholds must shrink:

```python
from abtest.experiment_stats import bonferroni_threshold, holm_bonferroni

bonferroni_threshold(0.05, m=5)        # 0.01 per test
holm_bonferroni([0.01, 0.04, 0.03], alpha=0.05)
# [{'adjusted_p': 0.03, 'rejected': True},   <- survives
#  {'adjusted_p': 0.06, 'rejected': False},
#  {'adjusted_p': 0.06, 'rejected': False}]
```

Holm's step-down is uniformly at least as powerful as Bonferroni; both are
provided so reports can show the conservative floor and the practical
adjustment together.

## Design rules

- offline, deterministic, stdlib only (`math`, `statistics`); no network
- failures raise `ValueError`; inputs are never silently clamped
- this module computes statistics over caller-supplied SYNTHETIC data; it
  never invents data, and outputs carry no customer-evidence claim
- the base workflow and schema v1 are untouched; the marketing pipeline is
  untouched; this is a purely additive module

## Tests

```
python3 tests/test_experiment_stats.py   # 40 tests
```

## Report charts

`abtest/report_charts.py` renders deterministic SVG charts for reports:

```python
from abtest.report_charts import bar_compare, lift_bar, power_curve

bar_compare(100, 1000, 130, 1000)          # two-arm bars with credible whiskers
lift_bar(0.03, ci=(0.01, 0.05))           # lift around a zero line
power_curve(0.10, [0.01, 0.02, 0.03, 0.05])  # sample size per effect size
```

Every label is XML-escaped, every chart is deterministic (same input, same
bytes), and titles carry the SYNTHETIC marker. Charts are well-formed XML
(test-verified with `xml.etree`).
