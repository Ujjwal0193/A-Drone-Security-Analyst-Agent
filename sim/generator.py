"""Generated scenario suite (plan §2.4): code picks the incidents, the LLM only rewords them.

    uv run python -m sim.generator            # 15 scenarios into sim/generated/
    uv run python -m sim.generator --offline  # no LLM: base descriptions only

Ground truth (expected.json) comes from the incident spec, computed here from the rule semantics
in plan §5.9; it never comes from the LLM and never from running the engine. The LLM writes a few
paraphrases of each incident's base description. `validate` rejects any paraphrase that drops or
changes a key fact (class, colour, make, zone) and any file whose expected alerts drifted from
the spec. A rejected batch is regenerated once; what still fails falls back to the base text.
"""

import argparse
import json
import random
import re
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from pydantic import BaseModel

from agent.prompts import extract_json
from agent.providers import NoProvider
from core.aliases import CLASS_ALIASES, COLOURS, MAKES, ZONE_ALIASES, normalise_text
from core.schemas import Expected, ExpectedAlert, TextFrame
from sim.build_scenarios import FRAME_EVERY_S
from sim.telemetry_gen import BatteryDrop, Dropout, GeofenceDrift, Window, generate_telemetry

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "sim" / "generated"
DATE = "2026-12-10"  # a Thursday
VARIANTS = 4
LEAD_S = 20  # the drone is on station this long before the object appears
SUITE_SIZE = 15

# What the property looks like to the generator: only zones the drone can fly to.
DAY_ZONES = ("driveway", "garage", "parking", "building_entrance", "main_gate")
PEOPLE = (
    ("man", "red", "hoodie"),
    ("woman", "white", "jacket"),
    ("man", "black", "jacket"),
    ("person", "green", "shirt"),
    ("woman", "yellow", "raincoat"),
    ("man", "grey", "sweater"),
)
VEHICLES = (
    ("truck", "blue", "ford", "Ford F150 pickup"),
    ("car", "silver", "toyota", "Toyota sedan"),
    ("car", "red", "honda", "Honda hatchback"),
    ("car", "white", "tata", "Tata SUV"),
    ("truck", "black", "mahindra", "Mahindra pickup"),
)
PLACE_WORDS = {zone: alias for alias, zone in reversed(ZONE_ALIASES)}  # shortest alias wins
PLACE_WORDS |= {
    "building_entrance": "building entrance",
    "main_gate": "main gate",
    "restricted_area": "restricted area",
    "parking": "parking lot",
}


@dataclass
class Fact:
    """The key facts a description must keep."""

    cls: str
    zone: str
    colour: str | None = None
    make: str | None = None
    base: str = ""


@dataclass
class Incident:
    kind: str
    start: str  # ISO
    fact: Fact
    dwell_s: int = 40  # seconds the object stays in view
    note: str = ""


@dataclass
class Spec:
    name: str
    seed: int
    incidents: list[Incident]
    battery_drop: tuple[str, float] | None = None
    dropout: tuple[str, str] | None = None
    drift: tuple[str, str] | None = None
    expected: list[dict] = field(default_factory=list)


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def _night(ts: datetime) -> bool:
    return ts.hour >= 22 or ts.hour < 5


