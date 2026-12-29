"""End-to-end marketing pipeline: extends the offline A/B planning workflow.

Stages after the base four (brief -> hypothesis -> variants -> feedback):

    segments    deterministic audience segmentation (SYNTHETIC)
    channels    per-segment channel plan with rationale (SYNTHETIC)
    experiment real statistics: two-proportion sample size, duration, guardrails
    budget      deterministic allocation with labeled SYNTHETIC cost assumptions
    checklist   launch checklist (consent, tracking, analysis hygiene)
    export      canonical JSON with sha256 digest (schema_version 2)

Honesty rules, inherited from the base workflow:
- Nothing here observes real customers. Segment/channel/budget numbers are
  deterministic planning scaffolds labeled SYNTHETIC, never evidence.
- The experiment stage is real arithmetic (NormalDist from the standard
  library), but its OUTPUTS are forecasts, not measurements.
- Failures are explicit: no backend substitution, no silent fallback.
"""
import hashlib
import json
import math
from dataclasses import asdict
from statistics import NormalDist

from .fake_backend import FakeBackend
from .schemas import BackendError, Brief, SchemaValidationError
from .workflow import DISCLAIMER, Workflow, canonical

SYNTHETIC = 'SYNTHETIC — NOT CUSTOMER EVIDENCE'
MARKETING_STAGES = ('segments', 'channels', 'experiment', 'budget', 'checklist')
STAGES = ('brief', 'hypothesis', 'variants', 'feedback') + MARKETING_STAGES + ('export',)

DEFAULT_EXPERIMENT = {
    'baseline_rate': 0.10,     # assumed conversion/click rate of variant A
    'minimum_detectable_effect': 0.02,  # absolute lift variant B must show
    'alpha': 0.05,
    'power': 0.80,
    'daily_traffic': 5000,      # assignable unique users per day, both arms
}


# ---------------------------------------------------------------------------
# Validation for the marketing stages (extends schemas.validate)
# ---------------------------------------------------------------------------

