"""Tests for the end-to-end marketing extension. Stdlib only.

Run:  python3 tests/test_marketing.py
"""
import hashlib
import json
import math
import os
import sys
import unittest
from statistics import NormalDist

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from abtest.fake_backend import FakeBackend
from abtest.marketing import (
    DEFAULT_EXPERIMENT,
    MARKETING_STAGES,
    SYNTHETIC,
    FakeMarketingBackend,
    MarketingWorkflow,
    build_report,
    validate_marketing,
)
from abtest.schemas import BackendError, SchemaValidationError


def complete_brief(flow):
    flow.set_brief({'product': 'a bookmarking tool', 'audience': 'busy readers',
                    'goal': 'try the free tier'})


def run_to(flow, target):
    """Advance until `target` stage is filled (inclusive)."""
    order = ('hypothesis', 'variants', 'feedback', 'segments', 'channels',
             'experiment', 'budget', 'checklist')
    for stage in order:
        if stage not in flow.data:
            assert flow.advance() == stage
        if stage == target:
            return


class TestValidation(unittest.TestCase):
    def test_segments_shares_must_sum_to_one(self):
        with self.assertRaises(SchemaValidationError):
            validate_marketing('segments', {'label': SYNTHETIC, 'segments': [
                {'name': 'a', 'share': 0.6, 'note': ''},
                {'name': 'b', 'share': 0.6, 'note': ''},
            ]})

    def test_segments_need_synthetic_label(self):
        with self.assertRaises(SchemaValidationError):
            validate_marketing('segments', {'label': 'REAL', 'segments': [
                {'name': 'a', 'share': 0.5, 'note': 'x'},
                {'name': 'b', 'share': 0.5, 'note': 'y'},
            ]})

    def test_channels_entries_validated(self):
        with self.assertRaises(SchemaValidationError):
            validate_marketing('channels', {'label': SYNTHETIC,
                                            'plan': [{'segment': '', 'channel': 'email',
                                                      'rationale': 'r'}]})

    def test_budget_must_sum_to_total(self):
        with self.assertRaises(SchemaValidationError):
            validate_marketing('budget', {'label': SYNTHETIC, 'total_usd': 100.0,
                                          'allocation': [
                {'channel': 'email', 'share': 0.5, 'amount_usd': 40.0,
                 'assumption': ''},
                {'channel': 'search', 'share': 0.5, 'amount_usd': 40.0,
                 'assumption': ''},
            ]})

    def test_checklist_required_categories(self):
        items = [{'category': 'ops', 'item': 'x', 'required': False}] * 6
        with self.assertRaises(SchemaValidationError):
            validate_marketing('checklist', {'items': items})

    def test_checklist_duplicates_rejected(self):
        item = {'category': 'consent', 'item': 'same', 'required': True}
        items = [item, dict(item)]
        items += [{'category': c, 'item': 'ok', 'required': True}
                  for c in ('tracking', 'analysis')]
        with self.assertRaises(SchemaValidationError):
            validate_marketing('checklist', {'items': items})

    def test_experiment_baseline_plus_mde_below_one(self):
        with self.assertRaises(SchemaValidationError):
            validate_marketing('experiment', {
                'design': 'two-proportion z-test, two-sided',
                'inputs': {'baseline_rate': 0.9, 'minimum_detectable_effect': 0.2,
                           'alpha': 0.05, 'power': 0.8, 'daily_traffic': 100},
                'outputs': {'sample_per_arm': 1, 'total_sample': 2,
                            'estimated_days': 7},
                'guardrails': ['g']})


