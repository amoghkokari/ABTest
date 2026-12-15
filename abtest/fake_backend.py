"""Deterministic, deliberately unpersuasive fake. Never calls a model or network."""
from .schemas import BackendError


class FakeBackend:
    name = 'deterministic-fake'
    version = '1.0'

    def __init__(self, fail_at=None, invalid_at=None):
        self.fail_at = fail_at
        self.invalid_at = invalid_at

    def _check(self, stage):
        if self.fail_at == stage:
            raise BackendError(f'Fake backend failed at {stage}; retry or revise the brief.')
        return self.invalid_at == stage

    def hypothesis(self, brief):
        if self._check('hypothesis'):
            return {'statement': ''}
        return {'statement': f'For {brief.audience}, an educational email may get more clicks than an urgency-focused email about {brief.product}.', 'metric': 'Click-through rate in a future real randomized experiment', 'assumptions': ['The audience has consented to email.', 'No real behavior is observed here.']}

    def variants(self, brief, hypothesis):
        if self._check('variants'):
            return {'A': {}}
        return {'A': {'subject': f'Learn about {brief.product}', 'body': f'Discover how {brief.product} could help {brief.audience}. Learn more about {brief.goal}.'}, 'B': {'subject': f'Explore {brief.product} today', 'body': f'Take a first step toward {brief.goal}. Explore {brief.product} now.'}}

    def feedback(self, brief, hypothesis, variants):
        if self._check('feedback'):
            return {'label': 'unlabeled', 'observations': []}
        return {'label': 'SYNTHETIC — NOT CUSTOMER EVIDENCE', 'observations': ['A: Consider whether the educational promise is specific enough.', 'B: Check whether urgency is justified.'],}