def validate_marketing(stage, value):
    if not isinstance(value, dict):
        raise SchemaValidationError(f'{stage}: expected an object')
    expected = {
        'segments': ('label', 'segments'),
        'channels': ('label', 'plan'),
        'experiment': ('design', 'inputs', 'outputs', 'guardrails'),
        'budget': ('label', 'total_usd', 'allocation'),
        'checklist': ('items',),
    }[stage]
    if set(value) != set(expected):
        raise SchemaValidationError(f'{stage}: expected fields {", ".join(expected)}')

    if stage == 'segments':
        if value['label'] != SYNTHETIC or not isinstance(value['segments'], list) \
                or len(value['segments']) < 2:
            raise SchemaValidationError('segments: synthetic label and >=2 segments required')
        share_sum = 0.0
        for seg in value['segments']:
            if not isinstance(seg, dict) or set(seg) != {'name', 'share', 'note'} \
                    or not isinstance(seg['name'], str) or not seg['name'].strip() \
                    or not isinstance(seg['share'], (int, float)) \
                    or not 0 < seg['share'] <= 1 or not isinstance(seg['note'], str):
                raise SchemaValidationError('segments: invalid segment entry')
            share_sum += seg['share']
        if abs(share_sum - 1.0) > 1e-9:
            raise SchemaValidationError('segments: shares must sum to 1')

    elif stage == 'channels':
        if value['label'] != SYNTHETIC or not isinstance(value['plan'], list) \
                or not value['plan']:
            raise SchemaValidationError('channels: synthetic label and plan required')
        for entry in value['plan']:
            if not isinstance(entry, dict) or set(entry) != {'segment', 'channel', 'rationale'} \
                    or not all(isinstance(entry[k], str) and entry[k].strip()
                               for k in ('segment', 'channel', 'rationale')):
                raise SchemaValidationError('channels: invalid plan entry')

    elif stage == 'experiment':
        design = value['design']
        inputs = value['inputs']
        outputs = value['outputs']
        guardrails = value['guardrails']
        if design != 'two-proportion z-test, two-sided' or not isinstance(inputs, dict) \
                or set(inputs) != {'baseline_rate', 'minimum_detectable_effect',
                                  'alpha', 'power', 'daily_traffic'}:
            raise SchemaValidationError('experiment: design contract violated')
        for key in ('baseline_rate', 'minimum_detectable_effect', 'alpha', 'power'):
            if not isinstance(inputs[key], (int, float)) or not 0 < inputs[key] < 1:
                raise SchemaValidationError(f'experiment: {key} must be in (0,1)')
        if not isinstance(inputs['daily_traffic'], int) or inputs['daily_traffic'] <= 0:
            raise SchemaValidationError('experiment: daily_traffic must be a positive integer')
        if inputs['baseline_rate'] + inputs['minimum_detectable_effect'] >= 1:
            raise SchemaValidationError('experiment: baseline + MDE must stay below 1')
        for key in ('sample_per_arm', 'total_sample', 'estimated_days'):
            if not isinstance(outputs.get(key), int) or outputs[key] <= 0:
                raise SchemaValidationError(f'experiment: {key} must be a positive integer')
        if not isinstance(guardrails, list) or not guardrails \
                or not all(isinstance(g, str) and g.strip() for g in guardrails):
            raise SchemaValidationError('experiment: guardrails required')

    elif stage == 'budget':
        if value['label'] != SYNTHETIC \
                or not isinstance(value['total_usd'], (int, float)) or value['total_usd'] < 0 \
                or not isinstance(value['allocation'], list) or not value['allocation']:
            raise SchemaValidationError('budget: synthetic label, total and allocation required')
        allocated = 0.0
        for entry in value['allocation']:
            if not isinstance(entry, dict) \
                    or set(entry) != {'channel', 'share', 'amount_usd', 'assumption'} \
                    or not isinstance(entry['channel'], str) or not entry['channel'].strip() \
                    or not isinstance(entry['share'], (int, float)) or not 0 <= entry['share'] <= 1 \
                    or not isinstance(entry['amount_usd'], (int, float)) or entry['amount_usd'] < 0 \
                    or not isinstance(entry['assumption'], str):
                raise SchemaValidationError('budget: invalid allocation entry')
            allocated += entry['amount_usd']
        if abs(allocated - value['total_usd']) > 0.01:
            raise SchemaValidationError('budget: allocation must sum to the total')

    elif stage == 'checklist':
        items = value['items']
        if not isinstance(items, list) or len(items) < 5:
            raise SchemaValidationError('checklist: at least five items required')
        seen = set()
        for item in items:
            if not isinstance(item, dict) or set(item) != {'category', 'item', 'required'} \
                    or not isinstance(item['category'], str) or not item['category'].strip() \
                    or not isinstance(item['item'], str) or not item['item'].strip() \
                    or not isinstance(item['required'], bool):
                raise SchemaValidationError('checklist: invalid item')
            key = (item['category'], item['item'])
            if key in seen:
                raise SchemaValidationError('checklist: duplicate item')
            seen.add(key)
        required_categories = {item['category'] for item in items if item['required']}
        for needed in ('consent', 'tracking', 'analysis'):
            if needed not in required_categories:
                raise SchemaValidationError(f'checklist: required category "{needed}" missing')
    return value


# ---------------------------------------------------------------------------
# Deterministic fake marketing backend
# ---------------------------------------------------------------------------

