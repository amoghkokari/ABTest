"""Run with `streamlit run offline_app.py`: fake-only, no model calls."""
import streamlit as st
from abtest.fake_backend import FakeBackend
from abtest.workflow import Workflow, DISCLAIMER
from abtest.schemas import BackendError, SchemaValidationError

st.set_page_config(page_title='Email experiment planner', layout='centered')
st.title('Plan two email ideas')
st.info('Local agent: not attached. Offline deterministic demo only; no Gemini key or model needed.')
st.warning(DISCLAIMER)
if 'flow' not in st.session_state:
    st.session_state.flow = Workflow(FakeBackend())
flow = st.session_state.flow
st.caption('1 Brief → 2 Hypothesis → 3 Email ideas → 4 Synthetic feedback → 5 Export')
progress = sum(k in flow.data for k in ('brief', 'hypothesis', 'variants', 'feedback'))
st.progress(progress / 4, text=f'{progress} of 4 preparation steps complete')
with st.expander('1. Describe your idea', expanded=not progress):
    with st.form('brief'):
        product = st.text_input('What product or service are you describing?', max_chars=1000)
        audience = st.text_input('Who is the email for?', max_chars=1000)
        goal = st.text_input('What should the reader do?', max_chars=1000)
        submitted = st.form_submit_button('Save brief and start over')
    if submitted:
        try:
            flow.set_brief({'product': product, 'audience': audience, 'goal': goal})
            st.rerun()
        except SchemaValidationError as exc:
            st.error(f'Please fix the brief: {exc}')
for title, key in [('2. Hypothesis', 'hypothesis'), ('3. Two email ideas', 'variants'), ('4. Synthetic feedback', 'feedback')]:
    if key in flow.data:
        st.subheader(title)
        st.json(flow.data[key], expanded=True)
if flow.status == 'error':
    st.error(f'Could not continue: {flow.error}. Fix the brief or retry; no backend was substituted.')
if flow.cancelled:
    st.warning('Cancelled. Existing steps remain available. Resume to continue.')
    if st.button('Resume'):
        flow.resume()
        st.rerun()
elif progress and progress < 4:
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
if progress == 4 and not flow.cancelled:
    st.subheader('5. Export your planning report')
    st.download_button('Download reproducible JSON report', flow.export(), file_name='email-plan.json', mime='application/json')
st.caption('No tracking is collected. Never enter sensitive customer data into this prototype.')
