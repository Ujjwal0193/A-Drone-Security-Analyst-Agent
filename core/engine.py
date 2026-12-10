"""Streams telemetry and frames through the event builder, the rules and the safety guard."""

from collections.abc import Collection
from datetime import datetime, timedelta

from core import safety
from core.events import TEXT, EventBuilder, Observation, Track, TrackConfig, Update, describe
from core.rules import (
    AlertBook,
    applies,
    dwell_verdict,
    message,
    safety_conditions,
    trigger_of,
)
from core.schemas import Alert, Entity, Event, Rule, TelemetryPacket
from core.zones import Line, load_property_map

VISIT_GAP_S = 600  # a vehicle gone for less than this is still the same visit


class Engine:
    """Feed packets and frames in time order; telemetry before a frame with the same ts."""

    def __init__(
        self,
        rules: list[Rule],
        property_map: dict | None = None,
        config: TrackConfig = TEXT,
        whitelist: Collection[str] = (),
        perimeter: Line | None = None,
    ):
        self.rules = {rule.rule_id: rule for rule in rules}
        self.property_map = property_map or load_property_map()
        self.whitelist = frozenset(whitelist)
        self.builder = EventBuilder(config, perimeter)
        self.book = AlertBook()
        self.entities: dict[str, Entity] = {}
        self.events: list[Event] = []
        self._visits: dict[str, list[datetime]] = {}
        self._packet: TelemetryPacket | None = None
        self._active: dict[str, str] = {}  # safety conditions holding right now
        self._flying_since: datetime | None = None
        self._last_frame: datetime | None = None
        self._safety_events = 0
        self._raised_by: dict[str, Track] = {}  # alert_id -> the track that caused it

    @property
    def alerts(self) -> list[Alert]:
        return self.book.alerts

    @property
    def active_conditions(self) -> dict[str, str]:
        """Safety conditions holding right now, as {rule_id: reason}."""
        return dict(self._active)

    # inputs

    def telemetry(self, packet: TelemetryPacket) -> None:
        if self._packet and packet.ts <= self._packet.ts:
            return  # late or duplicated packet
        self.tick(packet.ts)  # was there a gap before this packet?
        self._packet = packet
        self._active = safety_conditions(packet, self.rules, self.property_map)
        for rule_id, reason in self._active.items():
            self._safety_alert(rule_id, reason, packet.ts, packet.ts)
        self._check_feed(packet)
        self._guard_open_alerts(packet.ts)

    def frame(self, frame_id: int, ts: datetime, observations: list[Observation]) -> Update:
        self.tick(ts)
        self._last_frame = ts
        update = self.builder.update(ts, frame_id, observations)
        self.events += update.events
        arrivals = [e for e in update.events if e.type in ("ENTERED", "MOVED")]
        for event in arrivals:
            if event.type == "ENTERED":
                self._record_visit(event)
        for track in update.tracks:
            self._record_sighting(track)
        for rule in self.rules.values():
            if rule.enabled and rule.category == "security":
                self._apply_rule(rule, ts, update.tracks, arrivals)
        self._guard_open_alerts(ts)
        return update

    def end_view(self) -> None:
        """The footage stops here. Nothing is claimed to have left, and the silence until the
        next view is not a lost feed."""
        self.builder.active.clear()
        self._packet = self._flying_since = self._last_frame = None
        self._active = {}

    def tick(self, now: datetime) -> None:
        """Notice silence. Call with the current time even when nothing arrives."""
        last = self._packet
        if not last or last.status != "flying":
            return
        gap = self.rules["TELEMETRY_LOST"].params["gap_s"]
        if (now - last.ts).total_seconds() >= gap:
            reason = f"No telemetry since {last.ts:%H:%M:%S} while flying."
            self._safety_alert("TELEMETRY_LOST", reason, last.ts + timedelta(seconds=gap), now)

    def _check_feed(self, packet: TelemetryPacket) -> None:
        if packet.status != "flying":
            self._flying_since = None
            return
        self._flying_since = self._flying_since or packet.ts
        since = max(self._flying_since, self._last_frame or self._flying_since)
        gap = self.rules["FEED_LOST"].params["gap_s"]
        if (packet.ts - since).total_seconds() >= gap:
            reason = f"No frames since {since:%H:%M:%S} while flying."
            self._safety_alert("FEED_LOST", reason, since + timedelta(seconds=gap), packet.ts)

    # entities

    def _record_visit(self, event: Event) -> None:
        entity = self.entities.get(event.entity_id)
        if entity is None:
            self.entities[event.entity_id] = Entity(
                entity_id=event.entity_id,
                cls=event.attributes["cls"],
                attributes={k: event.attributes[k] for k in ("colour", "make")},
                first_seen=event.ts,
                last_seen=event.ts,
                tag="whitelisted" if event.entity_id in self.whitelist else "unknown",
            )
            self._visits[event.entity_id] = [event.ts]
        elif (
            not event.attributes.get("continuing")
            and (event.ts - entity.last_seen).total_seconds() >= VISIT_GAP_S
        ):
            self._visits[event.entity_id].append(event.ts)
            entity.visits += 1

    def _record_sighting(self, track: Track) -> None:
        self.entities[track.entity_id].last_seen = track.last_seen

    # security rules

    def _apply_rule(
        self, rule: Rule, ts: datetime, tracks: list[Track], arrivals: list[Event]
    ) -> None:
        trigger = trigger_of(rule)
        by_entity = {track.entity_id: track for track in tracks}
        if trigger in ("arrival", "visits"):
            for event in arrivals:
                track = by_entity[event.entity_id]
                if event.type == "MOVED" and (trigger == "visits" or not rule.zones):
                    continue
                if not self._matches(rule, track, event.ts):
                    continue
                if trigger == "visits":
                    window = rule.params.get("window_h", 24) * 3600
                    count = sum(
                        (event.ts - start).total_seconds() < window
                        for start in self._visits[track.entity_id]
                    )
                    if count < rule.min_visits:
                        continue
                    reason = f"{count} visits within {window // 3600} h."
                    self._raise(rule, track, event.ts, ts, rule.severity, reason, visits=count)
                else:
                    reason = f"Arrived in {track.zone or 'an unknown zone'}; not whitelisted."
                    self._raise(rule, track, event.ts, ts, rule.severity, reason)
            return
        for track in tracks:
            if not self._matches(rule, track, ts):
                continue
            if trigger == "crossing" and track.crossed:
                reason = "Crossed the perimeter fence inwards."
                self._raise(rule, track, ts, ts, rule.severity, reason)
            elif trigger == "dwell" and (verdict := dwell_verdict(rule, track.dwell_s, ts)):
                self._raise(rule, track, ts, ts, *verdict)

    def _matches(self, rule: Rule, track: Track, ts: datetime) -> bool:
        if rule.exclude_whitelisted and track.entity_id in self.whitelist:
            return False
        return applies(rule, track.cls, track.zone, ts)

    def _raise(
        self,
        rule: Rule,
        track: Track,
        ts: datetime,
        now: datetime,
        severity: str,
        reason: str,
        **values,
    ) -> None:
        subject = (
            "Person" if track.cls == "person" else describe(track.cls, track.colour, track.make)
        )
        template = rule.params.get("message", f"{{subject}} matched '{rule.name}'")
        names = {"zone": track.zone or "unknown", "entity": track.entity_id}
        draft = Alert(
            alert_id="",
            ts=ts,
            rule_id=rule.rule_id,
            severity=severity,
            entity_id=track.entity_id,
            zone=track.zone,
            reason=reason,
            message=message(template, track.zone, ts, subject=subject, **values),
            drone_action=_fill(rule.default_drone_action, names),
            human_action=rule.default_human_action,
            evidence_frames=sorted({track.first_frame, track.frame_id}),
        )
        draft = safety.apply(draft, set(self._active))
        zone = None if trigger_of(rule) == "crossing" else track.zone
        alert = self.book.offer(draft, (rule.rule_id, track.entity_id, zone), now, rule.category)
        if alert:
            self._raised_by[alert.alert_id] = track

    # safety rules

    def _safety_alert(self, rule_id: str, reason: str, ts: datetime, now: datetime) -> None:
        rule = self.rules[rule_id]
        if not rule.enabled:
            return
        packet = self._packet
        draft = Alert(
            alert_id="",
            ts=ts,
            rule_id=rule_id,
            severity=rule.severity,
            zone=packet.camera_zone,
            reason=reason,
            message=message(rule.params["message"], packet.camera_zone, ts, battery=packet.battery),
            drone_action=rule.default_drone_action,
            human_action=rule.default_human_action,
        )
        draft = safety.apply(draft, set(self._active), escalate_human=False)
        alert = self.book.offer(draft, (rule_id,), now, rule.category)
        if alert:
            self._safety_events += 1
            self.events.append(
                Event(
                    event_id=f"S-{self._safety_events:05d}",
                    ts=ts,
                    type="SAFETY",
                    zone=alert.zone,
                    attributes={"rule_id": rule_id, "log": alert.message},
                )
            )

    def _guard_open_alerts(self, now: datetime) -> None:
        """A safety condition that starts later also cancels actions already recommended."""
        if not self._active:
            return
        for i, alert in enumerate(self.book.alerts):
            security = self.rules[alert.rule_id].category == "security"
            if security:
                track = self._raised_by[alert.alert_id]
                seen_for = (now - track.last_seen).total_seconds()
                live = track in self.builder.active and seen_for <= self.builder.config.grace_s
            else:  # a feed that is still gone
                live = alert.rule_id == "FEED_LOST" and (
                    self._last_frame is None or alert.ts > self._last_frame
                )
            if live and alert.status == "open":
                self.book.alerts[i] = safety.apply(alert, set(self._active), security)


def _fill(action: str | None, names: dict[str, str]) -> str | None:
    return action.format(**names) if action else None
