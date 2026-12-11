"""Streamlit entrypoint: uv run streamlit run app/Home.py"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

st.set_page_config(page_title="Drone Security Analyst", layout="wide")
# compact, professional spacing on every page
st.markdown(
    """<style>
    .block-container {padding-top: 3.4rem; padding-bottom: 1.5rem; max-width: 1400px;}
    h1 {font-size: 1.75rem !important; padding: 0 0 .2rem 0 !important;}
    h2 {font-size: 1.3rem !important; padding: .9rem 0 .15rem 0 !important;}
    h3 {font-size: 1.15rem !important; padding: .8rem 0 .15rem 0 !important;}
    [data-testid="stVerticalBlock"] {gap: .55rem;}
    [data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] li {margin-bottom: .2rem;}
    [data-testid="stSidebarNav"] {padding-top: .5rem;}
    [data-testid="stMetricValue"] {font-size: 1.4rem;}
    </style>""",
    unsafe_allow_html=True,
)
st.navigation(
    [
        st.Page("views/start.py", title="Start here", icon=":material/waving_hand:", default=True),
        st.Page("views/monitor.py", title="Live monitor", icon=":material/sensors:"),
        st.Page("views/timeline.py", title="Timeline and search", icon=":material/search:"),
        st.Page("views/ask.py", title="Ask the agent", icon=":material/chat:"),
        st.Page("views/scenarios.py", title="Scenario runner", icon=":material/science:"),
        st.Page("views/rule_book.py", title="Rules", url_path="rules", icon=":material/rule:"),
        st.Page("views/about.py", title="About and evaluation", icon=":material/info:"),
    ]
).run()