def expected_for(spec: Spec) -> list[dict]:
    """Ground truth from the spec alone (plan §5.9 semantics, thresholds inclusive)."""
    out = []

    def add(rule, severity, ts, action):
        out.append({"rule_id": rule, "severity": severity, "ts": _iso(ts), "drone_action": action})

    battery_low_at = datetime.fromisoformat(spec.battery_drop[0]) if spec.battery_drop else None
    for inc in spec.incidents:
        t0, f = datetime.fromisoformat(inc.start), inc.fact
        low = battery_low_at is not None and battery_low_at <= t0
        if inc.kind == "repeat_vehicle":  # third visit of the same vehicle, same day
            add("REPEAT_VEHICLE", "MED", t0, "CONTINUE_PATROL")
            continue
        if f.cls == "animal":
            continue
        if f.zone == "restricted_area":
            add("RESTRICTED_ZONE", "HIGH", t0, "RETURN_TO_DOCK" if low else "TRACK")
        if f.cls == "person":
            hold = "RETURN_TO_DOCK" if low else "HOLD_OVER"
            if _night(t0):
                add("NIGHT_PERSON", "HIGH", t0, hold)
                if inc.dwell_s >= 60:
                    add("LOITER", "HIGH", t0 + timedelta(seconds=60), hold)
            elif inc.dwell_s >= 120:
                add("LOITER", "MED", t0 + timedelta(seconds=120), hold)
    if spec.battery_drop:
        add("LOW_BATTERY", "HIGH", battery_low_at, "RETURN_TO_DOCK")
    if spec.dropout:
        add(
            "TELEMETRY_LOST",
            "HIGH",
            datetime.fromisoformat(spec.dropout[0]) + timedelta(seconds=4),
            None,
        )
    if spec.drift:
        add("GEOFENCE", "HIGH", datetime.fromisoformat(spec.drift[0]), "RETURN_TO_DOCK")
    return sorted(out, key=lambda a: a["ts"])


# ---- picking incidents ----------------------------------------------------------------------


def _person(rng: random.Random, zone: str) -> Fact:
    word, colour, garment = rng.choice(PEOPLE)
    verb = rng.choice(("standing", "waiting", "walking slowly"))
    return Fact(
        "person",
        zone,
        colour,
        None,
        f"{word} in a {colour} {garment} {verb} at the {PLACE_WORDS[zone]}",
    )


def _vehicle(rng: random.Random, zone: str, pick=None) -> Fact:
    cls, colour, make, name = pick or rng.choice(VEHICLES)
    return Fact(cls, zone, colour, make, f"{colour} {name} at the {PLACE_WORDS[zone]}")


def _at(clock: str) -> str:
    return f"{DATE}T{clock}"


def _clock(rng: random.Random, night: bool) -> str:
    hour = rng.choice((22, 23)) if night else rng.randint(8, 20)
    return f"{hour:02d}:{rng.choice((0, 15, 30, 45)):02d}:00"


TEMPLATES = (
    "day_loiter",
    "loiter_edge",
    "night_person",
    "night_edge",
    "restricted",
    "repeat_vehicle",
    "similar_vehicles",
    "low_battery_track",
    "dropout",
    "geofence",
    "benign_day",
    "animal_restricted",
    "night_loiter",
    "bicycle_restricted",
    "busy_day",
)


