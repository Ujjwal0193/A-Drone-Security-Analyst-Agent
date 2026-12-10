"""A scenario pasted by a visitor (plan §6.7): `HH:MM[:SS] description` lines, checked and capped.

An optional first line `zone: <camera zone>` says where the drone's camera points (default
main_gate). Telemetry is generated for one flight around the frames, so the pasted scenario runs
through the same pipeline as the built-in ones.
"""

import json
import re
from datetime import date, datetime, time, timedelta
from pathlib import Path

from core.rules import load_rules
from core.schemas import TextFrame
from core.zones import load_property_map
from sim.telemetry_gen import Window, generate_telemetry

MAX_LINES = 200
MAX_CHARS = 20_000
MAX_DESC = 200
MAX_SPAN = timedelta(hours=2)
DAY = date(2026, 12, 10)
EXAMPLE = "23:58 person at main gate"
_LINE = re.compile(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?(?:\s+(.*))?$")
_ZONE = re.compile(r"^zone:\s*(\S*)\s*$", re.IGNORECASE)


class PasteError(ValueError):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def parse(text: str, day: date = DAY) -> tuple[list[TextFrame], str]:
    """Frames and the camera zone, or PasteError listing every problem found."""
    if len(text) > MAX_CHARS:
        raise PasteError([f"too long (at most {MAX_CHARS} characters)"])
    lines = [(n, line.strip()) for n, line in enumerate(text.splitlines(), start=1)]
    lines = [(n, line) for n, line in lines if line]
    zones = load_property_map()["zones"]
    zone = "main_gate"
    if lines and (found := _ZONE.match(lines[0][1])):
        n, _ = lines.pop(0)
        zone = found.group(1).lower()
        if zone not in zones:
            raise PasteError([f"line {n}: unknown zone '{zone}' (use one of: {', '.join(zones)})"])
    if not lines:
        raise PasteError([f"nothing to run: add lines like '{EXAMPLE}'"])
    if len(lines) > MAX_LINES:
        raise PasteError([f"too many lines (at most {MAX_LINES})"])

    problems, frames = [], []
    current, previous, rolled = day, None, False
    for n, line in lines:
        match = _LINE.match(line)
        if not match:
            problems.append(f"line {n}: no time at the start (expected HH:MM)")
            continue
        hours, minutes, seconds, desc = match.groups()
        try:
            clock = time(int(hours), int(minutes), int(seconds or 0))
        except ValueError:
            problems.append(f"line {n}: {line.split()[0]} is not a time of day")
            continue
        desc = (desc or "").strip()
        if not desc:
            problems.append(f"line {n}: no description after the time")
            continue
        if len(desc) > MAX_DESC:
            problems.append(f"line {n}: description longer than {MAX_DESC} characters")
            continue
        if previous is not None and clock < previous:
            # past midnight: once, from the evening into the early morning
            if rolled or previous < time(18) or clock >= time(6):
                token = line.split()[0]
                problems.append(
                    f"line {n}: {token} is earlier than the line before "
                    "(lines must be in time order)"
                )
                continue
            current += timedelta(days=1)
            rolled = True
        previous = clock
        frames.append(
            TextFrame(frame_id=len(frames) + 1, ts=datetime.combine(current, clock), desc=desc)
        )
    if problems:
        raise PasteError(problems)
    if (span := frames[-1].ts - frames[0].ts) > MAX_SPAN:
        raise PasteError([f"the scenario spans {span}; keep it within 2 hours"])
    return frames, zone


def gaps(frames: list[TextFrame]) -> list[str]:
    """Stretches with no frame for longer than the feed timeout: they raise FEED_LOST."""
    limit = _feed_gap_s()
    return [
        f"{a.ts:%H:%M:%S} to {b.ts:%H:%M:%S}: {(b.ts - a.ts).total_seconds():.0f} s without a frame"
        for a, b in zip(frames, frames[1:], strict=False)
        if (b.ts - a.ts).total_seconds() >= limit
    ]


def _feed_gap_s() -> float:
    return next(r.params["gap_s"] for r in load_rules() if r.rule_id == "FEED_LOST")


def write_folder(frames: list[TextFrame], zone: str, folder: Path) -> None:
    """Write the files sim.run_scenario.ingest reads: frames, telemetry and expected alerts."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "frames.jsonl").write_text("".join(f.model_dump_json() + "\n" for f in frames))
    # the window is the hover: the drone launches before it and arrives as the first frame comes
    window = Window(frames[0].ts, frames[-1].ts, zone)
    packets = generate_telemetry([window])
    (folder / "telemetry.jsonl").write_text("".join(p.model_dump_json() + "\n" for p in packets))
    (folder / "expected.json").write_text(json.dumps({"alerts": []}))
