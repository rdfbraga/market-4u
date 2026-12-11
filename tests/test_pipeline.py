"""Pipeline completo com um detector falso: pessoa anda e cruza a linha da porta."""
import numpy as np
import pytest

from market4u.detector import Detection
from market4u.geometry import LineCounter
from market4u.main import process_frame
from market4u.rules import RuleEngine, RulesConfig

W, H = 640, 480


class FakeTracker:
    """Pessoa 7 caminha de cima (y=100) para baixo (y=400) na vertical."""

    def __init__(self, ys):
        self.ys = iter(ys)

    def track(self, frame):
        y = next(self.ys)
        return [Detection(7, (300, y - 150, 340, y))]  # pé em y


def run(ys, engine):
    counter = LineCounter((0.0, 0.5), (1.0, 0.5), inside_sign=1)
    tracker = FakeTracker(ys)
    frame = np.zeros((H, W, 3), dtype=np.uint8)
    alerts = []
    for i in range(len(ys)):
        alerts += process_frame(frame, tracker, counter, engine, now=1000.0 + i)
    return alerts


@pytest.fixture
def engine():
    return RuleEngine(RulesConfig(occupancy_alert_after_seconds=9999), clock=lambda: 1000.0)


def test_entra_e_sai_pagando_nao_gera_alerta(engine):
    engine.on_event({"type": "session_start", "session_id": "s"})
    ida = [100, 150, 400]          # cruza para "dentro"
    engine.on_event({"type": "session_end", "session_id": "s"})
    volta = [400, 150, 100]        # cruza para "fora"
    assert run(ida + volta, engine) == []
    assert engine.state()["inside"] == 0


def test_sai_sem_pagar_gera_alerta(engine):
    alerts = run([100, 150, 400, 150, 100], engine)
    assert [a.kind for a in alerts] == ["exit_without_payment"]