def make_spec(index: int) -> Spec:
    """Scenario `index` uses template index % 15 with seeded parameters."""
    kind = TEMPLATES[index % len(TEMPLATES)]
    rng = random.Random(1000 + index)
    name = f"gen_{index + 1:02d}_{kind}"
    spec = Spec(name, 1000 + index, [])
    inc = spec.incidents
    zone = rng.choice(DAY_ZONES[:4])
    if kind == "day_loiter":
        inc.append(
            Incident(
                "person", _at(_clock(rng, False)), _person(rng, zone), rng.choice((128, 160, 200))
            )
        )
        inc.append(Incident("vehicle", _at("21:00:00"), _vehicle(rng, "parking"), 40, "noise"))
    elif kind == "loiter_edge":  # 116 s: no alert; 120 s: alert
        inc.append(Incident("person", _at("13:00:00"), _person(rng, zone), 116, "just under"))
        inc.append(Incident("person", _at("14:00:00"), _person(rng, "garage"), 120, "exactly at"))
    elif kind == "night_person":
        inc.append(Incident("person", _at(_clock(rng, True)), _person(rng, zone), 32))
    elif kind == "night_edge":  # 21:59 is day, 22:00 is night
        inc.append(Incident("person", _at("21:59:00"), _person(rng, zone), 40, "one minute early"))
        inc.append(
            Incident(
                "person", "2026-12-11T22:00:00", _person(rng, "driveway"), 40, "first night second"
            )
        )
    elif kind == "restricted":
        inc.append(Incident("person", _at(_clock(rng, False)), _person(rng, "restricted_area"), 48))
    elif kind in ("repeat_vehicle", "similar_vehicles"):
        car = rng.choice(VEHICLES)
        for n, clock in enumerate(("08:00:00", "11:00:00", "15:00:00")):
            inc.append(
                Incident(
                    "repeat_vehicle" if n == 2 else "vehicle",
                    _at(clock),
                    _vehicle(rng, "main_gate", car),
                    32,
                )
            )
        if kind == "similar_vehicles":  # same model, other colour: must not count as a visit
            other = next(v for v in VEHICLES if v[0] == car[0] and v[1] != car[1])
            twin = (car[0], other[1], car[2], car[3])
            inc.insert(
                2,
                Incident(
                    "vehicle", _at("13:00:00"), _vehicle(rng, "main_gate", twin), 32, "look-alike"
                ),
            )
    elif kind == "low_battery_track":
        start = _at("15:00:20")
        inc.append(Incident("person", start, _person(rng, "restricted_area"), 36))
        spec.battery_drop = (_at("15:00:08"), 18.0)
    elif kind == "dropout":
        inc.append(Incident("vehicle", _at("12:00:00"), _vehicle(rng, "parking"), 60))
        spec.dropout = (_at("12:00:20"), _at("12:00:40"))
    elif kind == "geofence":
        inc.append(Incident("vehicle", _at("16:00:04"), _vehicle(rng, "parking"), 20, "noise"))
        spec.drift = (_at("16:00:20"), _at("16:00:40"))
    elif kind == "benign_day":
        inc.append(Incident("vehicle", _at("09:30:00"), _vehicle(rng, "parking"), 60))
        inc.append(Incident("person", _at("10:30:00"), _person(rng, zone), 60))
        inc.append(
            Incident(
                "animal",
                _at("17:00:00"),
                Fact("animal", "garage", None, None, "stray dog sniffing around the garage"),
                20,
            )
        )
    elif kind == "animal_restricted":
        inc.append(
            Incident(
                "animal",
                _at("11:00:00"),
                Fact(
                    "animal",
                    "restricted_area",
                    None,
                    None,
                    "brown dog wandering in the restricted area",
                ),
                40,
            )
        )
    elif kind == "night_loiter":
        inc.append(Incident("person", _at(_clock(rng, True)), _person(rng, zone), 88))
    elif kind == "bicycle_restricted":
        inc.append(
            Incident(
                "bicycle",
                _at("16:30:00"),
                Fact(
                    "bicycle",
                    "restricted_area",
                    "red",
                    None,
                    "red bicycle leaning in the restricted area",
                ),
                40,
            )
        )
    elif kind == "busy_day":
        inc.append(Incident("vehicle", _at("08:15:00"), _vehicle(rng, "main_gate"), 40))
        inc.append(Incident("person", _at("09:00:00"), _person(rng, "building_entrance"), 140))
        inc.append(Incident("person", _at("12:00:00"), _person(rng, "restricted_area"), 40))
    spec.expected = expected_for(spec)
    return spec


# ---- the LLM part: paraphrases only -----------------------------------------------------------

PARAPHRASE_SYSTEM = """You write varied one-line drone camera descriptions for a test suite.
For each numbered base description, write {n} different rewordings, as a security drone
operator would log them. Vary word order, verbs and synonyms (truck/pickup, man/guy/someone,
parking lot/car park), and you may add one harmless detail (weather, lighting) or one small
typo in a word that is not a key fact.
KEEP every key fact exactly: the kind of object, its colour word, its brand, and the place.
Never add another object or another place. Never mention a time.
Reply with ONE JSON object: {{"variants": [[...{n} strings for 1...], [...for 2...], ...]}}"""


class Paraphrases(BaseModel):
    variants: list[list[str]]


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", normalise_text(text)))


