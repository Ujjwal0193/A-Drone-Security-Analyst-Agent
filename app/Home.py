"""Streamlit entrypoint: uv run streamlit run app/Home.py"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

st.set_page_config(page_title="Drone Security Analyst", layout="wide")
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
