import hashlib
import json
import unittest
from abtest.fake_backend import FakeBackend
from abtest.schemas import SchemaValidationError, BackendError
from abtest.workflow import Workflow, canonical


class OfflineTests(unittest.TestCase):
    def make(self, backend=None):
        w = Workflow(backend or FakeBackend())
        w.set_brief({'product': 'garden planner', 'audience': 'new gardeners', 'goal': 'try the planner'})
        return w

    def test_full_and_reproducible_export(self):
        exports = []
        for _ in range(2):
            w = self.make()
            for stage in ('hypothesis', 'variants', 'feedback'):
                self.assertEqual(w.advance(), stage)
            doc = json.loads(w.export())
            self.assertEqual(doc['sha256'], hashlib.sha256(canonical(doc['payload'])).hexdigest())
            self.assertIn('NOT customer evidence', doc['payload']['disclaimer'])
            self.assertNotEqual(w.data['variants']['A'], w.data['variants']['B'])
            exports.append(w.export())
        self.assertEqual(*exports)

    def test_bad_input(self):
        with self.assertRaises(SchemaValidationError):
            Workflow(FakeBackend()).set_brief({'product': '', 'audience': 'aaa', 'goal': 'bbb'})

    def test_invalid_backend_output(self):
        for stage in ('hypothesis', 'variants', 'feedback'):
            w = self.make(FakeBackend(invalid_at=stage))
            for _ in range(('hypothesis', 'variants', 'feedback').index(stage)):
                w.advance()
            with self.assertRaises(SchemaValidationError):
                w.advance()
            self.assertEqual(w.status, 'error')
            self.assertNotIn(stage, w.data)

    def test_backend_error_is_explicit_and_retryable(self):
        w = self.make(FakeBackend(fail_at='variants'))
        w.advance()
        with self.assertRaisesRegex(BackendError, 'failed at variants'):
            w.advance()
        w.backend.fail_at = None
        self.assertEqual(w.advance(), 'variants')

    def test_cancel_resume(self):
        w = self.make()
        w.cancel()
        with self.assertRaises(BackendError):
            w.advance()
        with self.assertRaises(SchemaValidationError):
            w.export()
        w.resume()
        self.assertEqual(w.advance(), 'hypothesis')

    def test_export_requires_completion(self):
        with self.assertRaises(SchemaValidationError):
            self.make().export()

if __name__ == '__main__':
    unittest.main()
