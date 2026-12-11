"""Detecção + rastreamento de pessoas (YOLO + ByteTrack via ultralytics)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Protocol, Tuple


@dataclass(frozen=True)
class Detection:
    track_id: int
    box: Tuple[float, float, float, float]  # x1, y1, x2, y2 em pixels

    @property
    def foot_point(self) -> Tuple[float, float]:
        """Centro da base da caixa: melhor proxy de onde a pessoa pisa."""
        x1, _, x2, y2 = self.box
        return ((x1 + x2) / 2, y2)


class Tracker(Protocol):
    def track(self, frame) -> List[Detection]: ...


class YoloTracker:
    def __init__(self, model: str = "yolov8n.pt", confidence: float = 0.4, imgsz: int = 640):
        from ultralytics import YOLO  # import tardio: libs pesadas

        self._model = YOLO(model)
        self._conf = confidence
        self._imgsz = imgsz

    def track(self, frame) -> List[Detection]:
        result = self._model.track(
            frame,
            persist=True,
            classes=[0],  # 0 = pessoa
            conf=self._conf,
            imgsz=self._imgsz,
            tracker="bytetrack.yaml",
            verbose=False,
        )[0]
        boxes = result.boxes
        if boxes is None or boxes.id is None:
            return []
        ids = boxes.id.int().tolist()
        xyxy = boxes.xyxy.tolist()
        return [Detection(i, tuple(b)) for i, b in zip(ids, xyxy)]