class TestExperimentMath(unittest.TestCase):
    """The experiment stage is real statistics; check it against the formula."""

    def test_sample_size_matches_two_proportion_formula(self):
        backend = FakeMarketingBackend()
        result = backend.experiment(None, dict(DEFAULT_EXPERIMENT))
        p1 = DEFAULT_EXPERIMENT['baseline_rate']
        p2 = p1 + DEFAULT_EXPERIMENT['minimum_detectable_effect']
        z_a = NormalDist().inv_cdf(1 - DEFAULT_EXPERIMENT['alpha'] / 2)
        z_b = NormalDist().inv_cdf(DEFAULT_EXPERIMENT['power'])
        p_bar = (p1 + p2) / 2
        expected = ((z_a * math.sqrt(2 * p_bar * (1 - p_bar))
                    + z_b * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2
                   ) / (p2 - p1) ** 2
        self.assertEqual(result['outputs']['sample_per_arm'],
                         math.ceil(expected))
        self.assertEqual(result['outputs']['total_sample'],
                         2 * math.ceil(expected))

    def test_smaller_effect_needs_larger_sample(self):
        backend = FakeMarketingBackend()
        small = backend.experiment(None, {**DEFAULT_EXPERIMENT,
                                         'minimum_detectable_effect': 0.01})
        big = backend.experiment(None, {**DEFAULT_EXPERIMENT,
                                        'minimum_detectable_effect': 0.05})
        self.assertGreater(small['outputs']['sample_per_arm'],
                           big['outputs']['sample_per_arm'])

    def test_higher_power_needs_larger_sample(self):
        backend = FakeMarketingBackend()
        weak = backend.experiment(None, {**DEFAULT_EXPERIMENT, 'power': 0.5})
        strong = backend.experiment(None, {**DEFAULT_EXPERIMENT, 'power': 0.95})
        self.assertGreater(strong['outputs']['sample_per_arm'],
                           weak['outputs']['sample_per_arm'])

    def test_duration_covers_whole_weeks(self):
        backend = FakeMarketingBackend()
        result = backend.experiment(None, dict(DEFAULT_EXPERIMENT))
        self.assertGreaterEqual(result['outputs']['estimated_days'], 7)
        self.assertEqual(result['outputs']['estimated_days'] % 7, 0)
        expected_raw = result['outputs']['total_sample'] / DEFAULT_EXPERIMENT['daily_traffic']
        self.assertGreaterEqual(result['outputs']['estimated_days'], expected_raw)

    def test_guardrails_present(self):
        result = FakeMarketingBackend().experiment(None, dict(DEFAULT_EXPERIMENT))
        self.assertTrue(any('A/A' in g for g in result['guardrails']))
        self.assertTrue(any('primary metric' in g for g in result['guardrails']))


class TestMarketingWorkflow(unittest.TestCase):
    def test_full_pipeline_completes(self):
        flow = MarketingWorkflow()
        complete_brief(flow)
        stages = []
        while True:
            stage = flow.advance()
            stages.append(stage)
            if stage == 'complete':
                break
        self.assertEqual(stages, ['hypothesis', 'variants', 'feedback', 'segments',
                                  'channels', 'experiment', 'budget', 'checklist',
                                  'complete'])
        self.assertEqual(flow.status, 'complete')

    def test_every_stage_labeled_or_grounded(self):
        flow = MarketingWorkflow()
        complete_brief(flow)
        run_to(flow, 'checklist')
        self.assertEqual(flow.data['segments']['label'], SYNTHETIC)
        self.assertEqual(flow.data['channels']['label'], SYNTHETIC)
        self.assertEqual(flow.data['budget']['label'], SYNTHETIC)
        # the experiment stage is real arithmetic, not labeled synthetic
        self.assertNotIn('label', flow.data['experiment'])

    def test_deterministic_replay(self):
        flows = []
        for _ in range(2):
            flow = MarketingWorkflow()
            complete_brief(flow)
            run_to(flow, 'checklist')
            flows.append(flow.export())
        self.assertEqual(flows[0], flows[1])

    def test_export_digest_verifies(self):
        flow = MarketingWorkflow()
        complete_brief(flow)
        run_to(flow, 'checklist')
        blob = flow.export()
        envelope = json.loads(blob)
        payload = envelope['payload']
        canonical_local = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode('utf-8')
        self.assertEqual(envelope['sha256'],
                         hashlib.sha256(canonical_local).hexdigest())
        self.assertEqual(payload['schema_version'], 2)

    def test_export_requires_every_stage(self):
        flow = MarketingWorkflow()
        complete_brief(flow)
        run_to(flow, 'budget')
        with self.assertRaises(SchemaValidationError):
            flow.export()

    def test_cancel_and_resume(self):
        flow = MarketingWorkflow()
        complete_brief(flow)
        run_to(flow, 'feedback')
        flow.cancel()
        with self.assertRaises(BackendError):
            flow.advance()
        flow.resume()
        self.assertEqual(flow.advance(), 'segments')

    def test_backend_failure_is_explicit(self):
        flow = MarketingWorkflow(
            marketing=FakeMarketingBackend(fail_at='segments'))
        complete_brief(flow)
        run_to(flow, 'feedback')
        with self.assertRaises(BackendError):
            flow.advance()
        self.assertEqual(flow.status, 'error')
        self.assertIn('segments', flow.error)

    def test_invalid_output_is_rejected_not_sanitized(self):
        flow = MarketingWorkflow(
            marketing=FakeMarketingBackend(invalid_at='budget'))
        complete_brief(flow)
        run_to(flow, 'experiment')
        with self.assertRaises(SchemaValidationError):
            flow.advance()
        self.assertNotIn('budget', flow.data)

    def test_experiment_params_validated(self):
        flow = MarketingWorkflow()
        with self.assertRaises(SchemaValidationError):
            flow.set_experiment_params({**DEFAULT_EXPERIMENT, 'alpha': 1.5})
        with self.assertRaises(SchemaValidationError):
            flow.set_experiment_params({**DEFAULT_EXPERIMENT, 'daily_traffic': 0})
        with self.assertRaises(SchemaValidationError):
            flow.set_experiment_params({'alpha': 0.05})

    def test_changing_params_invalidates_downstream(self):
        flow = MarketingWorkflow()
        complete_brief(flow)
        run_to(flow, 'checklist')
        flow.set_experiment_params({**DEFAULT_EXPERIMENT,
                                    'minimum_detectable_effect': 0.05})
        self.assertNotIn('experiment', flow.data)
        self.assertNotIn('budget', flow.data)
        self.assertNotIn('checklist', flow.data)
        self.assertIn('channels', flow.data)

    def test_budget_validated_and_change_recomputes(self):
        flow = MarketingWorkflow()
        with self.assertRaises(SchemaValidationError):
            flow.set_budget(-5)
        complete_brief(flow)
        run_to(flow, 'budget')
        first_total = flow.data['budget']['total_usd']
        flow.set_budget(2500.0)
        self.assertNotIn('budget', flow.data)
        run_to(flow, 'checklist')
        allocation_sum = sum(e['amount_usd'] for e in flow.data['budget']['allocation'])
        self.assertAlmostEqual(allocation_sum, 2500.0, places=1)
        self.assertNotEqual(first_total, flow.data['budget']['total_usd'])

    def test_budget_allocation_shares_sum_to_one(self):
        flow = MarketingWorkflow()
        complete_brief(flow)
        run_to(flow, 'budget')
        self.assertAlmostEqual(
            sum(e['share'] for e in flow.data['budget']['allocation']), 1.0, places=3)


class TestSegmentsDeterminism(unittest.TestCase):
    def test_same_audience_same_segments(self):
        backend = FakeMarketingBackend()
        from abtest.schemas import Brief
        brief = Brief(product='a bookmarking tool', audience='busy readers',
                      goal='try the free tier')
        a = backend.segments(brief)
        b = backend.segments(brief)
        self.assertEqual(a, b)

    def test_segments_cover_whole_audience(self):
        flow = MarketingWorkflow()
        complete_brief(flow)
        run_to(flow, 'segments')
        self.assertAlmostEqual(
            sum(s['share'] for s in flow.data['segments']['segments']), 1.0)


class TestReport(unittest.TestCase):
    def test_report_renders_every_section(self):
        flow = MarketingWorkflow()
        complete_brief(flow)
        run_to(flow, 'checklist')
        report = build_report(flow.data)
        for heading in ('# End-to-end marketing plan', '## Hypothesis', '## Variants',
                        '## Segments', '## Channel plan', '## Experiment design',
                        '## Budget', '## Launch checklist', '## Guardrails'):
            self.assertIn(heading, report)
        self.assertIn(SYNTHETIC, report)
        self.assertIn('bookmarking tool', report)

    def test_report_includes_disclaimer(self):
        flow = MarketingWorkflow()
        complete_brief(flow)
        run_to(flow, 'checklist')
        report = build_report(flow.data)
        self.assertIn('NOT customer evidence', report)


class TestBaseWorkflowUnchanged(unittest.TestCase):
    def test_base_export_still_schema_v1(self):
        from abtest.workflow import Workflow
        flow = Workflow(FakeBackend())
        flow.set_brief({'product': 'a tool', 'audience': 'readers', 'goal': 'sign up'})
        while flow.advance() != 'complete':
            pass
        payload = json.loads(flow.export())['payload']
        self.assertEqual(payload['schema_version'], 1)
        self.assertIn('feedback', payload['workflow'])
        self.assertNotIn('segments', payload['workflow'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
