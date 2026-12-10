"""Build the committed answer cache: uv run python scripts/precompute.py [--interval 4]

Answers every starter question of every recording, writes the video-day summary, and triages
one alert per security incident of the video day (the monitor shows incidents). Uses the live
model chain from .env; without keys every entry is a template answer. The committed
data/property.db is never written: triage runs on a temporary copy.
"""

import argparse
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.providers import Chain, from_env  # noqa: E402
from agent.qa import Answer, ask  # noqa: E402
from agent.summaries import SummaryResult, video_summary  # noqa: E402
from agent.tools import Toolbox  # noqa: E402
from agent.triage import TriageResult, triage_alert  # noqa: E402
from app import cache, common  # noqa: E402
from core.index import Index  # noqa: E402
from sim.run_scenario import SCENARIO_DIR, ingest  # noqa: E402


def build(
    chain: Chain,
) -> tuple[dict[str, Answer], dict[str, SummaryResult], dict[str, list[TriageResult]]]:
    answers, summaries, triage = {}, {}, {}
    with tempfile.TemporaryDirectory(prefix="precompute-") as tmp:
        for recording, questions in common.STARTERS.items():
            db = Path(tmp) / f"{recording}.db"
            if recording == common.VIDEO_DAY:
                shutil.copy(common.DAY_DB, db)
            else:
                ingest(SCENARIO_DIR / recording, db)
            with Index(db) as index:
                toolbox = Toolbox(index)
                for question in questions:
                    reply = ask(question, chain, toolbox)
                    answers[cache.key(recording, question)] = reply
                    print(f"  {recording}: {question} -> {reply.mode}")
                if recording == common.VIDEO_DAY:
                    summaries[recording] = video_summary(chain, toolbox)
                    triage[recording] = _triage_incidents(chain, toolbox)
    return answers, summaries, triage


def _triage_incidents(chain: Chain, toolbox: Toolbox) -> list[TriageResult]:
    """One triage per security incident: its first alert."""
    done, results = set(), []
    for alert in toolbox.index.query_alerts():
        if toolbox.rules[alert.rule_id].category != "security" or alert.incident_id in done:
            continue
        done.add(alert.incident_id)
        results.append(triage_alert(alert, chain, toolbox))
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--interval", type=float, default=4.0, help="seconds between requests")
    args = parser.parse_args(argv)
    chain = from_env(cap=400, min_interval=args.interval)
    answers, summaries, triage = build(chain)
    cache.save(answers, summaries, triage)
    modes = Counter(a.mode for a in answers.values())
    triaged = Counter(t.mode for items in triage.values() for t in items)
    print(
        f"wrote {cache.CACHE.relative_to(ROOT)}: {len(answers)} answers "
        f"({modes['agent']} by the agent, {modes['template']} templates), "
        f"summary by {next(iter(summaries.values())).mode}, "
        f"triage {dict(triaged)}; chain status {chain.status}"
    )
    if chain.last_error:
        print(f"last model error: {chain.last_error}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
