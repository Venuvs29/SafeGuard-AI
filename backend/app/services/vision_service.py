"""Ultralytics YOLO inference service (Step 3).

Supports pretrained and custom-trained weights via YOLO_MODEL_PATH.
Explicitly verifies which target industrial safety classes are actually
present in the loaded model and reports unsupported classes honestly.
"""
from __future__ import annotations

import io
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image

from app.core.config import get_settings

TARGET_SAFETY_CLASSES: tuple[str, ...] = (
    "person",
    "helmet",
    "safety_vest",
    "machinery",
    "fire",
    "smoke",
)

# Normalized alias lookup so custom models with slight naming differences map cleanly
CLASS_ALIASES: dict[str, str] = {
    "person": "person",
    "worker": "person",
    "helmet": "helmet",
    "hardhat": "helmet",
    "hard_hat": "helmet",
    "hard-hat": "helmet",
    "safety_vest": "safety_vest",
    "vest": "safety_vest",
    "safety-vest": "safety_vest",
    "machinery": "machinery",
    "machine": "machinery",
    "fire": "fire",
    "flame": "fire",
    "smoke": "smoke",
}


@dataclass
class RawDetection:
    class_name: str
    confidence: float
    x1: float
    y1: float
    x2: float
    y2: float


class YoloVisionService:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model: Any = None
        self._model_path: str = get_settings().yolo_model_path
        self._device: str = get_settings().yolo_device
        self._model_classes: list[str] = []
        self._supported_target: list[str] = []
        self._unsupported_target: list[str] = list(TARGET_SAFETY_CLASSES)
        self._load_error: str | None = None

    def _compute_class_support(self, names: dict[int, str] | list[str]) -> tuple[list[str], list[str], list[str]]:
        raw_names = [str(v) for v in (names.values() if isinstance(names, dict) else names)]
        found_targets: set[str] = set()
        for raw in raw_names:
            canonical = CLASS_ALIASES.get(raw.strip().lower())
            if canonical in TARGET_SAFETY_CLASSES:
                found_targets.add(canonical)
        supported = [cls for cls in TARGET_SAFETY_CLASSES if cls in found_targets]
        unsupported = [cls for cls in TARGET_SAFETY_CLASSES if cls not in found_targets]
        return raw_names, supported, unsupported

    def ensure_loaded(self) -> Any:
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is not None:
                return self._model
            settings = get_settings()
            self._model_path = settings.yolo_model_path
            self._device = settings.yolo_device
            try:
                from ultralytics import YOLO  # lazy import keeps server startup fast

                path_obj = Path(self._model_path)
                resolved_path = str(path_obj) if path_obj.exists() else self._model_path
                model = YOLO(resolved_path)
                names = getattr(model, "names", {})
                raw_names, supported, unsupported = self._compute_class_support(names)
                self._model = model
                self._model_classes = raw_names
                self._supported_target = supported
                self._unsupported_target = unsupported
                self._load_error = None
                return self._model
            except Exception as exc:
                self._load_error = f"{type(exc).__name__}: {exc}"
                raise

    def get_model_info(self, load_if_needed: bool = False) -> dict[str, Any]:
        settings = get_settings()
        if load_if_needed and self._model is None and self._load_error is None:
            try:
                self.ensure_loaded()
            except Exception:
                pass
        return {
            "loaded": self._model is not None,
            "model_path": self._model_path,
            "device": self._device,
            "img_size": settings.yolo_img_size,
            "default_conf": settings.yolo_conf_threshold,
            "target_classes": list(TARGET_SAFETY_CLASSES),
            "model_classes": self._model_classes,
            "supported_target_classes": self._supported_target,
            "unsupported_target_classes": self._unsupported_target,
            "error": self._load_error,
        }

    def infer_image_bytes(
        self,
        image_bytes: bytes,
        conf_threshold: float | None = None,
    ) -> tuple[list[RawDetection], int, int, float]:
        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        return self.infer_pil_image(image, conf_threshold=conf_threshold)

    def infer_pil_image(
        self,
        image: Image.Image,
        conf_threshold: float | None = None,
    ) -> tuple[list[RawDetection], int, int, float]:
        settings = get_settings()
        conf = settings.yolo_conf_threshold if conf_threshold is None else float(conf_threshold)
        model = self.ensure_loaded()
        width, height = image.size
        start = time.perf_counter()

        # Run YOLO inference strictly under lock to prevent overlapping GPU/CPU contention
        with self._lock:
            results = model.predict(
                source=image,
                conf=conf,
                imgsz=settings.yolo_img_size,
                device=settings.yolo_device,
                verbose=False,
            )

        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        detections: list[RawDetection] = []
        if results:
            res = results[0]
            names = getattr(res, "names", getattr(model, "names", {}))
            boxes = getattr(res, "boxes", None)
            if boxes is not None and len(boxes) > 0:
                xyxy_list = boxes.xyxy.tolist()
                conf_list = boxes.conf.tolist()
                cls_list = boxes.cls.tolist()
                for xyxy, score, cls_idx in zip(xyxy_list, conf_list, cls_list):
                    raw_label = str(names.get(int(cls_idx), cls_idx) if isinstance(names, dict) else names[int(cls_idx)])
                    x1, y1, x2, y2 = [float(v) for v in xyxy]
                    detections.append(
                        RawDetection(
                            class_name=raw_label,
                            confidence=round(float(score), 4),
                            x1=round(x1, 1),
                            y1=round(y1, 1),
                            x2=round(x2, 1),
                            y2=round(y2, 1),
                        )
                    )
        return detections, width, height, elapsed_ms


vision_service = YoloVisionService()
