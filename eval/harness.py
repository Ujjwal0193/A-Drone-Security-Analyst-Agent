"""Eval harness (plan §7.3): alerts, triage, actions, Q&A grounding, rule compiler, latency.

    uv run python -m eval.harness            # live LLM calls (cached in data/cache/llm.json)
    uv run python -m eval.harness --no-llm   # rules-only parts; LLM parts are marked skipped

Writes eval/results/metrics.json and eval/results/metrics.md. Ground truth: expected.json from
the generator's spec, the property DB, and eval/*.jsonl, never an LLM.
"""

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

from core import safety
from core.index import Index
from sim.generator import OUT as GENERATED
from sim.generator import Spec, build, validate
from sim.run_scenario import compare_alerts, ingest, load_scenario

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / "eval"
RESULTS = EVAL / "results"
DAY_DB = ROOT / "data" / "property.db"
RULE_FIELDS = ("classes", "zones", "start", "end", "days", "min_dwell_s")
EVERY_DAY = list(range(7))


def _jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _scenarios() -> list[Path]:
    return sorted(p for p in GENERATED.iterdir() if (p / "spec.json").exists())


def _counts(problems: list[str], n_expected: int) -> tuple[int, int, int]:
    fn = sum(p.startswith("missing") for p in problems)
    fp = sum(p.startswith("unexpected") for p in problems)
    return n_expected - fn, fp, fn


