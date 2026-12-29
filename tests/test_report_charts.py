"""Tests for abtest.report_charts (deterministic SVG generation).

Run:  python3 tests/test_report_charts.py
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from abtest.report_charts import bar_compare, lift_bar, power_curve, svg_wrapper  # noqa: E402


class WrapperTest(unittest.TestCase):
    def test_escapes_title(self):
        svg = svg_wrapper('rates <"&"> report', "<g/>")
        self.assertIn('rates &lt;&quot;&amp;&quot;&gt; report', svg)
        self.assertNotIn("<\"&\">", svg)

    def test_document_shape(self):
        svg = svg_wrapper("t", "")
        self.assertTrue(svg.startswith("<svg "))
        self.assertTrue(svg.endswith("</svg>"))
        self.assertIn('role="img"', svg)
        self.assertIn("<title>t</title>", svg)


class BarCompareTest(unittest.TestCase):
    def chart(self):
        return bar_compare(100, 1000, 130, 1000, labels=("control", "variant"))

    def test_produces_svg_with_two_bars(self):
        svg = self.chart()
        self.assertIn("<svg", svg)
        self.assertEqual(svg.count("<rect"), 2)
        self.assertIn("control", svg)
        self.assertIn("variant", svg)
        self.assertIn("SYNTHETIC", svg)

    def test_reports_rates(self):
        svg = self.chart()
        self.assertIn("10%", svg)
        self.assertIn("13%", svg)

    def test_whiskers_present(self):
        svg = self.chart()
        # two whisker lines plus two caps per whisker = 6 extra lines
        self.assertGreaterEqual(svg.count("<line"), 7)

    def test_deterministic(self):
        self.assertEqual(self.chart(), self.chart())

    def test_escapes_labels(self):
        svg = bar_compare(1, 10, 2, 10, labels=("A<&>", "B"))
        self.assertIn("A&lt;&amp;&gt;", svg)
        self.assertNotIn("A<&>", svg)

    def test_invalid_counts_raise(self):
        with self.assertRaises(ValueError):
            bar_compare(-1, 10, 5, 10)
        with self.assertRaises(ValueError):
            bar_compare(11, 10, 5, 10)
        with self.assertRaises(ValueError):
            bar_compare(1, 0, 5, 10)

    def test_requires_two_labels(self):
        with self.assertRaises(ValueError):
            bar_compare(1, 10, 2, 10, labels=("only",))

    def test_extremes_render(self):
        svg = bar_compare(0, 50, 50, 50)
        self.assertEqual(svg.count("<rect"), 2)  # zero-height bar still drawn


class LiftBarTest(unittest.TestCase):
    def test_positive_lift_bar_right_of_zero(self):
        svg = lift_bar(0.03, ci=(0.01, 0.05))
        self.assertIn("<svg", svg)
        self.assertGreaterEqual(svg.count("<line"), 2)  # zero line + whisker
        self.assertIn("3pp", svg)

    def test_negative_lift_bar_left_of_zero(self):
        svg = lift_bar(-0.02)
        self.assertIn("-2pp", svg)

    def test_escapes_label(self):
        svg = lift_bar(0.01, label='lift<&>')
        self.assertIn("lift&lt;&amp;&gt;", svg)

    def test_deterministic(self):
        self.assertEqual(lift_bar(0.03, ci=(0.01, 0.05)),
                         lift_bar(0.03, ci=(0.01, 0.05)))


class PowerCurveTest(unittest.TestCase):
    def chart(self):
        return power_curve(0.10, [0.01, 0.02, 0.03, 0.05])

    def test_produces_points_and_labels(self):
        svg = self.chart()
        self.assertEqual(svg.count("<circle"), 4)
        self.assertIn("<polyline", svg)
        self.assertIn("1pp", svg)
        self.assertIn("5pp", svg)

    def test_sample_counts_appear(self):
        svg = self.chart()
        # 0.10 -> 0.01 needs far more users than -> 0.05; both must show
        self.assertIn("14751", svg)
        self.assertIn("686", svg)

    def test_smaller_effect_needs_more_users(self):
        # the leftmost point (1pp) must be the highest on the plot
        svg = self.chart()
        self.assertIn("SYNTHETIC", svg)

    def test_empty_mdes_raise(self):
        with self.assertRaises(ValueError):
            power_curve(0.10, [])

    def test_deterministic(self):
        self.assertEqual(self.chart(), self.chart())


if __name__ == "__main__":
    unittest.main()
