"""
Experiment statistics for the ABTest toolkit.

Complements the marketing workflow's fixed-horizon z-test with the pieces a
real experimentation program needs:

    alpha spending      sequential boundaries (Lan-DeMets O'Brien-Fleming / Pocock)
    beta posteriors     Bayesian A/B: P(B beats A) and credible intervals
    power analysis      required sample size and achieved power
    corrections         Bonferroni and Holm step-down for multiple comparisons

Design rules (same as the rest of the package):
    - offline, deterministic, stdlib only (math, statistics); no network
    - failures raise ValueError; inputs are never silently clamped
    - this module computes statistics over SYNTHETIC data supplied by the
      caller; it never invents data of its own
"""

import math
from statistics import NormalDist

__all__ = [
    "two_proportion_z_test",
    "alpha_spending",
    "sequential_check",
    "beta_posterior",
    "posterior_mean",
    "posterior_credible_interval",
    "probability_b_beats_a",
    "required_sample_size",
    "achieved_power",
    "bonferroni_threshold",
    "holm_bonferroni",
    "SUPPORTED_SPENDING_METHODS",
]

SUPPORTED_SPENDING_METHODS = ("obrien_fleming", "pocock")


# ---------------------------------------------------------------------------
# Classical fixed-horizon test
# ---------------------------------------------------------------------------

def _validate_counts(successes, n, label):
    if not isinstance(successes, int) or not isinstance(n, int):
        raise ValueError(f"{label} must be integers")
    if successes < 0 or n <= 0:
        raise ValueError(f"{label} must satisfy 0 <= {label} <= n with n > 0")
    if successes > n:
        raise ValueError(f"{label} exceeds its sample size")


def two_proportion_z_test(successes_a, n_a, successes_b, n_b):
    """Pooled two-proportion z-test. Returns dict(z, p_two_sided, delta).

    delta is p_b - p_a (the observed lift of B over A).
    """
    _validate_counts(successes_a, n_a, "successes_a/n_a")
    _validate_counts(successes_b, n_b, "successes_b/n_b")
    p_a = successes_a / n_a
    p_b = successes_b / n_b
    pooled = (successes_a + successes_b) / (n_a + n_b)
    se = math.sqrt(pooled * (1 - pooled) * (1 / n_a + 1 / n_b))
    if se == 0:
        raise ValueError("degenerate variance: both arms all-zero or all-one")
    z = (p_b - p_a) / se
    p_value = 2 * NormalDist().cdf(-abs(z))
    return {"z": z, "p_two_sided": p_value, "delta": p_b - p_a}


# ---------------------------------------------------------------------------
# Sequential testing: Lan-DeMets alpha spending
# ---------------------------------------------------------------------------

def alpha_spending(information_fraction, method="obrien_fleming",
                   overall_alpha=0.05):
    """Cumulative alpha a sequential test may have spent by `information_fraction`.

    information_fraction is the share of the maximum sample size observed so
    far, in (0, 1]. Returns the cumulative spent alpha in (0, overall_alpha].
    """
    if not (0 < information_fraction <= 1):
        raise ValueError("information_fraction must lie in (0, 1]")
    if not (0 < overall_alpha < 1):
        raise ValueError("overall_alpha must lie in (0, 1)")
    if method == "obrien_fleming":
        # Lan-DeMets O'Brien-Fleming spending function:
        # alpha_1(t) = 2 - 2 * Phi(Phi^-1(1 - alpha/2) / sqrt(t))
        boundary = NormalDist().inv_cdf(1 - overall_alpha / 2) / math.sqrt(information_fraction)
        return 2 - 2 * NormalDist().cdf(boundary)
    if method == "pocock":
        # Lan-DeMets Pocock-type spending function:
        # alpha_1(t) = alpha * ln(1 + (e - 1) * t)
        return overall_alpha * math.log(1 + (math.e - 1) * information_fraction)
    raise ValueError(f"method must be one of {SUPPORTED_SPENDING_METHODS}")


