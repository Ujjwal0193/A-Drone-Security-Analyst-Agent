import json

import streamlit as st

from agent.qa import Answer, ask
from agent.tools import Toolbox
from app import cache, common
from core.index import Index

MAX_QUESTION = 300


def show(reply: Answer, cached: bool = False) -> None:
    st.markdown(common.plain(reply.answer))
    if reply.citations:
        st.markdown(
            "Evidence: "
            + ", ".join(
                f"frame {c.frame_id}" + (f" ({c.ts[11:19]})" if c.ts else "")
                for c in reply.citations
            )
        )
    if cached:
        writer = f"the agent ({reply.provider})" if reply.mode == "agent" else "a template"
        st.caption(f"Instant answer from the cache, written by {writer} when this build was made.")
    elif reply.mode == "agent":
        st.caption(f"Agent answer from {reply.provider}")
    else:
        st.caption("Template answer: a keyword search, no language model.")
    with st.expander(f"Tool calls ({len(reply.tool_calls)})"):
        if not reply.tool_calls:
            st.write("No tool calls were made by a model.")
        for call in reply.tool_calls:
            st.code(f"{call['name']}({json.dumps(call['args'])})", language="python")


common.header("Ask the agent")
recording = st.selectbox(
    "Recording", list(common.RECORDINGS), format_func=common.RECORDINGS.get, key="recording"
)
history = st.session_state.setdefault("history", {}).setdefault(recording, [])

if (day := cache.summary(recording)) is not None:
    with st.expander("Summary of this recording", expanded=not history):
        st.markdown(common.plain(day.text))

st.caption(
    "Try one of these, or type your own question below. Follow-ups such as "
    "\"what colour was it?\" work: the agent sees your last two questions."
)
clicked = None
for i, starter in enumerate(common.STARTERS[recording]):
    if st.button(starter, key=f"starter_{i}", width="stretch"):
        clicked = starter
question = st.chat_input("Ask about this recording", max_chars=MAX_QUESTION) or clicked

for asked, reply, was_cached in history:
    with st.chat_message("user"):
        st.markdown(common.plain(asked))
    with st.chat_message("assistant"):
        show(reply, was_cached)

if question:
    with st.chat_message("user"):
        st.markdown(common.plain(question))
    with st.chat_message("assistant"):
        reply = cache.cached_answer(recording, question)
        was_cached = reply is not None
        if reply is None:
            with st.spinner("Looking through the recording..."):
                # a new connection per request: SQLite objects stay on one thread
                with Index(common.recording_db(recording)) as index:
                    earlier = [(asked, said.answer) for asked, said, _ in history]
                    reply = ask(question, common.chain(), Toolbox(index), earlier=earlier)
        show(reply, was_cached)
    history.append((question, reply, was_cached))
    if not was_cached and common.chain().status == "degraded":
        st.warning("Degraded mode: the language model did not answer.")
