import tempfile
from pathlib import Path

import streamlit as st

from app import common
from core.index import Index
from core.rules import load_rules
from rules.compiler import MAX_OWNER_RULES, backtest, compile_rule, describe, to_json
from sim.run_scenario import SCENARIO_DIR, ingest

common.header("Rules")
st.markdown(
    "Every event is checked against these rules. **Security** rules watch objects; **safety** "
    "rules watch the drone, and they win: a security action that would keep a drone with a low "
    "battery in the air is replaced with *return to dock*."
)
st.dataframe(
    [
        {
            "rule": r.rule_id,
            "name": r.name,
            "kind": r.category,
            "objects": ", ".join(r.classes) or "-",
            "zones": ", ".join(r.zones) or "any",
            "severity": r.severity,
            "drone action": r.default_drone_action or "-",
            "human action": r.default_human_action or "-",
        }
        for r in load_rules()
    ],
    hide_index=True,
)
st.caption(
    "On the video day the library stairs (s8) are the restricted area. Night is 22:00 to 05:00."
)

st.subheader("Write your own rule")
st.markdown(
    "Type a rule in plain English. An AI model fills in a rule form; code checks every field "
    "against the known objects, places and actions, and shows the rule back to you before you "
    f"enable it. Owner rules can't be CRITICAL and last for this session only (at most "
    f"{MAX_OWNER_RULES})."
)
owner = st.session_state.setdefault("owner_rules", [])
text = st.text_input(
    "Rule", placeholder="Alert me when a bicycle is at the building entrance", max_chars=300
)
if st.button("Compile", disabled=not text.strip()):
    with st.spinner("Compiling..."):
        st.session_state["draft_rule"] = compile_rule(text, common.chain(), existing=len(owner))

result = st.session_state.get("draft_rule")
if result is not None:
    if result.rule is None:
        st.error(result.error)
    else:
        rule = result.rule
        st.success(f"**{rule.name}**: {result.plain}")
        with st.expander("Rule JSON"):
            st.code(to_json(rule), language="json")
        with common.day_index() as index:
            hits = backtest(rule, index)
        st.markdown(
            f"**Back-test:** on the video day this rule would have fired **{len(hits)}** "
            f"time{'s' if len(hits) != 1 else ''} (once per object and place)."
        )
        if hits:
            st.dataframe(hits[:20], hide_index=True)
        if st.button("Enable for this session"):
            owner.append(rule)
            st.session_state["draft_rule"] = None
            st.rerun()

if owner:
    st.markdown("**Your rules (this session)**")
    for r in owner:
        st.markdown(f"- `{r.rule_id}` {r.name}: {describe(r)}")
    pick = st.selectbox("Try them on a text scenario", common.scenario_names())
    if st.button("Run scenario with my rules"):
        db = Path(tempfile.mkdtemp(prefix="owner-")) / "s.db"
        ingest(SCENARIO_DIR / pick, db, extra_rules=owner)
        with Index(db) as index:
            fired = [a for a in index.query_alerts() if a.rule_id.startswith("OWNER_")]
        if fired:
            st.dataframe(
                [
                    {
                        "time": f"{a.ts:%H:%M:%S}",
                        "rule": a.rule_id,
                        "severity": a.severity,
                        "alert": a.message,
                        "drone": a.drone_action,
                    }
                    for a in fired
                ],
                hide_index=True,
            )
        else:
            st.info("Your rules didn't fire in this scenario.")
    if st.button("Remove my rules"):
        owner.clear()
        st.rerun()
