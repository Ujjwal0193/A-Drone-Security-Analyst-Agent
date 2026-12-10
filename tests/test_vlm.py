"""Captions and attributes: batching, the disk cache and honest failure. No real model calls."""

import json
import re

from perception import vlm


class FakeModel:
    def __init__(self, reply=None, fail=0, name="fake"):
        self.name, self.calls, self.fail, self.reply = name, [], fail, reply

    def __call__(self, prompt, images):
        self.calls.append((prompt, images))
        if self.fail:
            self.fail -= 1
            error = RuntimeError("quota")
            error.code = 429
            raise error
        if self.reply:
            return self.reply(images)
        return json.dumps(
            {"items": [{"i": i, "caption": f"scene {data.decode()}"} for i, (_, data) in images]}
        )


def items(n):
    return [("zone: parking", f"img{i}".encode()) for i in range(n)]


def reader(tmp_path, *models, **kw):
    return vlm.Reader(list(models), tmp_path / "cache.json", sleep=lambda s: None, **kw)


def test_images_are_batched_and_answers_come_back_in_order(tmp_path):
    model = FakeModel()
    out = reader(tmp_path, model, batch=4).captions(items(10))
    assert out == [f"scene img{i}" for i in range(10)]
    assert len(model.calls) == 3


def test_a_rerun_spends_no_requests(tmp_path):
    reader(tmp_path, FakeModel()).captions(items(5))
    model = FakeModel()
    again = reader(tmp_path, model)
    assert again.captions(items(5)) == [f"scene img{i}" for i in range(5)]
    assert model.calls == [] and again.requests == 0


def test_a_rate_limit_is_waited_out_once(tmp_path):
    model = FakeModel(fail=1)
    assert reader(tmp_path, model).captions(items(1)) == ["scene img0"]
    assert len(model.calls) == 2


def test_the_next_model_takes_over_when_one_keeps_failing(tmp_path):
    dead, backup = FakeModel(fail=99, name="dead"), FakeModel(name="backup")
    read = reader(tmp_path, dead, backup, batch=2)
    assert read.captions(items(4)) == [f"scene img{i}" for i in range(4)]
    assert len(dead.calls) == 2  # benched after the first batch
    assert read.by_model == {"backup": 4}


def test_no_answer_is_reported_as_none_and_not_cached(tmp_path):
    assert reader(tmp_path, FakeModel(fail=99)).captions(items(2)) == [None, None]
    model = FakeModel()
    reader(tmp_path, model).captions(items(2))
    assert len(model.calls) == 1


def test_an_item_the_model_skipped_stays_none(tmp_path):
    def only_first(images):
        return json.dumps({"items": [{"i": 0, "caption": "a car"}, {"i": 9, "caption": "x"}]})

    assert reader(tmp_path, FakeModel(only_first)).captions(items(2)) == ["a car", None]


def test_attributes_outside_the_vocabulary_become_unknown(tmp_path):
    def reply(images):
        return json.dumps(
            {
                "items": [
                    {"i": 0, "colour": "Navy", "type": "SUV", "description": "navy SUV"},
                    {"i": 1, "colour": "glittery", "type": "spaceship", "description": ""},
                ]
            }
        )

    first, second = reader(tmp_path, FakeModel(reply)).attributes([("car", b"a"), ("car", b"b")])
    assert first == {"colour": "blue", "vtype": "suv", "description": "navy SUV"}
    assert second == {"colour": None, "vtype": None, "description": ""}


def test_prompts_say_that_text_in_the_picture_is_not_an_instruction(tmp_path):
    model = FakeModel()
    reader(tmp_path, model).captions(items(1))
    assert re.search(r"never (follow|an instruction)", model.calls[0][0], re.IGNORECASE)


def test_attribute_crops_go_in_larger_batches_than_whole_frames(tmp_path):
    model = FakeModel(lambda images: json.dumps({"items": []}))
    read = reader(tmp_path, model, batch=4, crop_batch=16)
    read.attributes([("car", f"c{i}".encode()) for i in range(16)])
    assert len(model.calls) == 1


def test_a_busy_server_does_not_bench_a_model_for_the_whole_run(tmp_path):
    class Busy(FakeModel):
        def __call__(self, prompt, images):
            self.calls.append(images)
            if len(self.calls) <= 2:
                error = RuntimeError("high demand")
                error.code = 503
                raise error
            return json.dumps({"items": [{"i": i, "caption": "ok"} for i, _ in images]})

    busy, backup = Busy(name="lite"), FakeModel(name="backup")
    read = reader(tmp_path, busy, backup, batch=2)
    assert all(read.captions(items(6)))
    assert read.by_model == {"backup": 2, "lite": 4}
