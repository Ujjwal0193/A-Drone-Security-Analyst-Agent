"""Session acceptance checks: uv run python scripts/check.py s1"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.index import Index  # noqa: E402
from sim.run_scenario import SCENARIO_DIR, ingest, load_scenario  # noqa: E402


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


CHECKS = {"s1": s1}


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
