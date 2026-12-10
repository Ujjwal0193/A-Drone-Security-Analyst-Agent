"""Session acceptance checks: uv run python scripts/check.py s2"""

import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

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


CHECKS = {"s1": s1, "s2": s2}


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
