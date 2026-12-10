"""Vehicle re-identification (plan §5.7, §6.3): same car merges, similar cars do not."""

from datetime import datetime, timedelta

import pytest

from perception import reid

T0 = datetime(2026, 12, 10, 8, 0, 0)
BLUE = (1.0, 0.0, 0.0)
NEARLY_BLUE = (0.99, 0.14, 0.0)  # cosine 0.99 with BLUE
OTHER = (0.6, 0.8, 0.0)  # cosine 0.6 with BLUE
BOX = (400.0, 300.0, 600.0, 420.0)


def car(key, minute=0, emb=BLUE, scene="driveway", segment=None, **kw):
    start = T0 + timedelta(minutes=minute)
    values = {
        "cls": "car",
        "colour": "blue",
        "vtype": "suv",
        "size": 0.05,
        "stationary": False,
        "bbox": BOX,
    }
    values.update(kw)
    return reid.Candidate(
        key=key,
        segment=segment or f"seg{minute}",
        scene=scene,
        start=start,
        end=start + timedelta(seconds=10),
        emb=emb,
        **values,
    )


def ids(candidates, tau=0.85):
    gallery = reid.Gallery(tau)
    return [gallery.assign(c).entity_id for c in candidates]


def test_score_weighs_appearance_attributes_and_size():
    a, b = car("a"), car("b", emb=OTHER, vtype="sedan", size=0.025)
    assert reid.score(a, a) == pytest.approx(1.0)
    assert reid.score(a, b) == pytest.approx(0.6 * 0.6 + 0.3 * 0.5 + 0.1 * 0.5)


def test_an_unknown_attribute_neither_supports_nor_blocks_a_match():
    a, b = car("a"), car("b", colour=None, vtype=None)
    assert reid.score(a, b) == pytest.approx(0.6 + 0.3 * 0.5 + 0.1)


def test_the_returning_car_keeps_its_id():
    assert ids([car("a"), car("b", minute=540, emb=NEARLY_BLUE)]) == ["V-001", "V-001"]


def test_a_similar_colour_car_of_another_shape_stays_separate():
    other = car("b", minute=360, emb=OTHER, vtype="sedan")
    assert ids([car("a"), other]) == ["V-001", "V-002"]


def test_a_different_class_never_matches():
    assert ids([car("a"), car("b", minute=60, cls="bus")]) == ["V-001", "V-002"]


def test_two_cars_on_screen_together_are_never_the_same_car():
    assert ids([car("a", segment="s1"), car("b", segment="s1")]) == ["V-001", "V-002"]


def test_a_car_without_a_usable_crop_is_never_merged():
    assert ids([car("a"), car("b", minute=60, emb=None)]) == ["V-001", "V-002"]


def test_parked_cars_are_not_matched_across_places():
    parked = car("a", scene="carpark", stationary=True)
    moving_elsewhere = car("b", minute=60)
    parked_elsewhere = car("c", minute=120, scene="mall", stationary=True)
    assert ids([parked, moving_elsewhere, parked_elsewhere]) == ["V-001", "V-002", "V-003"]


def test_a_parked_car_in_the_same_place_is_the_same_car_and_not_a_return():
    gallery = reid.Gallery(0.85)
    first = gallery.assign(car("a", scene="carpark", stationary=True))
    again = gallery.assign(car("b", minute=150, scene="carpark", stationary=True))
    assert (again.entity_id, first.continuing, again.continuing) == (first.entity_id, False, True)


def test_the_same_spot_breaks_a_tie_between_look_alikes():
    gallery = reid.Gallery(0.85)
    far = (1000.0, 300.0, 1200.0, 420.0)
    gallery.assign(car("a", segment="s3", scene="carpark", stationary=True, bbox=far))
    here = gallery.assign(car("b", segment="s3", scene="carpark", stationary=True))
    again = gallery.assign(car("c", minute=150, scene="carpark", stationary=True))
    assert again.entity_id == here.entity_id


def test_driving_back_in_after_leaving_is_a_return_visit():
    gallery = reid.Gallery(0.85)
    gallery.assign(car("a"))
    assert not gallery.assign(car("b", minute=540)).continuing


def test_entity_embedding_moves_towards_the_new_sighting():
    gallery = reid.Gallery(0.85)
    gallery.assign(car("a"))
    gallery.assign(car("b", minute=60, emb=NEARLY_BLUE))
    emb = gallery.embedding("V-001")
    assert 0.0 < emb[1] < NEARLY_BLUE[1]
    assert sum(v * v for v in emb) == pytest.approx(1.0)


def test_sweep_counts_false_merges_and_false_splits():
    cands = [
        car("a", segment="s1"),
        car("b", segment="s9", minute=540, emb=NEARLY_BLUE),
        car("c", segment="s6", minute=360, emb=OTHER, vtype="sedan"),
    ]
    pairs = [("a", "b", True), ("a", "c", False)]
    low, good, high = reid.sweep(cands, pairs, [0.5, 0.85, 0.999])
    assert (low["false_merges"], low["false_splits"]) == (1, 0)
    assert (good["false_merges"], good["false_splits"]) == (0, 0)
    assert (high["false_merges"], high["false_splits"]) == (0, 1)
    assert good["entities"] == 2


def test_rates_say_how_often_each_threshold_is_wrong_on_labelled_pairs():
    low, high = reid.rates(same=[0.9, 0.8], different=[0.85, 0.6, 0.5, 0.4], taus=[0.7, 0.88])
    assert (low["false_accept_rate"], low["false_reject_rate"]) == (0.25, 0.0)
    assert (high["false_accept_rate"], high["false_reject_rate"]) == (0.0, 0.5)


def test_a_car_in_its_own_parking_spot_needs_less_appearance_evidence():
    gallery = reid.Gallery(0.995)
    gallery.assign(car("a", scene="carpark", stationary=True))
    side_view = (0.8, 0.6, 0.0)  # score 0.88: under tau, over the spot bound
    back = gallery.assign(car("b", minute=150, emb=side_view, scene="carpark", stationary=True))
    assert (back.entity_id, back.continuing) == ("V-001", True)


def test_a_moving_look_alike_below_tau_is_a_new_vehicle():
    gallery = reid.Gallery(0.995)
    gallery.assign(car("a"))
    assert gallery.assign(car("b", minute=60, emb=NEARLY_BLUE)).entity_id == "V-002"


def test_a_clearly_different_car_in_the_same_spot_is_not_merged():
    gallery = reid.Gallery(0.995)
    gallery.assign(car("a", scene="carpark", stationary=True))
    other = car(
        "b",
        minute=150,
        emb=(0.0, 1.0, 0.0),
        colour="red",
        vtype="sedan",
        scene="carpark",
        stationary=True,
    )
    assert gallery.assign(other).entity_id == "V-002"
