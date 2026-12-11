"""Loop principal: câmera -> detector -> linha da porta -> regras -> alertas."""
from __future__ import annotations

import argparse
import logging
import os
import time
from typing import List, Optional

import cv2

from .alerts import AlertManager, AlertSettings
from .config import load_config
from .detector import Detection, Tracker
from .events_server import make_server, serve_in_thread
from .geometry import LineCounter
from .rules import Alert, RuleEngine, RulesConfig
from .stream import LatestFrameReader, is_live_source, read_file

log = logging.getLogger("market4u")


def process_frame(
    frame, tracker: Tracker, counter: LineCounter, engine: RuleEngine, now: float
) -> List[Alert]:
    """Um passo do pipeline. Separado do I/O para ser testável."""
    h, w = frame.shape[:2]
    alerts: List[Alert] = []
    for det in tracker.track(frame):
        fx, fy = det.foot_point
        direction = counter.update(det.track_id, (fx / w, fy / h), now)
        if direction:
            log.info("track %s cruzou: %s", det.track_id, direction)
            alert = engine.on_crossing(direction, det.track_id)
            if alert:
                alerts.append(alert)
    alerts.extend(engine.tick())
    return alerts


def draw_overlay(frame, detections: List[Detection], counter: LineCounter, engine: RuleEngine):
    h, w = frame.shape[:2]
    p1 = (int(counter.p1[0] * w), int(counter.p1[1] * h))
    p2 = (int(counter.p2[0] * w), int(counter.p2[1] * h))
    cv2.line(frame, p1, p2, (0, 215, 255), 2)
    for d in detections:
        x1, y1, x2, y2 = map(int, d.box)
        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 200, 0), 2)
        cv2.putText(frame, f"#{d.track_id}", (x1, max(15, y1 - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 200, 0), 2)
    st = engine.state()
    text = f"dentro:{st['inside']} sessoes:{st['active_sessions']}"
    cv2.putText(frame, text, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    return frame


class _TrackerWithCache:
    """Guarda as últimas detecções para o overlay sem rodar o modelo duas vezes."""

    def __init__(self, inner: Tracker) -> None:
        self.inner = inner
        self.last: List[Detection] = []

    def track(self, frame) -> List[Detection]:
        self.last = self.inner.track(frame)
        return self.last


def build(cfg: dict):
    r = cfg.get("rules", {})
    engine = RuleEngine(
        RulesConfig(
            exit_grace_seconds=r.get("exit_grace_seconds", 120),
            people_per_session=r.get("people_per_session", 1),
            occupancy_tolerance=r.get("occupancy_tolerance", 0),
            occupancy_alert_after_seconds=r.get("occupancy_alert_after_seconds", 45),
        )
    )
    ln = cfg["line"]
    counter = LineCounter(
        tuple(ln["p1"]), tuple(ln["p2"]),
        inside_sign=ln.get("inside_sign", 1), margin=ln.get("margin", 0.02),
    )
    a = cfg.get("alerts", {})
    tg = a.get("telegram", {}) or {}
    alerts = AlertManager(
        AlertSettings(
            clips_dir=a.get("clips_dir", "alerts"),
            pre_seconds=a.get("pre_seconds", 8),
            post_seconds=a.get("post_seconds", 6),
            cooldown_seconds=a.get("cooldown_seconds", 30),
            fps=cfg.get("detector", {}).get("target_fps", 10),
            telegram_token=tg.get("bot_token", ""),
            telegram_chat_id=str(tg.get("chat_id", "")),
        )
    )
    return engine, counter, alerts


def run(config_path: str, show: bool = False, source: Optional[str] = None) -> None:
    cfg = load_config(config_path)
    source = source or cfg["camera"]["source"]
    if not source:
        raise SystemExit("Defina camera.source (ou CAMERA_RTSP_URL) no config.")
    engine, counter, alerts = build(cfg)

    from .detector import YoloTracker  # import tardio

    d = cfg.get("detector", {})
    tracker = _TrackerWithCache(
        YoloTracker(d.get("model", "yolov8n.pt"), d.get("confidence", 0.4), d.get("imgsz", 640))
    )

    es = cfg.get("events_server", {})
    server = make_server(
        engine, es.get("host", "127.0.0.1"), es.get("port", 8765), es.get("token") or None
    )
    serve_in_thread(server)
    log.info("Servidor de eventos em %s:%s", *server.server_address[:2])

    min_interval = 1.0 / d.get("target_fps", 10)
    live = is_live_source(source)
    reader = LatestFrameReader(source).start() if live else None
    frames = None if live else read_file(source)
    last_index, last_run = 0, 0.0

    try:
        while True:
            if live:
                frame, last_index = reader.read(last_index)
                if frame is None:
                    time.sleep(0.01)
                    continue
            else:
                frame = next(frames, None)
                if frame is None:
                    break
            now = time.time()
            if now - last_run < min_interval:
                continue
            last_run = now

            new_alerts = process_frame(frame, tracker, counter, engine, now)
            view = draw_overlay(frame, tracker.last, counter, engine)
            alerts.push_frame(now, view)
            for al in new_alerts:
                alerts.trigger(al, view)
            if show:
                cv2.imshow("market-4u", view)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    except KeyboardInterrupt:
        pass
    finally:
        if reader:
            reader.stop()
        server.shutdown()
        alerts.close()
        cv2.destroyAllWindows()


def main() -> None:
    ap = argparse.ArgumentParser(prog="market4u")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--show", action="store_true", help="mostra a janela (calibrar a linha)")
    ap.add_argument("--source", help="sobrescreve camera.source (ex.: arquivo .mp4 gravado)")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if not os.path.exists(args.config):
        raise SystemExit(f"{args.config} não encontrado. Copie config.example.yaml.")
    run(args.config, args.show, args.source)


if __name__ == "__main__":
    main()
