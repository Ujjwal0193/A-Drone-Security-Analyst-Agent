"""The two local models: YOLO11n + ByteTrack, and CLIP ViT-B/32 (plan §3, §5.3-§5.4).

Weights are downloaded once into perception/cache/models (gitignored). Library telemetry is
switched off: nothing about this machine or project is reported.
"""

import os
from pathlib import Path

MODEL_DIR = Path(__file__).resolve().parent / "cache" / "models"
# (weights, inference width). COCO has no straight-down views, so aerial segments use the
# DOTA-trained oriented-box model, which knows only vehicles.
DETECTORS = {"ground": ("yolo11n.pt", 1280), "aerial": ("yolo11s-obb.pt", 1920)}
CONF = 0.35
CLIP_ARCH, CLIP_WEIGHTS = "ViT-B-32-quickgelu", "openai"  # these weights use QuickGELU

os.environ.setdefault("YOLO_CONFIG_DIR", str(MODEL_DIR.parent / "ultralytics"))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")


def device() -> str:
    import torch

    return "cuda" if torch.cuda.is_available() else "cpu"


class Tracker:
    """A fresh tracker for one segment: ids and motion state never cross segments."""

    def __init__(self, view: str = "ground"):
        from ultralytics import YOLO, settings

        from perception.tracks import map_class

        settings.update({"sync": False})
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        weights, self._imgsz = DETECTORS[view]
        self._aerial = view == "aerial"
        self._model = YOLO(str(MODEL_DIR / weights))
        self._wanted = [i for i, name in self._model.names.items() if map_class(name)]
        self._map = map_class
        self._device = device()

    def __call__(self, image) -> list[tuple[int, str, float, tuple[float, ...]]]:
        """(track_id, class, confidence, box in native pixels) for one frame."""
        result = self._model.track(
            image,
            persist=True,
            tracker="bytetrack.yaml",
            conf=CONF,
            imgsz=self._imgsz,
            max_det=600,
            classes=self._wanted,
            agnostic_nms=True,  # one object must not be both a car and a truck
            device=self._device,
            verbose=False,
        )[0]
        boxes = result.obb if self._aerial else result.boxes  # both give upright xyxy
        if boxes is None or boxes.id is None:
            return []
        return [
            (
                int(track_id),
                self._map(result.names[int(cls)]),
                round(float(conf), 4),
                tuple(round(float(v), 1) for v in xyxy),
            )
            for track_id, cls, conf, xyxy in zip(
                boxes.id.tolist(),
                boxes.cls.tolist(),
                boxes.conf.tolist(),
                boxes.xyxy.tolist(),
                strict=True,
            )
        ]


class Embedder:
    def __init__(self):
        import open_clip

        self._device = device()
        model, _, preprocess = open_clip.create_model_and_transforms(
            CLIP_ARCH, pretrained=CLIP_WEIGHTS, cache_dir=str(MODEL_DIR), device=self._device
        )
        self._model, self._preprocess = model.eval(), preprocess

    def __call__(self, crops: list) -> tuple[float, ...]:
        """Mean embedding of one vehicle's best crops (BGR images), unit length."""
        import torch
        from PIL import Image

        batch = torch.stack(
            [self._preprocess(Image.fromarray(c[:, :, ::-1].copy())) for c in crops]
        ).to(self._device)
        with torch.no_grad():
            features = self._model.encode_image(batch)
            features /= features.norm(dim=-1, keepdim=True)
            mean = features.mean(dim=0)
            mean /= mean.norm()
        return tuple(round(float(v), 6) for v in mean.cpu())
