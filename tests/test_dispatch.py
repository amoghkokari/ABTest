import sys
import tempfile
import unittest
from pathlib import Path
from abtest.dispatch import Task, Handoff, dispatch, review_gate, run_task, ROUTES


class DispatchTests(unittest.TestCase):
    def task(self, root):
        # Relative paths are required by the dispatcher.
        root = Path(root).name
        return Task('t', 'builder', 'developer', 'create one artifact', [root + '/artifact'], [sys.executable, '-c', f"from pathlib import Path; Path('{root}/artifact').write_text('ok'); Path('{root}/usage').write_text('''{{\"input_tokens\":2,\"output_tokens\":3,\"cache_read_tokens\":0,\"cache_write_tokens\":0}}''')"], ROUTES['developer'], usage_file=root + '/usage')

    def test_success_and_gate(self):
        with tempfile.TemporaryDirectory(dir='.') as tmp:
            task = self.task(tmp)
            handoff = run_task(task, {task.model})
            self.assertEqual(handoff.status, 'awaiting_review')
            self.assertEqual(handoff.usage['input_tokens'], 2)
            self.assertEqual(handoff.cost_usd, 0.0)
            with self.assertRaises(ValueError):
                review_gate(handoff, Handoff('q', 'builder', 'passed', [], 'ok', task.model), 'tester')
            review_gate(handoff, Handoff('q', 'independent-qa', 'passed', [], 'ok', task.model), 'tester')
            self.assertEqual(handoff.status, 'passed')

    def test_no_fallback(self):
        with tempfile.TemporaryDirectory(dir='.') as tmp:
            task = self.task(tmp)
            self.assertIn('no fallback', run_task(task, set()).evidence)

    def test_ownership_conflict(self):
        with tempfile.TemporaryDirectory(dir='.') as tmp:
            a, b = self.task(tmp), self.task(tmp)
            b.id = 'other'
            with self.assertRaises(ValueError):
                dispatch([a, b], {a.model})

    def test_failure_retries(self):
        with tempfile.TemporaryDirectory(dir='.') as tmp:
            task = self.task(tmp)
            task.command = [sys.executable, '-c', 'raise SystemExit(7)']
            delays = []
            result = run_task(task, {task.model}, sleep=delays.append)
            self.assertEqual(result.status, 'failed')
            self.assertEqual(result.attempts, 2)
            self.assertEqual(delays, [0.1])

    def test_budget_exceeded(self):
        with tempfile.TemporaryDirectory(dir='.') as tmp:
            task = self.task(tmp)
            task.token_budget = 1
            task.retries = 0
            self.assertIn('budget exceeded', run_task(task, {task.model}).evidence)

if __name__ == '__main__':
    unittest.main()