def _has_zone(text: str, zone: str) -> bool:
    low = normalise_text(text)
    hit = []
    for alias, z in ZONE_ALIASES:
        if re.search(rf"\b{alias}\b", low):
            hit.append(z)
            low = re.sub(rf"\b{alias}\b", " ", low)
    return zone in hit and set(hit) == {zone}


def fact_problems(text: str, fact: Fact) -> list[str]:
    """Key facts missing from a description: checked with word lists, not with the parser."""
    words, found = _words(text), []
    low = normalise_text(text)
    for alias, _ in ZONE_ALIASES:  # "car park" is a place, not a car
        low = re.sub(rf"\b{alias}\b", " ", low)
    object_words = _words(low)
    if not object_words & set(CLASS_ALIASES[fact.cls]):
        found.append(f"lost the {fact.cls}")
    others = {
        c for c, aliases in CLASS_ALIASES.items() if c != fact.cls and object_words & set(aliases)
    }
    others.discard("car" if fact.cls == "truck" else "")  # "vehicle" is fine for a pickup
    if others:
        found.append(f"added {sorted(others)}")
    if not _has_zone(text, fact.zone):
        found.append(f"lost or changed the place {fact.zone}")
    if fact.colour:
        said = {COLOURS[w] for w in words if w in COLOURS}
        if said != {COLOURS[fact.colour]}:
            found.append(f"colour {fact.colour} became {sorted(said)}")
    if fact.make and fact.make not in words:
        found.append(f"lost the brand {fact.make}")
    if fact.make is None and words & set(MAKES):
        found.append("added a brand")
    if re.search(r"\d{1,2}[:.]\d\d|\b\d{1,2}\s*(?:am|pm)\b", text.lower()):
        found.append("mentions a time")
    return found


def paraphrase(facts: list[Fact], chain, rounds: int = 2) -> tuple[list[list[str]], dict]:
    """Variants per fact; rejected ones are asked for again, then replaced by the base text."""
    unique = list({f.base: f for f in facts}.values())
    if len(unique) < len(facts):  # the same vehicle on several visits: word it once
        variants, log = paraphrase(unique, chain, rounds)
        by_base = {f.base: v for f, v in zip(unique, variants, strict=True)}
        return [by_base[f.base] for f in facts], log
    keep: list[list[str]] = [[] for _ in facts]
    log = {"requested": 0, "rejected": 0, "fallback": 0, "provider": ""}
    for _ in range(rounds):
        todo = [i for i, k in enumerate(keep) if len(k) < VARIANTS]
        if not todo or chain is None:
            break
        listing = "\n".join(f"{n}. {facts[i].base}" for n, i in enumerate(todo, 1))
        try:
            reply = chain.complete(
                PARAPHRASE_SYSTEM.format(n=VARIANTS), [{"role": "user", "text": listing}], []
            )
            got = Paraphrases.model_validate_json(extract_json(reply.text)).variants
            log["provider"] = reply.provider
        except NoProvider as exc:
            log["error"] = str(exc)[:200]
            break
        except ValueError as exc:  # a badly shaped reply: ask again next round
            log["error"] = str(exc)[:200]
            continue
        log["requested"] += 1
        for i, texts in zip(todo, got, strict=False):
            for text in texts:
                if len(keep[i]) >= VARIANTS:
                    break
                if fact_problems(text, facts[i]):
                    log["rejected"] += 1
                elif text not in keep[i]:
                    keep[i].append(text)
    for i, k in enumerate(keep):
        if not k:
            k.append(facts[i].base)
            log["fallback"] += 1
    return keep, log


# ---- files ----------------------------------------------------------------------------------


