"""Turn a frame description into objects (plan §2.3): regex and alias rules first.

An LLM fallback can be passed in for odd phrasing (wired in S4). Descriptions are untrusted
data: quoted text (signs, notes) is dropped before parsing.
"""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel

from core.aliases import COLOURS, MAKES, WORD_TO_CLASS, ZONE_ALIASES, normalise_text
from core.schemas import ObjectClass

log = logging.getLogger(__name__)


class ParsedObject(BaseModel):
    cls: ObjectClass
    colour: str | None = None
    make: str | None = None
    action: str | None = None
    object_zone: str | None = None


Fallback = Callable[[str], list[ParsedObject]]


def _words(words) -> str:
    return "|".join(sorted(map(re.escape, words), key=len, reverse=True))


_QUOTED = re.compile(r'"[^"]*"?|“[^”]*”?')
_ZONE = re.compile(rf"\b({_words(a for a, _ in ZONE_ALIASES)})\b")
_ZONE_NAMES = dict(ZONE_ALIASES)
_MENTION = re.compile(rf"\b({_words([*WORD_TO_CLASS, *MAKES])})\b")
_COLOUR = _words(COLOURS)
_VEHICLE_COLOUR_BEFORE = re.compile(rf"\b({_COLOUR})\b[\s-]+(?:\w+[\s-]+)?$")
_VEHICLE_COLOUR_AFTER = re.compile(rf"\b(?:is|painted|coloured|colored)\s+({_COLOUR})\b")
_WORN_COLOUR = re.compile(rf"\b(?:in|wearing)\s+(?:an?\s+|the\s+)?({_COLOUR})\b")
_PERSON_COLOUR_BEFORE = re.compile(rf"\b({_COLOUR})\b[\s-]+(?:\w+[\s-]+)?$")
_NEGATION = re.compile(r"\b(?:no|without)\s+(?:\w+\s+)?$")
_IDENTITY = re.compile(
    r"[\s,]*(?:identified|described|confirmed|recogni[sz]ed|seen)\s+as\s+(?:an?\s+|the\s+)?"
    rf"(?:(?:{_COLOUR})\s+)?"
)
_EMPTY_SCENE = re.compile(r"\b(?:quiet|empty|nothing|nobody|no|clear)\b")
_ACTIONS = (
    ("loiter", r"loiter\w*|lurk\w*"),
    ("climb", r"climb\w*|scaling|jumping over"),
    ("enter", r"enter\w*|arriv\w+"),
    ("exit", r"leav\w+|left|exit\w*|depart\w*"),
    ("walk", r"walk\w*"),
    ("stand", r"stand\w*"),
    ("run", r"runs|running"),
    ("park", r"parked|parks"),
    ("drive", r"drives|driving"),
)
_ACTION = re.compile("|".join(rf"\b(?P<{name}>{pattern})\b" for name, pattern in _ACTIONS))


@dataclass
class _Mention:
    start: int
    end: int
    cls: str | None  # None until we know more than the make
    make: str | None

    def absorbs(self, other: "_Mention", text: str) -> bool:
        """True if two adjacent words describe one object, e.g. 'Ford F150 pickup truck'."""
        between = text[self.end : other.start]
        if _IDENTITY.fullmatch(between):  # "person identified as a woman": one object
            return self.cls is None or other.cls is None or self.cls == other.cls or (
                "car" in (self.cls, other.cls) and "person" not in (self.cls, other.cls)
            )
        if between.strip(" -"):
            return False
        if "person" in (self.cls, other.cls):
            return self.cls == other.cls
        return (
            None in (self.cls, other.cls)
            or "car" in (self.cls, other.cls)
            or (self.cls == other.cls)
        )


def _mentions(text: str) -> list[_Mention]:
    found: list[_Mention] = []
    for match in _MENTION.finditer(text):
        word = match.group(1)
        make = "chevrolet" if word == "chevy" else word if word in MAKES else None
        if word == "f150":
            make = "ford_f150"
        current = _Mention(match.start(), match.end(), WORD_TO_CLASS.get(word), make)
        if found and found[-1].absorbs(current, text):
            last = found[-1]
            if _IDENTITY.fullmatch(text[last.end : current.start]):
                last.start = current.start  # the named object is the specific one
            last.end = current.end
            if last.cls in (None, "car") and current.cls:
                last.cls = current.cls
            if current.make == "ford_f150" or not last.make:
                last.make = current.make or last.make
        else:
            found.append(current)
    return found


def _colour(cls: str, before: str, after: str) -> str | None:
    if cls == "person":
        match = _WORN_COLOUR.search(after) or _PERSON_COLOUR_BEFORE.search(before)
    else:
        match = _VEHICLE_COLOUR_BEFORE.search(before) or _VEHICLE_COLOUR_AFTER.search(after)
    return COLOURS[match.group(1)] if match else None


def _action(before: str, after: str) -> str | None:
    if match := _ACTION.search(after):
        return match.lastgroup
    matches = list(_ACTION.finditer(before))
    return matches[-1].lastgroup if matches else None


def _parse_rules(text: str) -> list[ParsedObject]:
    zones: list[tuple[int, str]] = []

    def take_zone(match: re.Match) -> str:
        zones.append((match.start(), _ZONE_NAMES[match.group(1)]))
        return " " * len(match.group(0))  # blank it, keeping positions

    text = _ZONE.sub(take_zone, text)
    mentions = _mentions(text)
    objects = []
    for i, m in enumerate(mentions):
        before = text[mentions[i - 1].end if i else 0 : m.start]
        after = text[m.end : mentions[i + 1].start if i + 1 < len(mentions) else len(text)]
        if _NEGATION.search(before):
            continue
        cls = m.cls or "car"
        zone = min(zones, key=lambda z: abs(z[0] - m.start))[1] if zones else None
        objects.append(
            ParsedObject(
                cls=cls,
                colour=_colour(cls, before, after),
                make=m.make,
                action=_action(before, after),
                object_zone=zone,
            )
        )
    return objects


def parse_description(desc: str, fallback: Fallback | None = None) -> list[ParsedObject]:
    text = normalise_text(_QUOTED.sub(" ", desc)).strip()
    if not text:
        return []
    objects = _parse_rules(text)
    if objects or fallback is None or _EMPTY_SCENE.search(text):
        return objects
    try:
        return fallback(desc)
    except Exception:  # an LLM outage must never stop ingestion
        log.warning("text parser fallback failed", exc_info=True)
        return []
