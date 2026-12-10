from datetime import datetime, timedelta

from core.events import TEXT, VIDEO, EventBuilder, Observation

T0 = datetime(2026, 12, 10, 14, 0, 0)


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def run(builder, schedule):
    """schedule: {second: [observations]} -> every event emitted."""
    events = []
    for frame_id, (second, observations) in enumerate(sorted(schedule.items()), start=1):
        events += builder.update(at(second), frame_id, observations).events
    return events


def person(zone="driveway", **kw):
    return Observation(cls="person", zone=zone, **kw)


def types(events):
    return [e.type for e in events]


def test_debounce_needs_three_frames_in_video_mode():
    builder = EventBuilder(VIDEO)
    assert run(builder, {0: [person()], 1: [person()]}) == []
    (entered,) = builder.update(at(2), 3, [person()]).events
    assert (entered.type, entered.ts, entered.frame_id) == ("ENTERED", at(0), 1)


def test_a_flicker_below_the_debounce_leaves_no_trace():
    assert run(EventBuilder(VIDEO), {0: [person()], 1: [], 5: []}) == []


def test_text_mode_enters_on_the_first_frame():
    (entered,) = run(EventBuilder(TEXT), {0: [person()]})
    assert entered.type == "ENTERED" and entered.ts == at(0)


def test_gap_shorter_than_grace_keeps_the_track():
    events = run(EventBuilder(TEXT), {0: [person()], 4: [], 8: [person()]})
    assert types(events) == ["ENTERED"]


def test_unseen_for_the_grace_period_exits():
    events = run(EventBuilder(TEXT), {0: [person()], 4: [], 8: [], 12: []})
    assert types(events) == ["ENTERED", "EXITED"]
    assert events[-1].dwell_s == 0 and events[-1].ts == at(12)


def test_return_after_a_long_gap_is_a_new_track():
    events = run(EventBuilder(TEXT), {0: [person()], 600: [person()]})
    assert types(events) == ["ENTERED", "EXITED", "ENTERED"]
    assert events[0].entity_id != events[2].entity_id


def test_dwell_counts_from_first_sighting():
    builder = EventBuilder(TEXT)
    for second in range(0, 120, 4):
        update = builder.update(at(second), second + 1, [person()])
    assert update.tracks[0].dwell_s == 116


def test_dwelling_is_re_emitted_at_most_every_30s():
    events = run(EventBuilder(TEXT), {s: [person()] for s in range(0, 61, 4)})
    assert [(e.type, e.dwell_s) for e in events] == [
        ("ENTERED", 0),
        ("DWELLING", 32),
    ]


def test_zone_change_needs_hysteresis_and_resets_dwell():
    builder = EventBuilder(VIDEO)
    schedule = {s: [person(track_id=7)] for s in range(0, 5)}
    schedule[5] = [person("garage", track_id=7)]  # one-frame jitter
    schedule[6] = [person(track_id=7)]
    assert types(run(builder, schedule)) == ["ENTERED"]

    moves = []
    for second in (7, 8, 9):
        moves += builder.update(at(second), second, [person("garage", track_id=7)]).events
    assert [(e.type, e.zone) for e in moves] == [("MOVED", "garage")]
    (track,) = builder.update(at(10), 10, [person("garage", track_id=7)]).tracks
    assert track.dwell_s == 3  # since the first frame in the new zone


def test_two_people_are_two_tracks():
    builder = EventBuilder(TEXT)
    two = [person(colour="red"), person(colour="green")]
    first = builder.update(at(0), 1, two)
    second = builder.update(at(4), 2, two)
    assert len(set(first.entity_ids)) == 2
    assert first.entity_ids == second.entity_ids


def test_same_vehicle_signature_is_the_same_entity_on_return():
    truck = Observation(cls="truck", colour="blue", make="ford_f150", zone="main_gate")
    other = Observation(cls="car", colour="red", make="honda", zone="main_gate")
    events = run(EventBuilder(TEXT), {0: [truck], 3600: [truck], 7200: [other]})
    entered = [e.entity_id for e in events if e.type == "ENTERED"]
    assert entered[0] == entered[1] != entered[2]


def test_a_vehicle_without_a_colour_is_never_merged():
    car = Observation(cls="car", zone="main_gate")
    events = run(EventBuilder(TEXT), {0: [car], 3600: [car]})
    entered = [e.entity_id for e in events if e.type == "ENTERED"]
    assert entered[0] != entered[1]


def test_two_identical_vehicles_at_once_stay_distinct():
    van = Observation(cls="car", colour="white", zone="parking")
    update = EventBuilder(TEXT).update(at(0), 1, [van, van])
    assert len(set(update.entity_ids)) == 2


def test_supplied_entity_id_is_used():
    (entered,) = run(EventBuilder(TEXT), {0: [person(entity_id="P-owner")]})
    assert entered.entity_id == "P-owner"


def test_events_carry_the_brief_style_log_line():
    truck = Observation(cls="truck", colour="blue", make="ford_f150", zone="garage")
    event = EventBuilder(TEXT).update(datetime(2026, 12, 10, 12, 0), 1, [truck]).events[0]
    assert event.attributes["log"] == "Blue Ford F150 spotted at garage, 12:00."
    assert event.attributes["cls"] == "truck"


def test_log_line_for_a_person_and_a_plain_car():
    update = EventBuilder(TEXT).update(
        at(0), 1, [person(colour="green"), Observation(cls="car", colour="silver", make="toyota")]
    )
    assert [e.attributes["log"] for e in update.events] == [
        "Person in green spotted at driveway, 14:00.",
        "Silver Toyota car spotted at unknown location, 14:00.",
    ]
