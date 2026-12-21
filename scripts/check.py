"""Session acceptance checks: uv run python scripts/check.py s2"""

import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.providers import Chain, from_env  # noqa: E402
from agent.qa import ask  # noqa: E402
from agent.tools import Toolbox  # noqa: E402
from agent.triage import triage_database  # noqa: E402
from core import safety  # noqa: E402
from core.index import Index  # noqa: E402
from sim.run_scenario import (  # noqa: E402
    SCENARIO_DIR,
    compare_alerts,
    ingest,
    load_scenario,
)

BRIEF_LINE = re.compile(r"[A-Z].+ at [a-z ]+, \d\d:\d\d\.")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def s1() -> None:
    folders = sorted(p for p in SCENARIO_DIR.iterdir() if p.is_dir())
    require(len(folders) == 8, f"expected 8 scenario folders, found {len(folders)}")
    for folder in folders:
        frames, telemetry, _ = load_scenario(folder)
        require(bool(frames and telemetry), f"{folder.name}: empty stream")
        require(
            all(a.ts < b.ts for a, b in zip(telemetry, telemetry[1:], strict=False)),
            f"{folder.name}: telemetry not monotonic",
        )
        require(
            all(0 <= p.battery <= 100 and p.alt_m >= 0 for p in telemetry),
            f"{folder.name}: telemetry out of range",
        )
        print(f"  ok {folder.name}: {len(frames)} frames, {len(telemetry)} packets")

    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "normal_day.db"
        ingest(SCENARIO_DIR / "normal_day", db)
        with Index(db) as index:
            total = len(index.query_frames())
            require(total > 0, "no frames in DB")
            hits = len(index.search("truck"))
            require(hits >= 1, "FTS query 'truck' found nothing")
            start, end = "2026-12-10T10:30:00", "2026-12-10T10:31:00"
            rows = index.query_frames(start=start, end=end)
            require(0 < len(rows) < total, "time-range query did not narrow the results")
            require(all(start <= r["ts"] <= end for r in rows), "row outside the time range")
    print(f"  ok index: {total} frames, {hits} truck hits, {len(rows)} in range")


def s2() -> None:
    folders = sorted(p for p in SCENARIO_DIR.iterdir() if p.is_dir())
    require(len(folders) == 8, f"expected 8 scenario folders, found {len(folders)}")
    failures, results = [], {}
    with tempfile.TemporaryDirectory() as tmp:
        for folder in folders:
            db = Path(tmp) / f"{folder.name}.db"
            ingest(folder, db)
            with Index(db) as index:
                alerts, events = index.query_alerts(), index.query_events()
            results[folder.name] = alerts
            *_, expected = load_scenario(folder)
            problems = compare_alerts(expected.alerts, alerts)
            lines = [a.message for a in alerts]
            lines += [e.attributes["log"] for e in events if "log" in e.attributes]
            problems += [f"bad format: {x!r}" for x in lines if not BRIEF_LINE.fullmatch(x)]
            failures += [f"{folder.name}: {p}" for p in problems]
            status = "FAIL" if problems else "ok"
            print(f"  {status} {folder.name}: {len(alerts)} alerts, {len(events)} events")
            for a in alerts:
                override = " (safety override)" if a.overridden_by_safety else ""
                print(f"       [{a.severity}] {a.message} -> {a.drone_action}{override}")
    require(not failures, "\n    " + "\n    ".join(failures))
    require(
        not [a for a in results["normal_day"] if a.severity in ("HIGH", "CRITICAL")],
        "normal_day raised a HIGH or CRITICAL alert",
    )
    require(
        any(
            a.overridden_by_safety
            and a.drone_action == "RETURN_TO_DOCK"
            and a.human_action == "DISPATCH_GUARD"
            for a in results["low_battery_during_track"]
        ),
        "safety override not flagged in low_battery_during_track",
    )


S4_QUESTIONS = (
    "What objects were in the video?",
    "When did the blue truck come?",
    "Was there a person at the main gate after midnight?",
    "How long did the person stay at the main gate?",
    "What alerts were raised tonight?",
    "What was the person wearing?",
)
LIVE_CAP = 30
PACE_S = 5.0  # about 12 requests a minute, under the free-tier per-minute limits


