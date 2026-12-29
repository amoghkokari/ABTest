"""Run with `streamlit run marketing_app.py`: end-to-end marketing pipeline.

Fake-only: no model calls, no network, no tracking. The complete journey:
brief -> hypothesis -> variants -> feedback -> segments -> channels ->
experiment design -> budget -> checklist -> export.
"""
import json

import streamlit as st

from abtest.marketing import (
    DEFAULT_EXPERIMENT,
    SYNTHETIC,
    MarketingWorkflow,
    build_report,
)
from abtest.schemas import BackendError, SchemaValidationError
from abtest.workflow import DISCLAIMER

st.set_page_config(page_title='End-to-end marketing planner', layout='centered')
st.title('Plan an experiment, from brief to launch checklist')
st.info('Local agent: not attached. Offline deterministic demo only; no model key needed.')
st.warning(DISCLAIMER)
st.caption('1 Brief | 2 Hypothesis | 3 Email ideas | 4 Feedback | 5 Segments | '
           '6 Channels | 7 Experiment design | 8 Budget | 9 Checklist | 10 Export')

if 'flow' not in st.session_state:
    st.session_state.flow = MarketingWorkflow()
flow = st.session_state.flow

STEPS = ('brief', 'hypothesis', 'variants', 'feedback', 'segments', 'channels',
         'experiment', 'budget', 'checklist')
progress = sum(k in flow.data for k in STEPS)
st.progress(progress / len(STEPS), text=f'{progress} of {len(STEPS)} steps complete')

with st.expander('1. Describe your idea', expanded=not progress):
    with st.form('brief'):
        product = st.text_input('What product or service are you describing?', max_chars=1000)
        audience = st.text_input('Who is it for?', max_chars=1000)
        goal = st.text_input('What should the reader do?', max_chars=1000)
        submitted = st.form_submit_button('Save brief and start over')
    if submitted:
        try:
            flow.set_brief({'product': product, 'audience': audience, 'goal': goal})
            st.rerun()
        except SchemaValidationError as exc:
            st.error(f'Please fix the brief: {exc}')

with st.expander('Experiment dials (real statistics)', expanded=False):
    c1, c2 = st.columns(2)
    baseline = c1.slider('Assumed baseline rate (variant A)', 0.01, 0.50, 0.10, 0.01)
    mde = c2.slider('Minimum detectable effect (absolute lift)', 0.01, 0.20, 0.02, 0.01)
    c3, c4 = st.columns(2)
    alpha = c3.select_slider('Significance level (alpha)', [0.01, 0.05, 0.10], value=0.05)
    power = c4.select_slider('Statistical power', [0.70, 0.80, 0.90, 0.95], value=0.80)
    daily = st.number_input('Assignable unique users per day (both arms)', 100, 1000000, 5000, 100)
    if st.button('Update experiment design'):
        try:
            flow.set_experiment_params({
                'baseline_rate': float(baseline),
                'minimum_detectable_effect': float(mde),
                'alpha': float(alpha),
                'power': float(power),
                'daily_traffic': int(daily),
            })
            st.rerun()
        except SchemaValidationError as exc:
            st.error(f'Invalid experiment parameters: {exc}')

with st.expander('Budget', expanded=False):
    total = st.number_input('Total campaign budget (USD)', 0.0, 1000000.0, 1000.0, 100.0)
    if st.button('Set budget'):
        try:
            flow.set_budget(float(total))
            st.rerun()
        except SchemaValidationError as exc:
            st.error(f'Invalid budget: {exc}')

HEADINGS = {
    'hypothesis': '2. Hypothesis',
    'variants': '3. Two email ideas',
    'feedback': '4. Synthetic feedback',
    'segments': '5. Audience segments',
    'channels': '6. Channel plan',
    'experiment': '7. Experiment design (real arithmetic)',
    'budget': '8. Budget allocation',
    'checklist': '9. Launch checklist',
}
for key, title in HEADINGS.items():
    if key in flow.data:
        st.subheader(title)
        if key == 'checklist':
            for item in flow.data[key]['items']:
                label = ('- [x] ' if item['required'] else '- [ ] ') + item['item']
                st.markdown(f'{label} _({item["category"]})_')
        else:
            st.json(flow.data[key], expanded=True)
        if key in ('segments', 'channels', 'budget'):
            st.caption(SYNTHETIC)

if flow.status == 'error':
    st.error(f'Could not continue: {flow.error}. Fix the brief or retry; no backend was substituted.')

if flow.cancelled:
    st.warning('Cancelled. Existing steps remain available. Resume to continue.')
    if st.button('Resume'):
        flow.resume()
        st.rerun()
elif progress and progress < len(STEPS):
    col1, col2 = st.columns(2)
    if col1.button('Create next step', type='primary'):
        try:
            with st.spinner('Creating the next offline step…'):
                flow.advance()
            st.rerun()
        except (SchemaValidationError, BackendError) as exc:
            st.error(f'Could not continue: {exc}. You can retry or change your brief.')
    if col2.button('Cancel before next step'):
        flow.cancel()
        st.rerun()

if progress == len(STEPS) and not flow.cancelled:
    st.subheader('10. Export')
    col3, col4 = st.columns(2)
    col3.download_button('Download reproducible JSON (v2)', flow.export(),
                        file_name='marketing-plan.json', mime='application/json')
    report = build_report(flow.data)
    col4.download_button('Download human-readable report (Markdown)', report,
                         file_name='marketing-plan.md', mime='text/markdown')
    with st.expander('Preview report'):
        st.markdown(report)

st.caption('No tracking is collected. Never enter sensitive customer data into this prototype.')
