# End-to-end marketing pipeline (issue #1, stage 2)

This extension carries ABTest from "plan two email ideas" to a complete,
honest marketing pipeline: audience segments, channel plan, a real
statistical experiment design, budget allocation, a launch checklist, and a
reproducible export. It stays on the project's founding rules:

- **offline and deterministic**: no model calls, no network, no API keys
- **honest**: synthetic scaffolds are labeled `SYNTHETIC — NOT CUSTOMER
  EVIDENCE` everywhere; the only real arithmetic is clearly separated
- **explicit failure**: backend errors and schema violations are raised,
  never sanitized, never substituted with another backend
- **stdlib only**: `math`, `statistics.NormalDist`, `hashlib`, `json`,
  `dataclasses`

## Pipeline

```
brief -> hypothesis -> variants -> feedback        (base workflow, unchanged)
      -> segments                                 deterministic, SYNTHETIC
      -> channels                                 planning assumptions
      -> experiment                               REAL statistics
      -> budget                                   deterministic, SYNTHETIC
      -> checklist                                consent/tracking/analysis
      -> export                                   canonical JSON, sha256, v2
```

### What each new stage produces

**segments.** One of three deterministic presets chosen by a stable hash of
the audience text (so the same brief always yields the same plan). Shares are
validated to sum to 1. All notes say "assumed".

**channels.** One owned-channel entry per segment plus two cheap probes
(social organic, search). Every rationale ends in "planning assumption".

**experiment.** The one stage with real math: sample size per arm for a
two-sided two-proportion z-test from `NormalDist().inv_cdf`:

n = ( z_(1-alpha/2) * sqrt(2 * p_bar * (1 - p_bar))
    + z_power * sqrt(p1(1-p1) + p2(1-p2)) )^2 / (p2 - p1)^2

With defaults (baseline 10%, MDE 2% absolute, alpha 0.05, power 0.80) this
gives 3,841 per arm, 7,682 total. Duration is total/daily_traffic rounded up
to whole weeks (never under 7 days). The stage also carries five guardrails
(A/A test, one primary metric, frozen sample size, segment balance, novelty
effect). Parameters are user-settable and validated; changing them
invalidates the stale experiment design and everything downstream.

**budget.** Deterministic split across the channels present in the channel
plan (email 40, search 30, social-paid 20, social-organic 10, renormalized).
Amounts are validated to sum to the total. Assumptions say "replace with real
quotes".

**checklist.** Eight items in four categories; the validator requires
consent, tracking and analysis items to be present. Consent comes first: no
plan ships without a lawful basis and a working unsubscribe.

**export.** Canonical JSON (sorted keys, minimal separators), sha256 digest
of the payload, `schema_version: 2`. The base workflow's schema v1 export is
untouched (verified by test). `build_report()` additionally renders a
human-readable Markdown plan with the disclaimer inline.

## Files

```
abtest/marketing.py        FakeMarketingBackend, validate_marketing,
                           MarketingWorkflow, build_report  (all new)
marketing_app.py           Streamlit end-to-end stepper (new; offline_app.py
                           still works unchanged)
tests/test_marketing.py    29 tests (new)
docs/marketing.md          this file
```

## Run it

```
python3 tests/test_marketing.py      # 29 tests, no dependencies
streamlit run marketing_app.py       # the full 10-step UI
```

Or headless:

```python
from abtest.marketing import MarketingWorkflow, build_report
flow = MarketingWorkflow()
flow.set_brief({'product': 'a bookmarking tool for teams',
                'audience': 'busy readers who save lots of links',
                'goal': 'start a free trial'})
while flow.advance() != 'complete':
    pass
open('plan.json', 'wb').write(flow.export())
open('plan.md', 'w').write(build_report(flow.data))
```

## Test evidence

```
$ python3 tests/test_marketing.py
Ran 29 tests ... OK
```

Coverage highlights:
- sample-size formula re-derived independently and matched exactly; monotonic
  in MDE and power
- shares sum to 1 (segments), amounts sum to total (budget)
- export digest recomputed independently and matched; schema v2; base export
  still v1
- cancel/resume semantics preserved from the base workflow
- backend `fail_at` raises `BackendError`; `invalid_at` output is rejected,
  not sanitized
- changing experiment params or budget invalidates exactly the downstream
  stages
- every synthetic stage carries the label; the experiment stage does not
  (it is real arithmetic)

## Where this sits in the roadmap (issue #1)

- "local/no-Gemini-key path": fully preserved; nothing here needs a key.
- "validation": every stage boundary is schema-validated, including failure
  paths.
- "analytics": the honest version: experiment design and power analysis, not
  fake dashboards. Real measurement still requires a randomized experiment
  with consenting users; the export is the plan, not evidence.

## Honest limitations

- Segment presets, channel rationales and budget weights are invented
  planning scaffolds. They exist to make the pipeline shape real, not to be
  believed.
- The z-test approximation assumes independent users and a binary metric;
  it ignores cluster effects, multiple comparisons andstraggler/late-open
  effects. For real experiments, preregister the design.
- No real customer data ever enters or leaves this tool.