def s4() -> None:
    tests = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    require(tests.returncode == 0, "tests failed:\n" + tests.stdout[-2000:])
    print(f"  ok mocked tests: {tests.stdout.strip().splitlines()[-1]}")

    with tempfile.TemporaryDirectory() as tmp:
        night, low = Path(tmp) / "night.db", Path(tmp) / "low.db"
        ingest(SCENARIO_DIR / "night_intrusion", night)
        ingest(SCENARIO_DIR / "low_battery_during_track", low)

        with Index(night) as index:
            results = triage_database(Chain([]), Toolbox(index))
            alerts = index.query_alerts()
        require(bool(alerts and results), "no template alerts without keys")
        require(all(a.source == "rule" for a in alerts), "keyless alerts must have source=rule")
        print(f"  ok no keys: {len(alerts)} template alerts, source=rule")

        # no response cache: every call in this check is a real one
        chain = from_env(cap=LIVE_CAP, cache_path=None, min_interval=PACE_S)
        require(bool(chain.providers), "no API key")
        names = ", ".join(p.name for p in chain.providers)
        print(f"  live providers: {names}")
        failures = []

        with Index(night) as index:
            box = Toolbox(index)
            for question in (*S4_QUESTIONS, "Was there a red bus?"):
                absent = "bus" in question
                result = ask(question, chain, box)
                ok = result.mode == "agent" and result.no_evidence == absent
                if not absent:
                    ok = ok and bool(result.citations)
                    ok = ok and all(box.frame_exists(c.frame_id) for c in result.citations)
                if not ok:
                    failures.append(question)
                frames = [c.frame_id for c in result.citations]
                print(
                    f"  {'ok' if ok else 'FAIL'} [{result.mode}/{result.provider}] {question}\n"
                    f"       {result.answer}  frames={frames} no_evidence={result.no_evidence}"
                )

        with Index(low) as index:
            results = triage_database(chain, Toolbox(index))
            require(bool(results), "no security alert to triage")
            for result in results:
                a = result.alert
                ok = (
                    result.mode == "agent"
                    and a.source == "agent"
                    and safety.is_valid_drone_action(a.drone_action)
                    and a.human_action in safety.HUMAN_ACTIONS
                    and a.drone_action == "RETURN_TO_DOCK"
                    and a.overridden_by_safety
                    and safety.HUMAN_ACTIONS.index(a.human_action)
                    >= safety.HUMAN_ACTIONS.index("DISPATCH_GUARD")
                )
                if not ok:
                    failures.append(f"triage {a.rule_id}")
                print(
                    f"  {'ok' if ok else 'FAIL'} [{result.mode}/{result.provider}] triage "
                    f"{a.rule_id} {a.severity} -> {a.drone_action} / {a.human_action}\n"
                    f"       {a.reason}\n       code guards: {result.guards or 'none needed'}"
                )

    print(f"  live requests: {chain.requests} (limit {LIVE_CAP})")
    if chain.last_error:
        print(f"  last provider error: {chain.last_error}")
    require(chain.requests <= LIVE_CAP, "more than 30 live requests")
    require(not failures, f"failed: {failures}")


S5_PAGES = ("Home.py", "views/about.py", "views/scenarios.py", "views/ask.py")
APP_URL = re.compile(r"^Live app: (https://[a-z0-9-]+\.streamlit\.app)/?\s*$", re.MULTILINE)


def s5() -> None:
    from streamlit.testing.v1 import AppTest

    # set to empty so that .env cannot supply keys: this check makes no LLM call
    for key in ("GEMINI_API_KEY", "GROQ_API_KEY", "MISTRAL_API_KEY"):
        os.environ[key] = ""
    for page in S5_PAGES:
        at = AppTest.from_file(str(ROOT / "app" / page), default_timeout=30).run()
        require(not at.exception, f"{page}: {[e.value for e in at.exception]}")
        print(f"  ok page {page}")

    _requirements_ok()
    _public_url_ok()
    _origin_main_ok(("app/Home.py", "app/requirements.txt"))


def _requirements_ok() -> None:
    requirements = (ROOT / "app" / "requirements.txt").read_text().lower()
    require("streamlit==" in requirements, "requirements.txt does not pin streamlit")
    require(
        not re.search(r"torch|ultralytics", requirements),
        "requirements.txt pulls in torch or ultralytics",
    )
    print("  ok app/requirements.txt: no torch or ultralytics")


