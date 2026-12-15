"""Adapter-driven stepper and canonical, reproducible export."""
import hashlib
import json
from dataclasses import asdict
from .schemas import Brief, BackendError, SchemaValidationError, validate

STAGES = ('brief', 'hypothesis', 'variants', 'feedback', 'export')
DISCLAIMER = 'Synthetic examples are NOT customer evidence or measured lift. Validate with real consenting users and a randomized experiment.'


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


class Workflow:
    def __init__(self, backend):
        self.backend = backend
        self.data = {}
        self.status = 'ready'
        self.error = None
        self.cancelled = False

    def cancel(self):
        self.cancelled = True
        self.status = 'cancelled'

    def resume(self):
        self.cancelled = False
        self.status = 'ready'
        self.error = None

    def set_brief(self, values):
        try:
            if not isinstance(values, dict) or set(values) != {'product', 'audience', 'goal'}:
                raise SchemaValidationError('Brief requires product, audience and goal')
            brief = Brief(**values)
            self.data = {'brief': asdict(brief)}
            self.status, self.error, self.cancelled = 'ready', None, False
        except (SchemaValidationError, TypeError) as exc:
            self.status, self.error = 'error', str(exc)
            raise SchemaValidationError(str(exc)) from exc

    def advance(self):
        if self.cancelled:
            raise BackendError('Cancelled. Resume before continuing.')
        if 'brief' not in self.data:
            raise SchemaValidationError('Complete the brief first')
        stage = next((s for s in STAGES[1:4] if s not in self.data), None)
        if stage is None:
            self.status = 'complete'
            return 'complete'
        self.status = 'running'
        try:
            brief = Brief(**self.data['brief'])
            if stage == 'hypothesis':
                result = self.backend.hypothesis(brief)
            elif stage == 'variants':
                result = self.backend.variants(brief, self.data['hypothesis'])
            else:
                result = self.backend.feedback(brief, self.data['hypothesis'], self.data['variants'])
            self.data[stage] = validate(stage, result)
            self.status, self.error = 'ready', None
            return stage
        except Exception as exc:
            self.status, self.error = 'error', str(exc)
            if isinstance(exc, (SchemaValidationError, BackendError)):
                raise
            raise BackendError(f'{stage} backend error: {exc}') from exc

    def export(self):
        if self.cancelled or any(s not in self.data for s in STAGES[:4]):
            raise SchemaValidationError('Complete all steps before exporting')
        payload = {'schema_version': 1, 'backend': {'name': self.backend.name, 'version': self.backend.version}, 'disclaimer': DISCLAIMER, 'workflow': self.data}
        digest = hashlib.sha256(canonical(payload)).hexdigest()
        return canonical({'sha256': digest, 'payload': payload}) + b'\n'
