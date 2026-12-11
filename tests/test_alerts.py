import os

import numpy as np

from market4u.alerts import AlertManager, AlertSettings
from market4u.rules import Alert


def frame():
    return np.zeros((120, 160, 3), dtype=np.uint8)


def test_gera_foto_e_clipe_com_pre_e_pos(tmp_path):
    m = AlertManager(AlertSettings(clips_dir=str(tmp_path), pre_seconds=2, post_seconds=1, fps=5))
    for i in range(10):
        m.push_frame(100.0 + i * 0.2, frame())
    assert m.trigger(Alert("exit_without_payment", "teste", 102.0), frame())
    for i in range(8):  # passa de 1 s de pós-evento -> fecha o arquivo
        m.push_frame(102.2 + i * 0.2, frame())
    files = sorted(os.listdir(tmp_path))
    assert any(f.endswith(".jpg") for f in files)
    mp4 = [f for f in files if f.endswith(".mp4")]
    assert mp4 and os.path.getsize(tmp_path / mp4[0]) > 0


def test_cooldown_evita_spam(tmp_path):
    m = AlertManager(AlertSettings(clips_dir=str(tmp_path), cooldown_seconds=30))
    a = Alert("exit_without_payment", "x", 100.0)
    assert m.trigger(a, frame())
    assert not m.trigger(Alert("exit_without_payment", "x", 110.0), frame())
    assert m.trigger(Alert("occupancy_mismatch", "y", 110.0), frame())  # tipo diferente
    assert m.trigger(Alert("exit_without_payment", "x", 131.0), frame())
    m.close()