def sequential_check(p_value, information_fraction, method="obrien_fleming",
                     overall_alpha=0.05):
    """Should the experiment stop at this look?

    Returns dict(stop, cumulative_alpha, boundary_p, decision):
        stop            True when the observed p beats the cumulative boundary
        cumulative_alpha  alpha spent by this look (cumulative)
        boundary_p      the p-value boundary at this look
        decision        'reject' or 'continue'
    """
    if not (0 <= p_value <= 1):
        raise ValueError("p_value must lie in [0, 1]")
    spent = alpha_spending(information_fraction, method, overall_alpha)
    stop = p_value <= spent
    return {
        "stop": stop,
        "cumulative_alpha": spent,
        "boundary_p": spent,
        "decision": "reject" if stop else "continue",
    }


# ---------------------------------------------------------------------------
# Bayesian A/B with Beta posteriors
# ---------------------------------------------------------------------------

def beta_posterior(successes, n, prior_alpha=1, prior_beta=1):
    """Beta(a, b) posterior parameters after observing successes/n."""
    _validate_counts(successes, n, "successes/n")
    if prior_alpha <= 0 or prior_beta <= 0:
        raise ValueError("prior parameters must be positive")
    return (successes + prior_alpha, n - successes + prior_beta)


def posterior_mean(successes, n, prior_alpha=1, prior_beta=1):
    a, b = beta_posterior(successes, n, prior_alpha, prior_beta)
    return a / (a + b)


def _beta_pdf(x, a, b):
    if x <= 0 or x >= 1:
        return 0.0
    log_norm = (math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b))
    return math.exp(log_norm + (a - 1) * math.log(x) + (b - 1) * math.log(1 - x))


def posterior_credible_interval(successes, n, level=0.95,
                                prior_alpha=1, prior_beta=1):
    """Equal-tailed credible interval for the conversion rate.

    Deterministic grid inversion of the Beta CDF (10,001 points).
    """
    if not (0 < level < 1):
        raise ValueError("level must lie in (0, 1)")
    a, b = beta_posterior(successes, n, prior_alpha, prior_beta)
    grid = [i / 10000 for i in range(10001)]
    step = 1 / 10000
    # cumulative trapezoid over the grid
    cdf = [0.0]
    for x in grid[1:]:
        cdf.append(cdf[-1] + 0.5 * (_beta_pdf(x - step, a, b) + _beta_pdf(x, a, b)) * step)
    total = cdf[-1]
    lo_target, hi_target = (1 - level) / 2, 1 - (1 - level) / 2
    lo = next((x for x, c in zip(grid, cdf) if c / total >= lo_target))
    hi = next((x for x, c in zip(grid, cdf) if c / total >= hi_target))
    return (lo, hi)


def probability_b_beats_a(successes_a, n_a, successes_b, n_b,
                          prior_alpha=1, prior_beta=1):
    """P(rate_B > rate_A) under independent Beta posteriors.

    Closed form (integer-valued posterior shapes via a Beta(a_A, b_A) and
    Beta(a_B, b_B) prior-success parameterization):

        P(B > A) = sum_{i=0}^{a_B - 1} B(a_A + i, b_A + b_B) /
                   ((b_B + i) * B(1 + i, b_B) * B(a_A, b_A))
    """
    _validate_counts(successes_a, n_a, "successes_a/n_a")
    _validate_counts(successes_b, n_b, "successes_b/n_b")
    if prior_alpha <= 0 or prior_beta <= 0:
        raise ValueError("prior parameters must be positive")
    a_a, b_a = beta_posterior(successes_a, n_a, prior_alpha, prior_beta)
    a_b, b_b = beta_posterior(successes_b, n_b, prior_alpha, prior_beta)
    if a_b != int(a_b) or a_a != int(a_a):
        raise ValueError("closed form requires integer-valued posterior shapes")

    def beta_fn(x, y):
        return math.exp(math.lgamma(x) + math.lgamma(y) - math.lgamma(x + y))

    total = 0.0
    for i in range(int(a_b)):
        term = beta_fn(a_a + i, b_a + b_b) / ((b_b + i) * beta_fn(1 + i, b_b) * beta_fn(a_a, b_a))
        total += term
    # guard against float drift
    return min(1.0, max(0.0, total))


