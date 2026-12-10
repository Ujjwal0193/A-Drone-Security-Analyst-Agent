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
        st.Page("views/about.py", title="Home / About", default=True),
        st.Page("views/scenarios.py", title="Scenario runner"),
        st.Page("views/ask.py", title="Ask the agent"),
    ]
).run()
