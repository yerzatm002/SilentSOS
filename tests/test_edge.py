import threading
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from backend.evidence import FrameBuffer, sample_frames, write_clip
from backend.gesture import GestureTimer, open_palm
from backend.runtime import Runtime


def test_six_seconds_release_latch_and_restart():
    timer = GestureTimer()
    fired = [n for n in range(91) if timer.update(n / 10, True)]
    assert fired == [60]
    timer.update(9.2, False)
    assert timer.latched
    timer.update(9.31, False)
    assert not timer.latched
    assert [n for n in range(100, 171) if timer.update(n / 10, True)] == [160]


def test_five_second_wave_and_tracking_gap():
    timer = GestureTimer()
    assert not any(timer.update(n / 10, True) for n in range(51))
    assert not timer.update(5.31, True)
    assert timer.seconds == 0
    timer.update(5.51, False)
    timer.update(5.60, True)
    assert timer.seconds == pytest.approx(.29)


@pytest.mark.parametrize("mirror,side", [(False, "Left"), (True, "Right")])
def test_palm_orientation_and_finger_curl(mirror, side):
    xy = [(0.5, 0.85), (0.62, 0.77), (0.7, 0.72), (0.77, 0.66), (0.84, 0.60)]
    for x in (0.63, 0.53, 0.43, 0.33):
        xy.extend((x, y) for y in (0.58, 0.45, 0.35, 0.23))
    points = [SimpleNamespace(x=1 - x if mirror else x, y=y) for x, y in xy]
    assert open_palm(points, 640, 480, side)
    assert not open_palm(points, 640, 480, "Left" if mirror else "Right")
    points[8].y = .59
    assert not open_palm(points, 640, 480, side)


def test_bounded_buffer_and_early_trigger():
    buffer = FrameBuffer()
    for i in range(500):
        buffer.append(i / 10, bytes([i % 256]))
    frames = buffer.since(32.9)
    assert len(buffer.frames) <= 221
    assert frames[0][0] == 32.9
    assert sample_frames(frames)[-1][0] == 17
    assert sample_frames(frames)[0][0] == 0


def test_browser_clip_and_resampling(tmp_path):
    pytest.importorskip("imageio_ffmpeg")
    frame = np.zeros((61, 93, 3), dtype=np.uint8)
    good, compressed = cv2.imencode(".jpg", frame)
    assert good
    path = tmp_path / "example.mp4"
    write_clip(path, [(0, compressed.tobytes()), (1, compressed.tobytes())])
    assert b"avc1" in path.read_bytes()
    cap = cv2.VideoCapture(str(path))
    try:
        assert cap.read()[0]
        assert cap.get(cv2.CAP_PROP_FRAME_COUNT) == 13
        assert cap.get(cv2.CAP_PROP_FPS) == pytest.approx(12)
    finally:
        cap.release()


def test_alert_and_evidence_independent_of_blocked_inference(tmp_path, monkeypatch):
    confirmed, evidence, analysis, clip_bounds = [], [], [], []
    blocked = threading.Event()
    encoded = threading.Event()

    def fake_scene(frames, model):
        blocked.wait(timeout=3)
        raise RuntimeError("model unavailable")

    def save_clip(path, frames):
        clip_bounds.append((frames[0][0], frames[-1][0]))
        encoded.set()

    monkeypatch.setattr("backend.analysis.analyze_scene", fake_scene)
    monkeypatch.setattr("backend.runtime.write_clip", save_clip)
    service = Runtime(tmp_path, lambda _: None, lambda *x: confirmed.append(x),
                      lambda *x: evidence.append(x), lambda *x: analysis.append(x))
    service.directory.mkdir()
    try:
        for i in range(451):
            service._frame(i / 10, b"jpeg fixture", i >= 200)
        assert len(confirmed) == 1
        assert encoded.wait(2)
        assert clip_bounds == [(5, 41)]
    finally:
        blocked.set()
        service.stop()
    assert evidence == [(confirmed[0][0], True)]
    assert [stage for _, stage, _, _ in analysis] == ["failed", "failed"]
