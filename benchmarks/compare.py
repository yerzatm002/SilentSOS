"""Replay one decoded file through periodic and event-triggered scene analysis."""
import argparse
import hashlib
import json
import platform
import statistics
import subprocess
import tempfile
import threading
from time import perf_counter
from pathlib import Path

import cv2
import numpy as np
import psutil

from backend.analysis import AnalysisError, _request, infer, local_model_info


def fixture(path):
    """48 seconds of illustrated room footage; person appears at 16–38 s."""
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 4, (320, 240))
    if not writer.isOpened():
        raise RuntimeError("Cannot create the benchmark MJPEG file")
    try:
        for i in range(48 * 4):
            image = np.full((240, 320, 3), (205, 217, 215), np.uint8)
            cv2.rectangle(image, (0, 170), (319, 239), (133, 149, 151), -1)
            cv2.rectangle(image, (16, 23), (89, 93), (160, 115, 77), 5)
            cv2.line(image, (52, 23), (52, 93), (160, 115, 77), 3)
            cv2.rectangle(image, (222, 129), (303, 145), (73, 92, 102), -1)
            for x in [226, 294]:
                cv2.line(image, (x, 145), (x, 178), (73, 92, 102), 4)
            if 16 <= i / 4 < 38:
                x = 138 + int(5 * np.sin(i / 10))
                skin = (115, 160, 198)
                cv2.circle(image, (x, 69), 15, skin, -1, cv2.LINE_AA)
                cv2.rectangle(image, (x-14, 86), (x+14, 141), (118, 89, 55), -1)
                for side in (-1, 1):
                    cv2.line(image, (x + side*8, 139), (x + side*13, 184), (70, 65, 60), 10)
                    end_y = 63 if side == 1 and 18 <= i/4 <= 26 else 132
                    cv2.line(image, (x + side*14, 91), (x + side*29, end_y), skin, 7)
            writer.write(image)
    finally:
        writer.release()


class Monitor:
    """Sample combined client/Ollama working sets and total first-GPU memory."""
    def __init__(self):
        self.stop = threading.Event()
        self.ram, self.vram = [], []
        self.thread = threading.Thread(target=self.sample, daemon=True)

    def sample(self):
        while True:
            total = psutil.Process().memory_info().rss
            processes = list(psutil.process_iter(["name", "ppid", "memory_info"]))
            ollama_pids = {p.pid for p in processes if any(name in (p.info["name"] or "").lower() for name in ("ollama", "llama-server"))}
            # Include runners nested more than one process below Ollama.
            while True:
                child_pids = {p.pid for p in processes if p.info["ppid"] in ollama_pids}
                if child_pids <= ollama_pids:
                    break
                ollama_pids.update(child_pids)
            for proc in processes:
                try:
                    if proc.pid != psutil.Process().pid and proc.pid in ollama_pids and proc.info["memory_info"]:
                        total += proc.info["memory_info"].rss
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
            self.ram.append(round(total / 2**20, 1))
            try:
                out = subprocess.check_output(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                              text=True, timeout=4, stderr=subprocess.DEVNULL)
                self.vram.append(int(out.splitlines()[0]))
            except (OSError, ValueError, subprocess.SubprocessError, IndexError):
                pass
            if self.stop.wait(.5):
                return


def sample(cap, fps, start, end):
    last = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) - 1
    frames = []
    indices = np.linspace(round(start * fps), min(last, round(end * fps)), 8)
    for frame_index in np.unique(np.rint(indices).astype(int)):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(frame_index))
        ok, image = cap.read()
        if not ok:
            raise RuntimeError(f"Unable to decode video frame {frame_index}")
        ok, jpeg = cv2.imencode(".jpg", image)
        if not ok:
            raise RuntimeError("Unable to encode sample")
        frames.append((frame_index / fps, jpeg.tobytes()))
    return frames


