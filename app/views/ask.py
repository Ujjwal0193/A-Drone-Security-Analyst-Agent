import json

import streamlit as st

from agent.qa import Answer, ask
from agent.tools import Toolbox
from app import common
from core.index import Index

MAX_QUESTION = 300


def show(reply: Answer) -> None:
    st.markdown(common.plain(reply.answer))
    if reply.citations:
        st.markdown(
            "Evidence: " + ", ".join(f"frame {c.frame_id} ({c.ts[11:19]})" for c in reply.citations)
        )
    if reply.mode == "agent":
        st.caption(f"Agent answer from {reply.provider}")
    else:
        st.caption("Template answer: a keyword search, no language model.")
    with st.expander(f"Tool calls ({len(reply.tool_calls)})"):
        if not reply.tool_calls:
            st.write("No tool calls were made by a model.")
        for call in reply.tool_calls:
            st.code(f"{call['name']}({json.dumps(call['args'])})", language="python")


common.header("Ask the agent")
names = common.scenario_names()
recording = st.selectbox(
    "Recording",
    names,
    index=names.index("night_intrusion"),
    key="recording",
)
history = st.session_state.setdefault("history", {}).setdefault(recording, [])

clicked = None
for i, (column, starter) in enumerate(
    zip(st.columns(len(common.STARTERS)), common.STARTERS, strict=True)
):
    if column.button(starter, key=f"starter_{i}"):
        clicked = starter
question = st.chat_input("Ask about this recording", max_chars=MAX_QUESTION) or clicked

for asked, reply in history:
    with st.chat_message("user"):
        st.markdown(common.plain(asked))
    with st.chat_message("assistant"):
        show(reply)

if question:
    with st.chat_message("user"):
        st.markdown(common.plain(question))
    with st.chat_message("assistant"):
        with st.spinner("Looking through the recording..."):
            # a new connection per request: SQLite objects stay on one thread
            with Index(common.scenario_db(recording)) as index:
                reply = ask(question, common.chain(), Toolbox(index))
        show(reply)
    history.append((question, reply))
    if common.chain().status == "degraded":
        st.warning("Degraded mode: the language model did not answer.")