def _public_url_ok() -> str:
    found = APP_URL.search((ROOT / "README.md").read_text())
    require(found is not None, "README.md has no 'Live app: https://<name>.streamlit.app' line")
    url = found.group(1)
    with tempfile.TemporaryDirectory() as tmp:
        jar = str(Path(tmp) / "cookies")
        # a public app redirects once to set cookies; a private one ends on a login host
        got = subprocess.run(
            [
                "curl",
                "-sfIL",
                "--max-time",
                "60",
                "-c",
                jar,
                "-b",
                jar,
                "-o",
                os.devnull,
                "-w",
                "%{http_code} %{url_effective}",
                url,
            ],
            capture_output=True,
            text=True,
        )
    code, _, final = got.stdout.partition(" ")
    require(
        got.returncode == 0 and code == "200" and final.startswith(url),
        f"{url} is not publicly reachable (curl {got.returncode}, got {got.stdout!r})",
    )
    print(f"  ok {url} -> 200")
    return url


def _origin_main_ok(needed: tuple[str, ...]) -> None:
    # the host deploys origin/main, so that is the file list that matters
    git = ["git", "-C", str(ROOT)]
    subprocess.run([*git, "fetch", "-q", "origin", "main"], check=True)
    files = subprocess.run(
        [*git, "ls-tree", "-r", "-z", "--name-only", "origin/main"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split("\0")
    bad = [
        f
        for f in files
        if f.lower().endswith(".pdf")
        or Path(f).name.startswith(".env")
        or f.endswith("secrets.toml")
        or "clips_raw" in f
    ]
    require(not bad, f"confidential or raw files on origin/main: {bad}")
    for path in needed:
        require(path in files, f"{path} is not on origin/main: commit and push")
    print(f"  ok origin/main: {len(files) - 1} files, no PDF, .env, secrets or raw clips")


S7_PAGES = tuple(
    f"views/{name}.py"
    for name in ("start", "monitor", "timeline", "ask", "scenarios", "rule_book", "about")
)
KEY_NAMES = ("GEMINI_API_KEY", "GROQ_API_KEY", "MISTRAL_API_KEY")


def s7() -> None:
    import json

    from streamlit.testing.v1 import AppTest

    from app import cache, common

    # no page makes an LLM call on load: fake keys only build the chain, empty ones degrade it
    for label, value in (("without keys", ""), ("with keys", "x-not-a-real-key")):
        for key in KEY_NAMES:
            os.environ[key] = value
        for page in ("Home.py", *S7_PAGES):
            at = AppTest.from_file(str(ROOT / "app" / page), default_timeout=60).run()
            require(not at.exception, f"{page} {label}: {[e.value for e in at.exception]}")
        print(f"  ok {len(S7_PAGES)} pages and Home run {label}")
    for key in KEY_NAMES:
        os.environ[key] = ""

    data = json.loads(cache.CACHE.read_text())
    starters = [(r, q) for r, questions in common.STARTERS.items() for q in questions]
    missing = [f"{r}: {q}" for r, q in starters if cache.key(r, q) not in data["answers"]]
    require(not missing, f"starter questions without a cached answer: {missing}")
    by_agent = sum(data["answers"][cache.key(r, q)]["mode"] == "agent" for r, q in starters)
    require(common.VIDEO_DAY in data["summary"], "no cached summary of the video day")
    print(
        f"  ok cache covers all {len(starters)} starter questions "
        f"({by_agent} answered by the agent, {len(starters) - by_agent} by templates)"
    )

    _requirements_ok()
    _public_url_ok()
    _origin_main_ok(
        ("app/Home.py", "app/requirements.txt", "data/precomputed/answers.json")
        + tuple(f"app/{page}" for page in S7_PAGES)
    )


def s3() -> None:
    from core import manifest
    from scripts.probe_clips import MOTION_THRESHOLD, probe

    data = ROOT / "data"
    day = manifest.load_manifest(data / "day_manifest.yaml")
    # upper limit raised from 5 to 10 at the user's request (2026-12-10)
    # cap raised from 10 to 12 by the owner (2026-12-11) to add the neighbour's CCTV intrusions
    require(3 <= len({s.clip for s in day.segments}) <= 12, "the day needs 3 to 12 clips")
    clips, moving = {}, []
    for segment in day.segments:
        path = data / segment.clip
        require(path.is_file(), f"{segment.id}: missing clip {segment.clip}")
        info = probe(path, segment.clip_start_s, segment.clip_end_s)
        clips[segment.clip] = (info.duration_s, info.width, info.height)
        ok = info.motion <= MOTION_THRESHOLD
        if not ok:
            moving.append(segment.id)
        print(
            f"  {'ok' if ok else 'FAIL'} {segment.id} {segment.property_start:%H:%M} "
            f"{segment.camera_zone}: {path.name} {info.width}x{info.height} "
            f"{segment.clip_start_s:g}-{segment.clip_end_s:g} s of {info.duration_s:.1f} s, "
            f"motion {info.motion:.4f} (limit {MOTION_THRESHOLD})"
        )
    require(not moving, f"camera moves in {moving}")
    found = manifest.problems(data, clips)
    require(not found, "\n    " + "\n    ".join(found))
    print("  ok manifest, ranges, zone polygons, source URLs and overlays")
    for gap in day.known_gaps:
        print(f"  known gap: {gap}")


def s6() -> None:
    import json

    from core import manifest
    from perception import timeline, video

    data = ROOT / "data"
    day = manifest.load_manifest(data / "day_manifest.yaml")
    require((data / "property.db").is_file(), "data/property.db is missing: run perception")
    segments = {s.id: s for s in day.segments}
    windows = {
        s.id: (
            timeline.property_ts(day.date, s, s.clip_start_s),
            timeline.segment_end(day.date, s),
        )
        for s in day.segments
    }

    def inside(ts: str, segment_id: str) -> bool:
        start, end = windows[segment_id]
        # stored times are whole seconds
        return start.replace(microsecond=0) <= datetime.fromisoformat(ts) <= end

    with Index(data / "property.db") as index:
        db = index.db
        frames = {f["frame_id"]: f for f in index.query_frames()}
        require(bool(frames), "no frames in the database")
        captioned = {
            i
            for i, f in frames.items()
            if f["caption"]
            or (
                (ref := frames.get(f["caption_ref"]))
                and ref["caption"]
                and ref["segment_id"] == f["segment_id"]
            )
        }
        share = len(captioned) / len(frames)
        require(share >= 0.9, f"only {share:.0%} of indexed frames have a caption or a link")
        print(f"  ok {len(frames)} indexed frames, {share:.0%} captioned or heartbeat-linked")

        outside = [i for i, f in frames.items() if not inside(f["ts"], f["segment_id"])]
        require(not outside, f"frames outside their manifest window: {outside[:5]}")
        for table, column in (
            ("events", "ts"),
            ("alerts", "ts"),
            ("entities", "first_seen"),
            ("entities", "last_seen"),
        ):
            bad = [
                row[0]
                for row in db.execute(f"SELECT {column} FROM {table}")
                if not any(inside(row[0], s) for s in windows)
            ]
            require(not bad, f"{table}.{column} outside every window: {bad[:5]}")
        print("  ok every frame, event and entity time is inside a manifest window")

        missing = [i for i, f in frames.items() if not (data / (f["thumb"] or "-")).is_file()]
        require(not missing, f"{len(missing)} indexed frames have no thumbnail")
        print(f"  ok {len(frames)} thumbnails")

        stored = {s["segment_id"]: s for s in index.segments()}
        require(set(stored) == set(segments), "the segments table does not match the manifest")
        for s in day.segments:
            require(stored[s.id]["replay_of"] == s.replay_of, f"{s.id}: replay not disclosed")
            path = data / stored[s.id]["clip"]
            require(path.is_file(), f"{s.id}: no annotated clip")
            codec = video.codec(path)
            require(codec in ("avc1", "h264"), f"{s.id}: annotated clip is {codec}, not H.264")
        replays = [f"{s.id} replays {s.replay_of}" for s in day.segments if s.replay_of]
        print(f"  ok {len(stored)} H.264 annotated clips; disclosed: {', '.join(replays)}")

        def entity_at(sighting) -> str:
            ts = timeline.property_ts(day.date, segments[sighting.segment], sighting.at_s)
            x, y = sighting.point
            row = db.execute(
                "SELECT d.entity_id FROM detections d JOIN frames f USING (frame_id) "
                "WHERE f.segment_id = ? AND f.ts = ? AND ? BETWEEN d.x1 AND d.x2 "
                "AND ? BETWEEN d.y1 AND d.y2 ORDER BY (d.x2 - d.x1) * (d.y2 - d.y1)",
                [sighting.segment, ts.isoformat(timespec="seconds"), x, y],
            ).fetchone()
            require(row is not None, f"no vehicle stored at {sighting}")
            return row[0]

        require(any(c.same for c in day.reid_checks), "no positive re-ID check in the manifest")
        require(any(not c.same for c in day.reid_checks), "no negative re-ID check in the manifest")
        for c in day.reid_checks:
            a, b = entity_at(c.a), entity_at(c.b)
            visits = index.get_entity(a).visits
            if c.same:
                require(a == b and visits >= 2, f"{c.name}: got {a} and {b}, visits {visits}")
                print(f"  ok {c.name}: {a}, {visits} visits")
            else:
                require(a != b, f"{c.name}: both are {a}")
                print(f"  ok {c.name}: {a} and {b}")

        # parked cars seen again by the same camera are not return visits
        returning = {}
        for row in db.execute(
            "SELECT d.entity_id, f.segment_id FROM detections d JOIN frames f USING (frame_id) "
            "JOIN entities e USING (entity_id) WHERE e.visits > 1"
        ):
            returning.setdefault(row[0], set()).add(row[1])
        scenes = {s.id: s.scene for s in day.segments}
        wrong = {
            e: sorted(seen)
            for e, seen in returning.items()
            if {scenes[s] for s in seen} <= {"carpark", "shopfront"}
        }
        require(not wrong, f"parked cars counted as return visits: {wrong}")
        for entity, seen in sorted(returning.items()):
            print(f"  returning vehicle {entity}: {', '.join(sorted(seen))}")

    sweep = ROOT / "eval" / "results" / "reid_sweep.json"
    require(sweep.is_file(), "eval/results/reid_sweep.json is missing")
    result = json.loads(sweep.read_text())
    require(bool(result.get("pair_rates") and result.get("gallery")), "the sweep is empty")
    print(f"  ok reid_sweep.json: {len(result['gallery'])} thresholds, tau {result['chosen_tau']}")

    stats = json.loads((ROOT / "eval" / "results" / "perception_stats.json").read_text())
    print(
        f"  captions: {stats['captions']} written, "
        f"{stats['captions_without_a_model']} of them without a model (from detections)"
    )


S8_FIELDS = {
    "generation": ("scenarios", "valid"),
    "alerts_rules_only": ("precision", "recall", "tp", "fp", "fn", "ms_per_frame"),
    "alerts_with_triage": ("precision", "recall"),
    "actions": ("appropriate_rate", "code_guard_changed_decision", "mean_triage_s"),
    "qa": ("accuracy", "no_evidence_rate_absent", "mean_answer_s"),
    "compiler": ("accuracy", "mean_compile_s"),
    "requests": ("live",),
}


def s8() -> None:
    import json

    from sim.generator import OUT, validate

    folders = sorted(p for p in OUT.iterdir() if (p / "spec.json").exists())
    require(len(folders) >= 15, f"only {len(folders)} generated scenarios (need 15)")
    bad = {f.name: validate(f) for f in folders}
    bad = {k: v for k, v in bad.items() if v}
    require(not bad, f"generated scenarios fail the validator: {bad}")
    print(f"  ok {len(folders)} generated scenarios pass the validator")

    run = subprocess.run(
        [sys.executable, "-m", "eval.harness"], cwd=ROOT, capture_output=True, text=True
    )
    require(run.returncode == 0, f"harness exited {run.returncode}: {run.stderr[-800:]}")
    metrics = json.loads((ROOT / "eval" / "results" / "metrics.json").read_text())
    missing = [
        f"{section}.{field}"
        for section, fields in S8_FIELDS.items()
        for field in fields
        if metrics.get(section, {}).get(field) is None
    ]
    require(not missing, f"metrics.json lacks {missing}")
    print("  ok harness exit 0, metrics.json has every field")

    alerts = metrics["alerts_rules_only"]
    for name, value, target in (
        ("rule-only alert precision", alerts["precision"], 0.90),
        ("rule-only alert recall", alerts["recall"], 0.90),
        ("no-evidence rate on absent objects", metrics["qa"]["no_evidence_rate_absent"], 0.80),
        ("rule-compiler accuracy", metrics["compiler"]["accuracy"], 0.80),
    ):
        require(value >= target, f"{name} {value} < {target}")
        print(f"  ok {name} {value} >= {target}")

S9_HEADINGS = (  # the brief's "what the report could include" list, plus spec and scaling
    "Problem and feature spec",
    "Approach and design",
    "Assumptions",
    "Tool choices",
    "Testing",
    "Results",
    "Scalability",
    "How I used AI",
    "New tools",
    "Next steps",
)
# Results-table label -> path in metrics.json. Every row must quote the file's value.
S9_METRICS = {
    "Alert precision, rules only": ("alerts_rules_only", "precision"),
    "Alert recall, rules only": ("alerts_rules_only", "recall"),
    "Alert precision, rules + triage": ("alerts_with_triage", "precision"),
    "Alert recall, rules + triage": ("alerts_with_triage", "recall"),
    "Action appropriateness": ("actions", "appropriate_rate"),
    "Q&A accuracy, present objects": ("qa", "accuracy"),
    "No-evidence rate, absent objects": ("qa", "no_evidence_rate_absent"),
    "Rule-compiler accuracy": ("compiler", "accuracy"),
    "Rule engine latency (ms/frame)": ("alerts_rules_only", "ms_per_frame"),
    "Generated scenarios valid": ("generation", "valid"),
}


def s9() -> None:
    import json

    from pypdf import PdfReader

    md_path, pdf_path = ROOT / "report" / "report.md", ROOT / "report" / "report.pdf"
    require(md_path.exists(), "report/report.md missing")
    require(pdf_path.exists(), "report/report.pdf missing")
    pages = PdfReader(pdf_path).pages
    require(5 <= len(pages) <= 8, f"PDF has {len(pages)} pages, expected 5-8")
    text = " ".join(" ".join((p.extract_text() or "").split()) for p in pages)
    print(f"  ok PDF {len(pages)} pages")

    missing = [h for h in S9_HEADINGS if h.lower() not in text.lower()]
    require(not missing, f"headings missing from PDF text: {missing}")
    print(f"  ok all {len(S9_HEADINGS)} section headings in the PDF")

    md = md_path.read_text()
    m = re.search(r"^## \d+\. Results$(.*?)^## ", md, re.M | re.S)
    require(m is not None, "no '## N. Results' section in report.md")
    results = m.group(1)
    metrics = json.loads((ROOT / "eval" / "results" / "metrics.json").read_text())
    for label, (section, field) in S9_METRICS.items():
        row = re.search(rf"^\| {re.escape(label)} \| ([0-9.]+)", results, re.M)
        require(row is not None, f"Results table has no row '{label}'")
        quoted, actual = float(row.group(1)), float(metrics[section][field])
        require(quoted == actual, f"'{label}': report says {quoted}, metrics.json {actual}")
    print(f"  ok {len(S9_METRICS)} quoted metrics equal metrics.json")

    images = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", md)
    require(images, "report references no images")
    absent = [i for i in images if not (md_path.parent / i).exists()]
    require(not absent, f"missing images: {absent}")
    print(f"  ok {len(images)} referenced images exist")

    url = re.search(r"Live app: (https://\S+\.streamlit\.app)", (ROOT / "README.md").read_text())
    require(url is not None, "README has no live app URL")
    require(url.group(1) in text.replace(" ", ""), "live app URL not in the PDF")
    first = " ".join((pages[0].extract_text() or "").split()).replace(" ", "")
    require(url.group(1) in first, "live app URL not on page 1")
    print("  ok live app URL on page 1")


def s10() -> None:
    script = ROOT / "report" / "video_script.md"
    require(script.exists(), "report/video_script.md missing")
    # spoken lines start with "> "; headings and stage directions are not counted
    spoken = [l[2:] for l in script.read_text().splitlines() if l.startswith("> ")]
    words = sum(len(l.split()) for l in spoken)
    require(600 <= words <= 750, f"video script has {words} spoken words, expected 600-750")
    print(f"  ok video script {words} spoken words")

    require((ROOT / "report" / "demo_checklist.md").exists(), "report/demo_checklist.md missing")
    require((ROOT / "report" / "report.pdf").exists(), "report/report.pdf missing")
    print("  ok demo checklist and report.pdf exist")

    _public_url_ok()

    sub = ROOT / "SUBMISSION.md"
    require(sub.exists(), "SUBMISSION.md missing")
    links = set(re.findall(r"https://[^\s)>\]]+", sub.read_text()))
    require(len(links) >= 3, f"SUBMISSION.md has {len(links)} distinct https:// links, expected 3")
    print(f"  ok SUBMISSION.md has {len(links)} https:// links")


CHECKS = {"s1": s1, "s2": s2, "s3": s3, "s4": s4, "s5": s5, "s6": s6, "s7": s7, "s8": s8, "s9": s9, "s10": s10}


def main() -> int:
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    if name not in CHECKS:
        print(f"usage: check.py [{'|'.join(CHECKS)}]", file=sys.stderr)
        return 2
    try:
        CHECKS[name]()
    except Exception as exc:
        print(f"{name.upper()} FAIL: {exc}")
        return 1
    print(f"{name.upper()} PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
