"""Tests for abtest.experiment_stats (stdlib only, deterministic).

Run:  python3 tests/test_experiment_stats.py
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from abtest.experiment_stats import (  # noqa: E402
    achieved_power,
    alpha_spending,
    alpha_spending as spend,
    bonferroni_threshold,
    beta_posterior,
    holm_bonferroni,
    posterior_credible_interval,
    posterior_mean,
    probability_b_beats_a,
    required_sample_size,
    sequential_check,
    two_proportion_z_test,
)


class ZTestTest(unittest.TestCase):
    def test_known_significant_result(self):
        # 100/1000 vs 130/1000: z around 2.1, p just under 0.05
        res = two_proportion_z_test(100, 1000, 130, 1000)
        self.assertGreater(res["z"], 2.0)
        self.assertLess(res["p_two_sided"], 0.05)
        self.assertAlmostEqual(res["delta"], 0.03)

    def test_identical_arms_give_zero_z(self):
        res = two_proportion_z_test(50, 500, 50, 500)
        self.assertEqual(res["z"], 0.0)
        self.assertAlmostEqual(res["p_two_sided"], 1.0)

    def test_sign_flips_with_arm_order(self):
        forward = two_proportion_z_test(100, 1000, 130, 1000)
        backward = two_proportion_z_test(130, 1000, 100, 1000)
        self.assertAlmostEqual(forward["z"], -backward["z"])

    def test_matches_normal_distribution(self):
        res = two_proportion_z_test(120, 1200, 150, 1200)
        expected = 2 * (1 - 0.5 * (1 + math.erf(abs(res["z"]) / math.sqrt(2))))
        self.assertAlmostEqual(res["p_two_sided"], expected, places=10)

    def test_invalid_counts_raise(self):
        for args in ((-1, 10, 5, 10), (11, 10, 5, 10), (5, 0, 5, 10),
                     (5, 10, 5.5, 10)):
            with self.assertRaises(ValueError):
                two_proportion_z_test(*args)

    def test_degenerate_variance_raises(self):
        with self.assertRaises(ValueError):
            two_proportion_z_test(10, 10, 20, 20)  # all-one in both arms


class AlphaSpendingTest(unittest.TestCase):
    def test_spends_exactly_overall_alpha_at_completion(self):
        for method in ("obrien_fleming", "pocock"):
            self.assertAlmostEqual(spend(1.0, method, 0.05), 0.05, places=6)

    def test_obrien_fleming_is_conservative_early(self):
        early = spend(0.25, "obrien_fleming", 0.05)
        self.assertLess(early, 0.001)  # very strict first look

    def test_spending_is_monotone_in_information(self):
        for method in ("obrien_fleming", "pocock"):
            values = [spend(t / 10, method, 0.05) for t in range(1, 11)]
            self.assertEqual(values, sorted(values), method)

    def test_pocock_spends_faster_than_obrien_fleming(self):
        self.assertGreater(spend(0.25, "pocock", 0.05),
                           spend(0.25, "obrien_fleming", 0.05))

    def test_invalid_inputs_raise(self):
        with self.assertRaises(ValueError):
            spend(0.0)
        with self.assertRaises(ValueError):
            spend(1.5)
        with self.assertRaises(ValueError):
            spend(0.5, "unknown_method")
        with self.assertRaises(ValueError):
            spend(0.5, overall_alpha=0)

    def test_sequential_check_rejects_strong_early_result(self):
        res = sequential_check(1e-9, 0.25)  # overwhelming early evidence
        self.assertTrue(res["stop"])
        self.assertEqual(res["decision"], "reject")

    def test_sequential_check_continues_on_weak_early_result(self):
        res = sequential_check(0.04, 0.25)  # nominally significant, too early
        self.assertFalse(res["stop"])
        self.assertEqual(res["decision"], "continue")
        self.assertLess(res["boundary_p"], 0.01)

    def test_sequential_check_at_full_information(self):
        res = sequential_check(0.04, 1.0)
        self.assertTrue(res["stop"])  # final look uses the full alpha


class BetaPosteriorTest(unittest.TestCase):
    def test_uniform_prior_shifts_by_data(self):
        a, b = beta_posterior(80, 100)
        self.assertEqual((a, b), (81, 21))

    def test_posterior_mean_matches_ratio(self):
        self.assertAlmostEqual(posterior_mean(80, 100), 81 / 102)

    def test_informative_prior_pulls_toward_prior(self):
        weak = posterior_mean(10, 100, prior_alpha=1, prior_beta=1)
        strong = posterior_mean(10, 100, prior_alpha=50, prior_beta=50)
        self.assertGreater(strong, weak)  # prior at 0.5 pulls the mean up

    def test_invalid_inputs_raise(self):
        with self.assertRaises(ValueError):
            beta_posterior(-1, 10)
        with self.assertRaises(ValueError):
            beta_posterior(5, 3)
        with self.assertRaises(ValueError):
            beta_posterior(5, 10, prior_alpha=0)

    def test_credible_interval_brackets_the_mean(self):
        lo, hi = posterior_credible_interval(100, 1000, level=0.95)
        mean = posterior_mean(100, 1000)
        self.assertLess(lo, mean < hi and mean, hi)
        # for n=1000 the interval should be tight
        self.assertLess(hi - lo, 0.08)

    def test_credible_interval_narrows_with_n(self):
        small = posterior_credible_interval(10, 100)
        large = posterior_credible_interval(100, 1000)
        self.assertLess(large[1] - large[0], small[1] - small[0])

    def test_credible_interval_level_matters(self):
        narrow = posterior_credible_interval(50, 500, level=0.5)
        wide = posterior_credible_interval(50, 500, level=0.99)
        self.assertLess(narrow[1] - narrow[0], wide[1] - wide[0])

    def test_probability_b_beats_a_is_half_for_identical_arms(self):
        p = probability_b_beats_a(50, 100, 50, 100)
        self.assertAlmostEqual(p, 0.5)

    def test_probability_b_beats_a_grows_with_lift(self):
        small = probability_b_beats_a(100, 1000, 110, 1000)
        large = probability_b_beats_a(100, 1000, 140, 1000)
        self.assertLess(small, large)
        self.assertGreater(large, 0.99)

    def test_probability_b_beats_a_between_zero_and_one(self):
        for sa, na, sb, nb in ((1, 10, 2, 10), (9, 10, 1, 10), (0, 50, 0, 50)):
            p = probability_b_beats_a(sa, na, sb, nb)
            self.assertGreaterEqual(p, 0.0)
            self.assertLessEqual(p, 1.0)


class PowerTest(unittest.TestCase):
    def test_marketing_default_is_reproduced(self):
        # the marketing workflow's documented default: 3,841 per arm
        n = required_sample_size(0.10, 0.02, alpha=0.05, power=0.80)
        self.assertEqual(n, 3841)

    def test_larger_mde_needs_fewer_users(self):
        small_mde = required_sample_size(0.10, 0.01)
        large_mde = required_sample_size(0.10, 0.05)
        self.assertLess(large_mde, small_mde)

    def test_higher_power_needs_more_users(self):
        low = required_sample_size(0.10, 0.02, power=0.8)
        high = required_sample_size(0.10, 0.02, power=0.9)
        self.assertLess(low, high)

    def test_achieved_power_at_required_n_matches_target(self):
        n = required_sample_size(0.10, 0.02, power=0.8)
        self.assertGreater(achieved_power(n, 0.10, 0.02), 0.79)

    def test_power_grows_with_n(self):
        small = achieved_power(500, 0.10, 0.02)
        large = achieved_power(5000, 0.10, 0.02)
        self.assertLess(small, large)

    def test_invalid_inputs_raise(self):
        with self.assertRaises(ValueError):
            required_sample_size(1.5, 0.02)
        with self.assertRaises(ValueError):
            required_sample_size(0.1, -0.02)
        with self.assertRaises(ValueError):
            required_sample_size(0.95, 0.10)  # baseline + MDE > 1
        with self.assertRaises(ValueError):
            achieved_power(0, 0.1, 0.02)


class MultipleComparisonsTest(unittest.TestCase):
    def test_bonferroni_threshold(self):
        self.assertAlmostEqual(bonferroni_threshold(0.05, 5), 0.01)

    def test_bonferroni_rejects(self):
        self.assertLess(0.008, bonferroni_threshold(0.05, 5))

    def test_holm_orders_p_values(self):
        res = holm_bonferroni([0.01, 0.04, 0.03])
        self.assertTrue(res[0]["rejected"])   # smallest p, adjusted 3*0.01=0.03
        self.assertLessEqual(res[0]["adjusted_p"], res[2]["adjusted_p"])
        self.assertLessEqual(res[2]["adjusted_p"], res[1]["adjusted_p"])

    def test_holm_strictly_more_powerful_than_bonferroni(self):
        p = [0.01, 0.04, 0.03, 0.005]
        holm = holm_bonferroni(p, alpha=0.05)
        bonf = [pi <= bonferroni_threshold(0.05, len(p)) for pi in p]
        self.assertGreaterEqual(sum(r["rejected"] for r in holm), sum(bonf))

    def test_holm_rejects_all_when_all_p_tiny(self):
        res = holm_bonferroni([0.001, 0.002, 0.003])
        self.assertTrue(all(r["rejected"] for r in res))

    def test_holm_rejects_none_when_all_p_large(self):
        res = holm_bonferroni([0.5, 0.6, 0.7])
        self.assertFalse(any(r["rejected"] for r in res))

    def test_holm_adjusted_p_are_monotone(self):
        p = [0.9, 0.01, 0.2, 0.001]
        res = holm_bonferroni(p)
        order = sorted(range(len(p)), key=lambda i: p[i])
        adjusted_in_rank_order = [res[i]["adjusted_p"] for i in order]
        self.assertEqual(adjusted_in_rank_order, sorted(adjusted_in_rank_order))

    def test_holm_monotone_in_rank(self):
        res = holm_bonferroni([0.01, 0.02, 0.06])
        # the sorted p-values map to non-decreasing adjusted p
        order = sorted(range(3), key=lambda i: [0.01, 0.02, 0.06][i])
        adj = [res[i]["adjusted_p"] for i in order]
        self.assertEqual(adj, sorted(adj))

    def test_holm_empty_list(self):
        self.assertEqual(holm_bonferroni([]), [])

    def test_invalid_p_values_raise(self):
        with self.assertRaises(ValueError):
            holm_bonferroni([0.1, -0.1])
        with self.assertRaises(ValueError):
            holm_bonferroni([0.1], alpha=0)


if __name__ == "__main__":
    unittest.main()
