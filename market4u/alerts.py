"""Alertas: salva foto + clipe (com segundos *antes* do evento) e avisa no Telegram."""
from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Deque, Dict, List, Optional, Tuple

import cv2
import requests

from .rules import Alert

log = logging.getLogger(__name__)


@dataclass
class _Recorder:
    path: str
    writer: "cv2.VideoWriter"
    end_ts: float
    alert: Alert
    caption: str


@dataclass
class AlertSettings:
    clips_dir: str = "alerts"
    pre_seconds: float = 8.0
    post_seconds: float = 6.0
    cooldown_seconds: float = 30.0
    fps: float = 10.0
    telegram_token: str = ""
    telegram_chat_id: str = ""


class AlertManager:
    def __init__(self, settings: AlertSettings) -> None:
        self.s = settings
        os.makedirs(self.s.clips_dir, exist_ok=True)
        self._ring: Deque[Tuple[float, object]] = deque(
            maxlen=max(1, int(self.s.pre_seconds * self.s.fps))
        )
        self._recorders: List[_Recorder] = []
        self._last_by_kind: Dict[str, float] = {}

    # Chamado a cada frame processado (com as anotações desenhadas).
    def push_frame(self, ts: float, frame) -> None:
        self._ring.append((ts, frame))
        for rec in list(self._recorders):
            rec.writer.write(frame)
            if ts >= rec.end_ts:
                self._finish(rec)

    def trigger(self, alert: Alert, frame) -> bool:
        last = self._last_by_kind.get(alert.kind, 0.0)
        if alert.ts - last < self.s.cooldown_seconds:
            return False
        self._last_by_kind[alert.kind] = alert.ts

        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(alert.ts))
        base = os.path.join(self.s.clips_dir, f"{stamp}-{alert.kind}")
        cv2.imwrite(base + ".jpg", frame)

        h, w = frame.shape[:2]
        writer = cv2.VideoWriter(
            base + ".mp4", cv2.VideoWriter_fourcc(*"mp4v"), self.s.fps, (w, h)
        )
        for _, past in self._ring:
            writer.write(past)
        caption = f"⚠️ {alert.message}\n{time.strftime('%d/%m %H:%M:%S', time.localtime(alert.ts))}"
        self._recorders.append(
            _Recorder(base + ".mp4", writer, alert.ts + self.s.post_seconds, alert, caption)
        )
        log.warning("ALERTA %s: %s", alert.kind, alert.message)
        self._telegram(caption, photo=base + ".jpg")
        return True

    def _finish(self, rec: _Recorder) -> None:
        rec.writer.release()
        self._recorders.remove(rec)
        self._telegram(rec.caption, video=rec.path)

    def close(self) -> None:
        for rec in list(self._recorders):
            self._finish(rec)

    # ---- Telegram (em thread para não travar o processamento de vídeo) -------
    def _telegram(self, text: str, photo: Optional[str] = None, video: Optional[str] = None):
        if not (self.s.telegram_token and self.s.telegram_chat_id):
            return
        threading.Thread(
            target=self._telegram_send, args=(text, photo, video), daemon=True
        ).start()

    def _telegram_send(self, text: str, photo: Optional[str], video: Optional[str]) -> None:
        base = f"https://api.telegram.org/bot{self.s.telegram_token}"
        try:
            if photo:
                with open(photo, "rb") as fh:
                    requests.post(
                        f"{base}/sendPhoto",
                        data={"chat_id": self.s.telegram_chat_id, "caption": text},
                        files={"photo": fh},
                        timeout=30,
                    )
            elif video:
                with open(video, "rb") as fh:
                    requests.post(
                        f"{base}/sendVideo",
                        data={"chat_id": self.s.telegram_chat_id, "caption": "Clipe: " + text},
                        files={"video": fh},
                        timeout=120,
                    )
        except Exception:  # rede fora do ar não pode derrubar o monitor
            # Não loga a exceção completa: a URL contém o token do bot.
            log.error("Falha ao enviar para o Telegram")
