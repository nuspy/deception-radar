"""Dove guarda una persona: direzione e «verso la telecamera» su dati sintetici con risposta nota."""
from __future__ import annotations

import numpy as np

from radar.store import FaceLog
from radar.video import gaze
from radar.video.face import FaceObs


def _log(gazes, poses) -> FaceLog:
    """Un registro con una persona (id 0) e gli sguardi/pose dati, un fotogramma ogni 0.1 s."""
    log = FaceLog()
    for i, (gz, po) in enumerate(zip(gazes, poses)):
        f = FaceObs(lm=np.zeros((478, 3), np.float32), bs=np.zeros(52, np.float32),
                    pose=np.array(po, np.float32), bbox=np.array([0.4, 0.3, 0.6, 0.7], np.float32),
                    gaze=np.array(gz, np.float32), track=0, person=0)
        log.add(i * 0.1, [f])
    return log


def test_looking_at_camera_is_recognized():
    n = 60
    log = _log([(0.0, 0.0)] * n, [(0.0, 0.0, 0.0)] * n)
    s = gaze.summary(gaze.looking(log, [0]), 0)
    assert s["facing"] == "the camera" and s["at_camera"] and s["away_share"] < 0.05


def test_head_turned_right_faces_off_to_the_right():
    n = 60
    log = _log([(0.0, 0.0)] * n, [(28.0, 0.0, 0.0)] * n)  # testa girata a destra dell'immagine
    s = gaze.summary(gaze.looking(log, [0]), 0)
    assert "right" in s["facing"] and not s["at_camera"]


def test_a_glance_aside_is_flagged_but_rare():
    n = 80
    g = [(0.0, 0.0)] * n
    for i in range(30, 40):  # un'occhiata a sinistra per un secondo
        g[i] = (-1.2, 0.0)
    log = _log(g, [(0.0, 0.0, 0.0)] * n)
    view = gaze.looking(log, [0])
    s = gaze.summary(view, 0)
    assert s["facing"] == "the camera" and 0.0 < s["away_share"] < 0.4
    assert any("left" in g["label"] for g in view if g["away"])