def build(spec: Spec, variants: list[list[str]], folder: Path) -> None:
    frames, windows = [], []
    for inc, texts in zip(spec.incidents, variants, strict=True):
        t0 = datetime.fromisoformat(inc.start)
        start, end = t0 - timedelta(seconds=LEAD_S), t0 + timedelta(seconds=inc.dwell_s + 20)
        windows.append(Window(start, end, inc.fact.zone))
        quiet = f"quiet {inc.fact.zone.replace('_', ' ')}, nothing to report"
        offset, n = 0, 0
        while start + timedelta(seconds=offset) <= end:
            ts = start + timedelta(seconds=offset)
            inside = t0 <= ts <= t0 + timedelta(seconds=inc.dwell_s)
            desc = texts[n % len(texts)] if inside else quiet
            n += inside
            frames.append(TextFrame(frame_id=len(frames) + 1, ts=ts, desc=desc))
            offset += FRAME_EVERY_S

    def dt(x):
        return datetime.fromisoformat(x)

    telemetry = generate_telemetry(
        windows,
        seed=spec.seed,
        dropouts=[Dropout(dt(a), dt(b)) for a, b in filter(None, [spec.dropout])],
        battery_drops=[BatteryDrop(dt(a), v) for a, v in filter(None, [spec.battery_drop])],
        drifts=[GeofenceDrift(dt(a), dt(b)) for a, b in filter(None, [spec.drift])],
    )
    folder.mkdir(parents=True, exist_ok=True)
    for filename, rows in (("frames.jsonl", frames), ("telemetry.jsonl", telemetry)):
        (folder / filename).write_text("".join(r.model_dump_json() + "\n" for r in rows))
    expected = Expected(alerts=[ExpectedAlert(**a) for a in spec.expected])
    (folder / "expected.json").write_text(
        json.dumps(expected.model_dump(mode="json"), indent=2) + "\n"
    )
    (folder / "spec.json").write_text(
        json.dumps(asdict(spec) | {"variants": variants}, indent=2) + "\n"
    )


def validate(folder: Path) -> list[str]:
    """Problems with a generated folder; an empty list means it is valid."""
    spec_data = json.loads((folder / "spec.json").read_text())
    incidents = [Incident(**{**i, "fact": Fact(**i["fact"])}) for i in spec_data["incidents"]]
    spec = Spec(
        **{
            **{k: spec_data[k] for k in ("name", "seed", "battery_drop", "dropout", "drift")},
            "incidents": incidents,
        }
    )
    found = []
    if expected_for(spec) != spec_data["expected"]:
        found.append("spec.json expected alerts differ from the spec")
    on_disk = json.loads((folder / "expected.json").read_text())["alerts"]
    if on_disk != spec_data["expected"]:
        found.append("expected.json drifted from the spec")
    frames = [json.loads(line) for line in (folder / "frames.jsonl").read_text().splitlines()]
    for inc in incidents:
        t0 = datetime.fromisoformat(inc.start)
        t1 = t0 + timedelta(seconds=inc.dwell_s)
        inside = [f for f in frames if t0 <= datetime.fromisoformat(f["ts"]) <= t1]
        if not inside:
            found.append(f"{inc.start}: no frames")
        for f in inside:
            if bad := fact_problems(f["desc"], inc.fact):
                found.append(f"frame {f['frame_id']}: {', '.join(bad)}: {f['desc']!r}")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--count", type=int, default=SUITE_SIZE)
    parser.add_argument("--offline", action="store_true", help="no LLM: base descriptions")
    args = parser.parse_args(argv)
    chain = None
    if not args.offline:
        from agent.providers import from_env

        chain = from_env(cap=200, min_interval=2.0)
    report = {}
    for i in range(args.count):
        spec = make_spec(i)
        variants, log = paraphrase([inc.fact for inc in spec.incidents], chain)
        folder = OUT / spec.name
        build(spec, variants, folder)
        problems = validate(folder)
        report[spec.name] = log | {"problems": problems, "alerts": len(spec.expected)}
        print(f"{spec.name}: {len(spec.expected)} expected alerts, {log}, problems={problems}")
    (OUT / "generation_log.json").write_text(json.dumps(report, indent=2) + "\n")
    return 0 if all(not r["problems"] for r in report.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