class FakeMarketingBackend:
    """Deterministic, transparent planning scaffolds. Never evidence."""
    name = 'deterministic-marketing-fake'
    version = '1.0'

    def __init__(self, fail_at=None, invalid_at=None):
        self.fail_at = fail_at
        self.invalid_at = invalid_at

    def _check(self, stage):
        if self.fail_at == stage:
            raise BackendError(f'Marketing backend failed at {stage}; retry or revise.')
        return self.invalid_at == stage

    def segments(self, brief):
        if self._check('segments'):
            return {'label': '', 'segments': []}
        # Deterministic pick of a preset by stable hash of the audience text.
        presets = [
            [{'name': 'New contacts', 'share': 0.40,
              'note': 'No click in the last 90 days (assumed).'},
             {'name': 'Engaged core', 'share': 0.35,
              'note': 'Clicked at least once in the last 30 days (assumed).'},
             {'name': 'At-risk', 'share': 0.25,
              'note': 'Was engaged, inactive for 60-90 days (assumed).'}],
            [{'name': 'First-time visitors', 'share': 0.50,
              'note': 'Single session, no return (assumed).'},
             {'name': 'Returning explorers', 'share': 0.30,
              'note': 'Two or more sessions, no conversion (assumed).'},
             {'name': 'Cart abandoners', 'share': 0.20,
              'note': 'Started the goal action, did not finish (assumed).'}],
            [{'name': 'Small teams', 'share': 0.45,
              'note': 'Under 10 seats (assumed).'},
             {'name': 'Growing teams', 'share': 0.35,
              'note': '10-50 seats (assumed).'},
             {'name': 'Enterprise prospects', 'share': 0.20,
              'note': 'Above 50 seats (assumed).'}],
        ]
        pick = int(hashlib.sha256(brief.audience.encode('utf-8')).hexdigest(), 16) % len(presets)
        return {'label': SYNTHETIC, 'segments': presets[pick]}

    def channels(self, brief, segments):
        if self._check('channels'):
            return {'label': '', 'plan': []}
        plan = []
        for seg in segments['segments']:
            plan.append({
                'segment': seg['name'],
                'channel': 'email',
                'rationale': f'Owned channel: no ad spend, direct consent-based reach (planning assumption for {brief.product}).',
            })
        plan.append({
            'segment': segments['segments'][0]['name'],
            'channel': 'social-organic',
            'rationale': 'Test creative hooks cheaply before spending (planning assumption).',
        })
        plan.append({
            'segment': segments['segments'][-1]['name'],
            'channel': 'search',
            'rationale': 'Capture existing intent near the goal (planning assumption).',
        })
        return {'label': SYNTHETIC, 'plan': plan}

    def experiment(self, brief, inputs):
        """Real arithmetic: sample size for a two-sided two-proportion z-test."""
        if self._check('experiment'):
            return {'design': '', 'inputs': {}, 'outputs': {}, 'guardrails': []}
        baseline = inputs['baseline_rate']
        mde = inputs['minimum_detectable_effect']
        alpha = inputs['alpha']
        power = inputs['power']
        p1, p2 = baseline, baseline + mde
        z_alpha = NormalDist().inv_cdf(1 - alpha / 2)
        z_power = NormalDist().inv_cdf(power)
        p_bar = (p1 + p2) / 2
        numerator = (z_alpha * math.sqrt(2 * p_bar * (1 - p_bar))
                     + z_power * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2
        sample_per_arm = math.ceil(numerator / (p2 - p1) ** 2)
        total = 2 * sample_per_arm
        days = math.ceil(total / inputs['daily_traffic'])
        days = max(days, 7)  # never recommend less than a week
        if days % 7:
            days += 7 - (days % 7)  # whole weeks to cover weekly cycles
        return {
            'design': 'two-proportion z-test, two-sided',
            'inputs': inputs,
            'outputs': {
                'sample_per_arm': sample_per_arm,
                'total_sample': total,
                'estimated_days': days,
            },
            'guardrails': [
                'Run an A/A test first: the pipeline must detect no effect where none exists.',
                'One primary metric only; all other metrics are exploratory.',
                'Freeze the sample size before launch; no peeking-stopping.',
                'Check segment balance at the end; randomization must hold within segments.',
                'Novelty effects can inflate early lift: judge full weeks, not day one.',
            ],
        }

    def budget(self, brief, channels, total_usd, experiment):
        if self._check('budget'):
            return {'label': '', 'total_usd': 0, 'allocation': []}
        weights = {'email': 0.40, 'social-organic': 0.10, 'search': 0.30, 'social-paid': 0.20}
        present = {entry['channel'] for entry in channels['plan']}
        used = {ch: w for ch, w in weights.items() if ch in present}
        scale = sum(used.values())
        allocation = []
        for channel, weight in sorted(used.items()):
            share = weight / scale
            allocation.append({
                'channel': channel,
                'share': round(share, 4),
                'amount_usd': round(total_usd * share, 2),
                'assumption': 'Assumed cost basis; replace with real quotes. '
                              'Experiment traffic itself needs no paid spend.',
            })
        return {'label': SYNTHETIC, 'total_usd': round(float(total_usd), 2),
                'allocation': allocation}

    def checklist(self, brief):
        if self._check('checklist'):
            return {'items': []}
        return {'items': [
            {'category': 'consent', 'item': 'Every recipient has a lawful consent basis and a working unsubscribe.', 'required': True},
            {'category': 'consent', 'item': 'Privacy policy link resolves in every template.', 'required': True},
            {'category': 'tracking', 'item': 'UTM/link tags distinguish variant, channel and segment.', 'required': True},
            {'category': 'tracking', 'item': 'Event for the primary metric fires exactly once per user.', 'required': True},
            {'category': 'analysis', 'item': 'Primary metric, alpha, power and sample size are frozen and recorded.', 'required': True},
            {'category': 'analysis', 'item': 'Stop rule written down before launch, including failure cases.', 'required': True},
            {'category': 'ops', 'item': 'Rollback plan if a variant breaks or deliverability drops.', 'required': False},
            {'category': 'ops', 'item': 'Test send to seed accounts across major clients.', 'required': False},
        ]}


# ---------------------------------------------------------------------------
# End-to-end workflow
# ---------------------------------------------------------------------------

class MarketingWorkflow(Workflow):
    """Extends the base stepper through the five marketing stages."""

    def __init__(self, backend=None, marketing=None):
        super().__init__(backend or FakeBackend())
        self.marketing = marketing or FakeMarketingBackend()
        self.experiment_params = dict(DEFAULT_EXPERIMENT)
        self.total_budget_usd = 1000.0

    def set_experiment_params(self, values):
        """User-owned dials for the experiment design; validated up front."""
        if not isinstance(values, dict) or set(values) != set(DEFAULT_EXPERIMENT):
            raise SchemaValidationError(
                'experiment params require: ' + ', '.join(DEFAULT_EXPERIMENT))
        cleaned = {}
        for key in DEFAULT_EXPERIMENT:
            value = values[key]
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise SchemaValidationError(f'experiment: {key} must be numeric')
            if key == 'daily_traffic':
                if not isinstance(value, int) or value <= 0:
                    raise SchemaValidationError('experiment: daily_traffic must be a positive integer')
            elif not 0 < value < 1:
                raise SchemaValidationError(f'experiment: {key} must be in (0,1)')
            cleaned[key] = value
        if cleaned['baseline_rate'] + cleaned['minimum_detectable_effect'] >= 1:
            raise SchemaValidationError('experiment: baseline + MDE must stay below 1')
        self.experiment_params = cleaned
        if 'experiment' in self.data:  # params changed: invalidate the stale design
            del self.data['experiment']
            for stage in ('budget', 'checklist'):
                self.data.pop(stage, None)
        return cleaned

    def set_budget(self, total_usd):
        if not isinstance(total_usd, (int, float)) or isinstance(total_usd, bool) \
                or not 0 <= total_usd <= 10_000_000:
            raise SchemaValidationError('budget: total_usd must be between 0 and 10,000,000')
        self.total_budget_usd = float(total_usd)
        if 'budget' in self.data:
            del self.data['budget']
            self.data.pop('checklist', None)
        return self.total_budget_usd

    def advance(self):
        if self.cancelled:
            raise BackendError('Cancelled. Resume before continuing.')
        if 'brief' not in self.data:
            raise SchemaValidationError('Complete the brief first')
        stage = next((s for s in STAGES[:-1] if s not in self.data), None)
        if stage is None:
            self.status = 'complete'
            return 'complete'
        self.status = 'running'
        try:
            brief = Brief(**self.data['brief'])
            if stage == 'hypothesis':
                result = self.backend.hypothesis(brief)
                self.data[stage] = self._validated(stage, result)
            elif stage == 'variants':
                result = self.backend.variants(brief, self.data['hypothesis'])
                self.data[stage] = self._validated(stage, result)
            elif stage == 'feedback':
                result = self.backend.feedback(brief, self.data['hypothesis'], self.data['variants'])
                self.data[stage] = self._validated(stage, result)
            elif stage == 'segments':
                result = self.marketing.segments(brief)
                self.data[stage] = validate_marketing(stage, result)
            elif stage == 'channels':
                result = self.marketing.channels(brief, self.data['segments'])
                self.data[stage] = validate_marketing(stage, result)
            elif stage == 'experiment':
                result = self.marketing.experiment(brief, dict(self.experiment_params))
                self.data[stage] = validate_marketing(stage, result)
            elif stage == 'budget':
                result = self.marketing.budget(brief, self.data['channels'],
                                              self.total_budget_usd, self.data['experiment'])
                self.data[stage] = validate_marketing(stage, result)
            elif stage == 'checklist':
                result = self.marketing.checklist(brief)
                self.data[stage] = validate_marketing(stage, result)
            self.status, self.error = 'ready', None
            return stage
        except Exception as exc:
            self.status, self.error = 'error', str(exc)
            if isinstance(exc, (SchemaValidationError, BackendError)):
                raise
            raise BackendError(f'{stage} backend error: {exc}') from exc

    def _validated(self, stage, result):
        from .schemas import validate
        return validate(stage, result)

    def export(self):
        if self.cancelled or any(s not in self.data for s in STAGES[:-1]):
            raise SchemaValidationError('Complete all steps before exporting')
        payload = {
            'schema_version': 2,
            'backend': {
                'name': f'{self.backend.name}+{self.marketing.name}',
                'version': f'{self.backend.version}/{self.marketing.version}',
            },
            'disclaimer': DISCLAIMER,
            'synthetic_label': SYNTHETIC,
            'workflow': self.data,
        }
        digest = hashlib.sha256(canonical(payload)).hexdigest()
        return canonical({'sha256': digest, 'payload': payload}) + b'\n'


# ---------------------------------------------------------------------------
# Human-readable report
# ---------------------------------------------------------------------------

def build_report(data, title='End-to-end marketing plan'):
    """Markdown report for humans; the JSON export stays the artifact of record."""
    brief = data['brief']
    lines = [
        f'# {title}',
        '',
        f'**Product:** {brief["product"]}  ',
        f'**Audience:** {brief["audience"]}  ',
        f'**Goal:** {brief["goal"]}',
        '',
        '> ' + DISCLAIMER,
        '',
        '## Hypothesis',
        data['hypothesis']['statement'],
        '',
        f'*Metric:* {data["hypothesis"]["metric"]}',
        '',
        '## Variants',
        f'- **A:** {data["variants"]["A"]["subject"]}',
        f'- **B:** {data["variants"]["B"]["subject"]}',
        '',
        '## Synthetic feedback',
    ]
    lines += [f'- {obs}' for obs in data['feedback']['observations']]
    lines += ['', f'## Segments ({SYNTHETIC})']
    lines += [f'- **{seg["name"]}** ({seg["share"]:.0%}): {seg["note"]}'
              for seg in data['segments']['segments']]
    lines += ['', '## Channel plan (planning assumptions)']
    lines += [f'- {entry["segment"]} -> **{entry["channel"]}**: {entry["rationale"]}'
              for entry in data['channels']['plan']]
    exp = data['experiment']
    lines += [
        '',
        '## Experiment design (real arithmetic, forecast outputs)',
        f'- Design: {exp["design"]}',
        f'- Baseline {exp["inputs"]["baseline_rate"]:.1%}, MDE '
        f'{exp["inputs"]["minimum_detectable_effect"]:.1%}, '
        f'alpha {exp["inputs"]["alpha"]}, power {exp["inputs"]["power"]}',
        f'- Sample: {exp["outputs"]["sample_per_arm"]:,} per arm '
        f'({exp["outputs"]["total_sample"]:,} total)',
        f'- Estimated duration: {exp["outputs"]["estimated_days"]} days '
        f'at {exp["inputs"]["daily_traffic"]:,} assignable users/day',
        '',
        '### Guardrails',
    ]
    lines += [f'- {g}' for g in exp['guardrails']]
    budget = data['budget']
    lines += ['', f'## Budget ({SYNTHETIC})', f'Total: ${budget["total_usd"]:,.2f}']
    lines += [f'- {entry["channel"]}: ${entry["amount_usd"]:,.2f} ({entry["share"]:.0%}) '
              f'- {entry["assumption"]}' for entry in budget['allocation']]
    lines += ['', '## Launch checklist']
    for item in data['checklist']['items']:
        mark = 'x' if item['required'] else ' '
        lines.append(f'- [{mark}] ({item["category"]}) {item["item"]}')
    lines += ['', '---', f'*All segment, channel and budget figures are {SYNTHETIC}.*']
    return '\n'.join(lines) + '\n'
