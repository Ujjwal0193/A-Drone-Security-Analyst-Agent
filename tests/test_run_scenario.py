import subprocess
import sys
from pathlib import Path

from core.index import Index
from sim.run_scenario import SCENARIO_DIR, ingest

ROOT = Path(__file__).resolve().parents[1]


def test_ingest_fills_the_index(tmp_path):
    db = tmp_path / "n.db"
    counts = ingest(SCENARIO_DIR / "normal_day", db)
    with Index(db) as ix:
        frames = ix.query_frames()
        assert len(frames) == counts["frames"] > 0
        assert counts["detections"] > 0
        assert ix.search("truck")
        assert {f["source"] for f in frames} == {"text"}
        assert all(f["camera_zone"] and f["telemetry_ref"] for f in frames)
        assert all(f["battery"] is not None and not f["telemetry_stale"] for f in frames)


def test_ingest_twice_does_not_duplicate(tmp_path):
    db = tmp_path / "n.db"
    first = ingest(SCENARIO_DIR / "normal_day", db)
    assert ingest(SCENARIO_DIR / "normal_day", db) == first
    with Index(db) as ix:
        assert len(ix.query_frames()) == first["frames"]


def test_dropout_frames_are_marked_stale(tmp_path):
    db = tmp_path / "d.db"
    ingest(SCENARIO_DIR / "telemetry_dropout", db)
    with Index(db) as ix:
        stale = [f for f in ix.query_frames() if f["telemetry_stale"]]
    assert stale
    assert {f["telemetry_ref"] for f in stale} == {"2026-12-10T12:00:19"}


def test_cli(tmp_path):
    db = tmp_path / "c.db"
    run = subprocess.run(
        [sys.executable, "-m", "sim.run_scenario", "night_intrusion", "--db", str(db)],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert run.returncode == 0, run.stderr
    assert "frames" in run.stdout and db.exists()


def test_cli_unknown_scenario(tmp_path):
    run = subprocess.run(
        [sys.executable, "-m", "sim.run_scenario", "nope", "--db", str(tmp_path / "x.db")],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert run.returncode == 2 and "unknown scenario" in run.stderr
    assert not (tmp_path / "x.db").exists()
