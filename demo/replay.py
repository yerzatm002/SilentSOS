"""Create a labeled file replay or measure ten deterministic detector trials."""
import argparse
import json
import math
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "demo" / "assets"
FPS = 12


def load(name):
    image = cv2.imread(str(ASSETS / (name + ".jpg")))
    if image is None:
        raise FileNotFoundError(name)
    return image


def frame(image, t, variation=0):
    canvas = np.full((360, 480, 3), 249, dtype=np.uint8)
    if image is not None:
        if variation in (1, 3):
            image = cv2.flip(image, 1)
        height = 254 - 8 * variation
        width = round(height * image.shape[1] / image.shape[0])
        image = cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA)
        x = (480 - width) // 2 + round(12 * math.sin(t + variation))
        y = 55 + round(4 * math.cos(t + variation))
        canvas[y:y+height, x:x+width] = image
    cv2.putText(canvas, "SILENTSOS  /  FIXTURE REPLAY", (16, 25),
                cv2.FONT_HERSHEY_SIMPLEX, .5, (81, 80, 78), 1, cv2.LINE_AA)
    cv2.putText(canvas, f"{t:05.1f} s", (380, 335), cv2.FONT_HERSHEY_SIMPLEX,
                .5, (81, 80, 78), 1, cv2.LINE_AA)
    return canvas


def make_replay(path):
    palm, fist = load("palm"), load("testrock01-00")
    path.parent.mkdir(parents=True, exist_ok=True)
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), FPS, (480, 360))
    if not out.isOpened():
        raise OSError("MJPEG writer unavailable")
    try:
        for i in range(42 * FPS):
            t = i / FPS
            image = palm if 8 <= t < 10 or 18 <= t < 26 else fist if 2 <= t < 6 else None
            out.write(frame(image, t))
    finally:
        out.release()
    print(path)


def trials(path):
    from backend.gesture import GestureTimer, HandDetector
    rows = []
    names = ["palm"] * 5 + ["testrock01-00", "testrock03-00", "testscissors01-00",
                           "testscissors03-00", "testpaper02-00"]
    for index, name in enumerate(names):
        image = load(name)
        detector, timer = HandDetector(), GestureTimer()
        alerts, positive_frames = [], 0
        try:
            for i in range(8 * FPS):
                t = i / FPS
                detected = detector.detect(frame(image, t, index % 5))
                positive_frames += int(detected)
                if timer.update(t, detected):
                    alerts.append(round(t, 3))
        finally:
            detector.close()
        rows.append(dict(source=name, variant=index % 5, expected_alerts=int(index < 5),
                         alerts_s=alerts, positive_frames=positive_frames, total_frames=8*FPS))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"fps": FPS, "trials": rows}, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.trials:
        trials(args.out or ROOT / "benchmarks" / "gesture-trials.json")
    else:
        make_replay(args.out or ROOT / "data" / "demo-replay.avi")