def run(cap, fps, windows, model, annotated):
    # Each arm starts from a cold model. Request has no images or prompt.
    _request("generate", {"model": model, "keep_alive": 0, "stream": False}, 90)
    monitor = Monitor()
    monitor.thread.start()
    rows = []
    try:
        for start, end in windows:
            frames = sample(cap, fps, start, end)
            row = {"window_s": [start, end], "sample_s": [t for t, _ in frames]}
            attempted_at = perf_counter()
            try:
                result = infer(frames, model)
                row.update({"latency_s": round(result.elapsed_s, 3), "prompt_tokens": result.prompt_tokens,
                            "generated_tokens": result.generated_tokens, "observations": result.observations,
                            "model_load_s": None if result.load_ns is None else round(result.load_ns / 1e9, 3)})
                if annotated:
                    expected = any(16 <= t < 38 for t, _ in frames)
                    labels = ["one visible"] if expected else ["none visible"]
                    row.update(expected_people=labels[0], exact_people_match=result.observations["people"] in labels)
            except AnalysisError as exc:
                row["error"] = str(exc)
            finally:
                row["attempt_latency_s"] = round(perf_counter() - attempted_at, 3)
            rows.append(row)
    finally:
        monitor.stop.set()
        monitor.thread.join()
    valid = [r for r in rows if "observations" in r]
    return {"attempts": len(rows), "valid_responses": len(valid),
            "failed_responses": len(rows) - len(valid),
            "total_attempt_latency_s": round(sum(r["attempt_latency_s"] for r in rows), 3),
            "token_totals_scope": "successful responses only; failed call usage is unknown",
            "median_success_latency_s": statistics.median(r["latency_s"] for r in valid) if valid else None,
            "total_success_latency_s": round(sum(r["latency_s"] for r in valid), 3) if valid else None,
            "prompt_tokens": sum(r["prompt_tokens"] for r in valid) if valid and all(r["prompt_tokens"] is not None for r in valid) else None,
            "generated_tokens": sum(r["generated_tokens"] for r in valid) if valid and all(r["generated_tokens"] is not None for r in valid) else None,
            "peak_working_set_mib": max(monitor.ram, default=None), "peak_device_vram_mib": max(monitor.vram, default=None),
            "exact_people_matches": sum(r["exact_people_match"] for r in valid) if annotated else None, "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path)
    parser.add_argument("--confirmed-at", type=float, default=24)
    parser.add_argument("--period", type=float, default=8)
    parser.add_argument("--model", default="moondream")
    parser.add_argument("--out", type=Path, default=Path("benchmarks/results.json"))
    args = parser.parse_args()
    info = local_model_info(args.model)
    with tempfile.TemporaryDirectory() as temp:
        path = args.video or Path(temp) / "room.avi"
        if not args.video:
            fixture(path)
        cap = cv2.VideoCapture(str(path))
        try:
            fps = cap.get(cv2.CAP_PROP_FPS)
            if not cap.isOpened() or fps <= 0:
                parser.error("Provide readable video footage with an FPS.")
            duration = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps
            if not (0 < args.period <= duration and 0 <= args.confirmed_at < duration):
                parser.error("Period and event must fall within footage.")
            periodic = [(max(0, end - 21), end) for end in np.arange(args.period, duration + 1e-6, args.period)]
            clip_start = max(0, args.confirmed_at - 21)
            event = [(clip_start, args.confirmed_at), (clip_start, min(duration, args.confirmed_at + 15))]
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            try:
                gpu = subprocess.check_output(["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
                                               "--format=csv,noheader"], text=True, timeout=4).strip()
            except (OSError, subprocess.SubprocessError):
                gpu = None
            result = {"source": path.name, "synthetic": not bool(args.video), "fps": fps, "duration_s": duration,
                      "sha256": digest, "installed_ram_gib": round(psutil.virtual_memory().total / 2**30, 2),
                      "gpu": gpu, "python": platform.python_version(),
                      "model": args.model, "model_details": info.get("details"), "platform": platform.platform(),
                      "ollama": subprocess.check_output(["ollama", "--version"], text=True).strip(),
                      "trigger_annotation_s": args.confirmed_at, "period_s": args.period}
            for name, windows in [("periodic", periodic), ("event", event)]:
                result[name] = run(cap, fps, windows, args.model, not args.video)
                print(name, result[name]["valid_responses"], "/", len(windows), flush=True)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        finally:
            cap.release()


if __name__ == "__main__":
    main()