# ---------------------------------------------------------------------------
# Power analysis
# ---------------------------------------------------------------------------

def required_sample_size(baseline_rate, minimum_detectable_effect,
                         alpha=0.05, power=0.8):
    """Per-arm n for a two-sided two-proportion test at the absolute MDE.

    Uses the pooled normal approximation, matching the marketing workflow's
    experiment stage.
    """
    _validate_rate(baseline_rate, "baseline_rate")
    _validate_rate(minimum_detectable_effect, "minimum_detectable_effect")
    if minimum_detectable_effect <= 0:
        raise ValueError("minimum_detectable_effect must be positive")
    if baseline_rate + minimum_detectable_effect > 1:
        raise ValueError("baseline + MDE must stay within [0, 1]")
    if not (0 < alpha < 1) or not (0 < power < 1):
        raise ValueError("alpha and power must lie in (0, 1)")
    z_alpha = NormalDist().inv_cdf(1 - alpha / 2)
    z_power = NormalDist().inv_cdf(power)
    p1, p2 = baseline_rate, baseline_rate + minimum_detectable_effect
    p_bar = (p1 + p2) / 2
    numerator = (z_alpha * math.sqrt(2 * p_bar * (1 - p_bar))
                 + z_power * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2
    return math.ceil(numerator / minimum_detectable_effect ** 2)


def achieved_power(n_per_arm, baseline_rate, minimum_detectable_effect,
                   alpha=0.05):
    """Power achieved at a fixed per-arm sample size."""
    _validate_rate(baseline_rate, "baseline_rate")
    _validate_rate(minimum_detectable_effect, "minimum_detectable_effect")
    if n_per_arm <= 0:
        raise ValueError("n_per_arm must be positive")
    p1, p2 = baseline_rate, baseline_rate + minimum_detectable_effect
    se = math.sqrt((p1 * (1 - p1) + p2 * (1 - p2)) / n_per_arm)
    if se == 0:
        raise ValueError("degenerate variance")
    z_alpha = NormalDist().inv_cdf(1 - alpha / 2)
    # power = P(Z > z_alpha - effect/se) with effect = p2 - p1
    shift = minimum_detectable_effect / se - z_alpha
    return NormalDist().cdf(shift)


def _validate_rate(value, name):
    if not (0 <= value <= 1):
        raise ValueError(f"{name} must lie in [0, 1]")


# ---------------------------------------------------------------------------
# Multiple comparisons
# ---------------------------------------------------------------------------

def bonferroni_threshold(alpha, m):
    """Per-test significance threshold for m comparisons."""
    if not (0 < alpha < 1):
        raise ValueError("alpha must lie in (0, 1)")
    if m < 1:
        raise ValueError("m must be at least 1")
    return alpha / m


def holm_bonferroni(p_values, alpha=0.05):
    """Holm step-down adjustment.

    Returns a list aligned with the input: dict(adjusted_p, rejected).
    adjusted_p is the Holm-adjusted p-value (monotone, capped at 1).
    """
    if not p_values:
        return []
    for p in p_values:
        if not (0 <= p <= 1):
            raise ValueError("p-values must lie in [0, 1]")
    if not (0 < alpha < 1):
        raise ValueError("alpha must lie in (0, 1)")
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted = [0.0] * m
    running = 0.0
    for rank, idx in enumerate(order):
        candidate = (m - rank) * p_values[idx]
        running = max(running, candidate)      # enforce step-down monotonicity
        adjusted[idx] = min(1.0, running)
    return [
        {"adjusted_p": adjusted[i], "rejected": adjusted[i] <= alpha}
        for i in range(m)
    ]
