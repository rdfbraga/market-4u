"""Leitura de RTSP/arquivo. Mantém só o frame mais recente (evita atraso)."""
from __future__ import annotations

import logging
import os
import threading
import time
from typing import Optional, Tuple

# TCP é bem mais estável que UDP em câmeras Tuya/genéricas. Precisa vir antes do import do cv2.
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")
import cv2  # noqa: E402

log = logging.getLogger(__name__)


def is_live_source(source: str) -> bool:
    return source.lower().startswith(("rtsp://", "rtsps://", "http://", "https://"))


class LatestFrameReader:
    """Thread que lê continuamente e reconecta se a câmera cair."""

    def __init__(self, source: str, reconnect_seconds: float = 5.0) -> None:
        self.source = source
        self.reconnect_seconds = reconnect_seconds
        self._frame = None
        self._index = 0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="stream")

    def start(self) -> "LatestFrameReader":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=3)

    def _run(self) -> None:
        while not self._stop.is_set():
            cap = cv2.VideoCapture(self.source, cv2.CAP_FFMPEG)
            if not cap.isOpened():
                log.warning("Sem conexão com a câmera; nova tentativa em %ss", self.reconnect_seconds)
                cap.release()
                self._stop.wait(self.reconnect_seconds)
                continue
            log.info("Câmera conectada")
            while not self._stop.is_set():
                ok, frame = cap.read()
                if not ok:
                    log.warning("Falha ao ler frame; reconectando")
                    break
                with self._lock:
                    self._frame = frame
                    self._index += 1
            cap.release()
            self._stop.wait(self.reconnect_seconds)

    def read(self, last_index: int) -> Tuple[Optional["cv2.Mat"], int]:
        """Retorna (frame, índice). frame é None se ainda não há frame novo."""
        with self._lock:
            if self._frame is None or self._index == last_index:
                return None, last_index
            return self._frame.copy(), self._index


def read_file(path: str):
    """Gerador sequencial para arquivos de vídeo (calibração/testes)."""
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise FileNotFoundError(f"Não consegui abrir {path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                return
            yield frame
            time.sleep(1.0 / fps)
    finally:
        cap.release()