def _pr(tp: int, fp: int, fn: int) -> dict:
    return {
        "precision": round(tp / (tp + fp), 3) if tp + fp else 1.0,
        "recall": round(tp / (tp + fn), 3) if tp + fn else 1.0,
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def _base_text_problems(folder: Path) -> list[str]:
    """Same spec with the base descriptions: tells parser misses from rule misses."""
    data = json.loads((folder / "spec.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        from sim.generator import Fact, Incident

        incidents = [Incident(**{**i, "fact": Fact(**i["fact"])}) for i in data["incidents"]]
        spec = Spec(
            **{k: data[k] for k in ("name", "seed", "battery_drop", "dropout", "drift")},
            incidents=incidents,
            expected=data["expected"],
        )
        build(spec, [[i.fact.base] for i in incidents], Path(tmp) / "s")
        db = Path(tmp) / "s.db"
        ingest(Path(tmp) / "s", db)
        with Index(db) as index:
            return compare_alerts(load_scenario(Path(tmp) / "s")[2].alerts, index.query_alerts())


def classify(problem: str, base_problems: list[str]) -> str:
    if problem in base_problems:
        return "rule"  # fails with the plain description too
    return "re-ID" if "REPEAT_VEHICLE" in problem else "parser"


def alerts_section(workdir: Path) -> tuple[dict, list[dict], dict[str, Path]]:
    tp = fp = fn = 0
    failures, dbs, per = [], {}, {}
    started = time.perf_counter()
    frames = 0
    for folder in _scenarios():
        _, _, expected = load_scenario(folder)
        db = workdir / f"{folder.name}.db"
        counts = ingest(folder, db)
        frames += counts["frames"]
        dbs[folder.name] = db
        with Index(db) as index:
            problems = compare_alerts(expected.alerts, index.query_alerts())
        t, f, n = _counts(problems, len(expected.alerts))
        tp, fp, fn = tp + t, fp + f, fn + n
        per[folder.name] = {"expected": len(expected.alerts), "problems": problems}
        if problems:
            base = _base_text_problems(folder)
            failures += [
                {"scenario": folder.name, "problem": p, "cause": classify(p, base)}
                for p in problems
            ]
    elapsed = time.perf_counter() - started
    section = _pr(tp, fp, fn) | {
        "scenarios": len(per),
        "per_scenario": per,
        "ms_per_frame": round(1000 * elapsed / max(frames, 1), 2),
    }
    return section, failures, dbs


def triage_section(dbs: dict[str, Path], chain) -> tuple[dict, dict, list[dict]]:
    """Every rule alert of the suite goes through agent triage; then the same P/R and actions."""
    from agent.tools import Toolbox
    from agent.triage import triage_alert

    tp = fp = fn = 0
    times, guards_used, appropriate, judged, failures = [], 0, 0, 0, []
    actions_changed = 0
    by_mode = {"agent": 0, "template": 0}
    for name, db in dbs.items():
        expected = load_scenario(GENERATED / name)[2].alerts
        blocking = {a.rule_id for a in expected} & set(safety.BLOCKING)
        triaged = []
        with Index(db) as index:
            for alert in index.query_alerts():
                started = time.perf_counter()
                result = triage_alert(alert, chain, Toolbox(index))
                times.append(time.perf_counter() - started)
                by_mode[result.mode] += 1
                guards_used += bool(result.guards)
                triaged.append(result.alert)
                if alert.rule_id in safety.BLOCKING or alert.rule_id == "TELEMETRY_LOST":
                    continue
                judged += 1
                action = result.alert.drone_action
                ok = safety.is_valid_drone_action(action) and (
                    not blocking or safety.leading_verb(action) == "RETURN_TO_DOCK"
                )
                appropriate += ok
                if not ok:
                    failures.append(
                        {
                            "scenario": name,
                            "problem": f"action {action} for {alert.rule_id}",
                            "cause": "LLM",
                        }
                    )
        # triage owns severity; its drone-action choice is judged above, not here
        problems = compare_alerts(
            [a.model_copy(update={"drone_action": None}) for a in expected],
            [a.model_copy(update={"drone_action": None}) for a in triaged],
        )
        wanted = {(a.rule_id, a.ts): a.drone_action for a in expected}
        actions_changed += sum(
            (a.rule_id, a.ts) in wanted
            and safety.leading_verb(a.drone_action) != wanted[(a.rule_id, a.ts)]
            for a in triaged
        )
        t, f, n = _counts(problems, len(expected))
        tp, fp, fn = tp + t, fp + f, fn + n
        failures += [
            {"scenario": name, "problem": f"after triage (rule, severity, time): {p}", "cause": "LLM"} for p in problems
        ]
    with_triage = _pr(tp, fp, fn) | {"by_mode": by_mode, "drone_action_changed": actions_changed}
    actions = {
        "appropriate_rate": round(appropriate / judged, 3) if judged else None,
        "judged": judged,
        "code_guard_changed_decision": guards_used,
        "mean_triage_s": round(sum(times) / len(times), 2) if times else None,
    }
    return with_triage, actions, failures


def qa_section(chain) -> tuple[dict, list[dict]]:
    from agent.qa import ask
    from agent.tools import Toolbox

    items = _jsonl(EVAL / "qa_set.jsonl")
    right = absent_ok = n_absent = 0
    times, rows, failures = [], [], []
    with Index(DAY_DB) as index:
        for item in items:
            started = time.perf_counter()
            answer = ask(item["q"], chain, Toolbox(index))
            times.append(time.perf_counter() - started)
            if item.get("absent"):
                n_absent += 1
                ok = answer.no_evidence
                absent_ok += ok
            else:
                text = answer.answer.lower()
                ok = not answer.no_evidence and any(k.lower() in text for k in item["any"])
                ok = ok and bool(answer.citations)
                right += ok
            rows.append(
                {
                    "q": item["q"],
                    "ok": ok,
                    "mode": answer.mode,
                    "no_evidence": answer.no_evidence,
                    "answer": answer.answer[:300],
                }
            )
            if not ok:
                failures.append(
                    {
                        "scenario": "video day",
                        "problem": f"Q&A: {item['q']}",
                        "cause": "LLM" if answer.mode == "agent" else "template",
                    }
                )
    n_present = len(items) - n_absent
    return {
        "accuracy": round(right / n_present, 3) if n_present else None,
        "no_evidence_rate_absent": round(absent_ok / n_absent, 3) if n_absent else None,
        "n": len(items),
        "mean_answer_s": round(sum(times) / len(times), 2),
        "rows": rows,
    }, failures


def _rule_fields(draft: dict) -> dict:
    got = {k: draft.get(k) for k in RULE_FIELDS}
    got["classes"], got["zones"] = sorted(got["classes"] or []), sorted(got["zones"] or [])
    if got["days"] is not None and sorted(got["days"]) == EVERY_DAY:
        got["days"] = None
    if got["min_dwell_s"] is not None:
        got["min_dwell_s"] = float(got["min_dwell_s"])
    return got


def compiler_section(chain) -> tuple[dict, list[dict]]:
    from rules.compiler import compile_rule

    items = _jsonl(EVAL / "rule_set.jsonl")
    right, times, rows, failures = 0, [], [], []
    for item in items:
        started = time.perf_counter()
        result = compile_rule(item["text"], chain)
        for _ in range(3):  # every provider benched by rate limits: wait out the cooldown
            if result.rule is not None or not result.error.startswith("No AI model"):
                break
            time.sleep(65)
            started = time.perf_counter()
            result = compile_rule(item["text"], chain)
        times.append(time.perf_counter() - started)
        if item["want"] is None:
            ok, got = result.rule is None, None
        elif result.rule is None:
            ok, got = False, result.error
        else:
            got = _rule_fields(result.draft)
            ok = got == _rule_fields(item["want"])
        right += ok
        rows.append({"text": item["text"], "ok": ok, "got": got, "plain": result.plain})
        if not ok:
            failures.append(
                {
                    "scenario": "rule set",
                    "problem": f"rule: {item['text']} -> {got}",
                    "cause": "LLM",
                }
            )
    return {
        "accuracy": round(right / len(items), 3),
        "n": len(items),
        "mean_compile_s": round(sum(times) / len(times), 2),
        "rows": rows,
    }, failures


def generation_section() -> dict:
    folders = _scenarios()
    invalid = {f.name: validate(f) for f in folders}
    log_path = GENERATED / "generation_log.json"
    log = json.loads(log_path.read_text()) if log_path.exists() else {}
    return {
        "scenarios": len(folders),
        "valid": sum(not v for v in invalid.values()),
        "invalid": {k: v for k, v in invalid.items() if v},
        "paraphrases_rejected": sum(r.get("rejected", 0) for r in log.values()),
        "fell_back_to_base_text": sum(r.get("fallback", 0) for r in log.values()),
        "providers": sorted({r.get("provider") for r in log.values() if r.get("provider")}),
    }


def markdown(m: dict) -> str:
    def cell(v):
        return "skipped" if v is None else v

    a, t, q, c, act = (
        m["alerts_rules_only"],
        m["alerts_with_triage"],
        m["qa"],
        m["compiler"],
        m["actions"],
    )
    lines = [
        "| Metric | Value | Target |",
        "|---|---|---|",
        f"| Generated scenarios valid | {m['generation']['valid']}/{m['generation']['scenarios']} | all |",
        f"| Alert precision, rules only | {a['precision']} ({a['tp']} TP, {a['fp']} FP) | ≥ 0.90 |",
        f"| Alert recall, rules only | {a['recall']} ({a['fn']} FN) | ≥ 0.90 |",
        f"| Alert precision / recall, rules + triage | {cell(t.get('precision'))} / {cell(t.get('recall'))} | — |",
        f"| Triage changed the drone action | {cell(t.get('drone_action_changed'))} alerts | — |",
        f"| Action appropriateness (security alerts) | {cell(act.get('appropriate_rate'))} | — |",
        f"| Code guard changed the agent's decision | {cell(act.get('code_guard_changed_decision'))} | — |",
        f"| Q&A accuracy (present objects) | {cell(q.get('accuracy'))} | — |",
        f'| "No evidence" rate, absent objects | {cell(q.get("no_evidence_rate_absent"))} | ≥ 0.80 |',
        f"| Rule-compiler accuracy | {cell(c.get('accuracy'))} ({c.get('n', 0)} rules) | ≥ 0.80 |",
        f"| Rule engine latency | {a['ms_per_frame']} ms/frame | — |",
        f"| Mean triage / answer / compile time | {cell(act.get('mean_triage_s'))} s / {cell(q.get('mean_answer_s'))} s / {cell(c.get('mean_compile_s'))} s | — |",
        f"| LLM requests (live, this run) | {m['requests']['live']} | — |",
    ]
    if m["failures"]:
        lines += ["", "| Scenario | Miss | Cause |", "|---|---|---|"]
        lines += [f"| {f['scenario']} | {f['problem']} | {f['cause']} |" for f in m["failures"]]
    return "\n".join(lines) + "\n"


def run(use_llm: bool = True) -> dict:
    from agent.providers import from_env

    chain = from_env(cap=400, min_interval=1.0) if use_llm else None
    with tempfile.TemporaryDirectory() as tmp:
        alerts, failures, dbs = alerts_section(Path(tmp))
        triage, actions, qa, compiler = {}, {}, {}, {}
        if chain is not None:
            triage, actions, more = triage_section(dbs, chain)
            failures += more
            qa, more = qa_section(chain)
            failures += more
            compiler, more = compiler_section(chain)
            failures += more
    metrics = {
        "generation": generation_section(),
        "alerts_rules_only": alerts,
        "alerts_with_triage": triage,
        "actions": actions,
        "qa": qa,
        "compiler": compiler,
        "requests": {"live": chain.requests if chain else 0, "cap": chain.cap if chain else 0},
        "failures": failures,
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "metrics.json").write_text(json.dumps(metrics, indent=2, default=str) + "\n")
    (RESULTS / "metrics.md").write_text(markdown(metrics))
    return metrics


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-llm", action="store_true")
    args = parser.parse_args(argv)
    metrics = run(use_llm=not args.no_llm)
    print(markdown(metrics))
    return 0


if __name__ == "__main__":
    sys.exit(main())
