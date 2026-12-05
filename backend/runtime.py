"""Single-camera pipeline. Capture owns the rolling buffer and pending windows."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from io import BytesIO
import logging
import math
import os
from pathlib import Path
import threading
import time
import uuid

from .evidence import FrameBuffer, sample_frames, write_clip
from .gesture import GestureController, HandDetector
from .pose import PoseProcess, WelfareTracker

log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _focoos_model(folder):
    from focoos import ModelManager
    directory = Path(folder).resolve(strict=True)
    if not directory.is_dir():
        raise ValueError("Expected a Focoos local model directory")
    return ModelManager.get(str(directory))


def _limited_observations(folder, frames):
    from PIL import Image
    offset, jpeg = frames[-1]
    with Image.open(BytesIO(jpeg)) as image:
        detections = _focoos_model(folder).infer(image.convert("RGB"), threshold=0.65)
    labels = sorted({str(d.label) for d in detections.detections if d.label})
    description = "Focoos object labels: " + (", ".join(labels) if labels else "none above threshold")
    return {"category": "unknown emergency", "description": description,
            "uncertainty": "Single-frame object detections only. Circumstances are unknown.",
            "evidence_seconds": [offset]}


@dataclass
class Recording:
    id: str
    end: float
    frames: list
    analyze: bool


class Runtime:
    def __init__(self, data_dir, on_status, on_confirm, on_evidence, on_analysis):
        self.directory = Path(data_dir) / "evidence"
        self.on_status, self.on_confirm = on_status, on_confirm
        self.on_evidence, self.on_analysis = on_evidence, on_analysis
        self.video = os.getenv("SILENTSOS_VIDEO", "")
        self.camera_id = os.getenv("SILENTSOS_CAMERA_ID", "CAM-01")
        self.model = os.getenv("SILENTSOS_MODEL", "moondream")
        try:
            self.requested_hold = float(os.getenv("SILENTSOS_HOLD_SECONDS", "6"))
        except ValueError:
            self.requested_hold = 6.0
        if not 2 <= self.requested_hold <= 10: self.requested_hold = 6.0
        self.timer = GestureController(self.requested_hold)
        self.buffer = FrameBuffer(window=27)
        self.pose_enabled = os.getenv("SILENTSOS_ENABLE_POSE", "0") == "1"
        self.pose_status = "starting" if self.pose_enabled else "disabled"
        self.pose_detail = "Waiting for local RTMO" if self.pose_enabled else "Start with -EnablePose to enable experimental checks"
        self.pose_latency = None
        self.pose_people = None
        self.pose_preview = None
        self.pose_revision = 0
        self.pose = PoseProcess(os.getenv("SILENTSOS_POSE_PYTHON") or None) if self.pose_enabled else None
        self.pose_pool = ThreadPoolExecutor(1, thread_name_prefix="pose") if self.pose_enabled else None
        self.pose_future = None
        self.pose_timestamp = None
        self.pose_generation = 0
        self.pose_next = 0.0
        self.welfare = WelfareTracker()
        self.last_sos = None
        self.pending = []
        self.stop_event = threading.Event()
        self.latest = None
        self.thread = None
        self.ai = ThreadPoolExecutor(1, thread_name_prefix="scene")
        self.encode = ThreadPoolExecutor(1, thread_name_prefix="evidence")
        self.ai_slots = threading.BoundedSemaphore(3)
        self.encode_slots = threading.BoundedSemaphore(3)

    def start(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        self.thread = threading.Thread(target=self._run, name="capture", daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join()
        if self.pose:
            self.pose.close()
            self.pose_pool.shutdown(wait=True, cancel_futures=True)
        self.encode.shutdown(wait=True)
        self.ai.shutdown(wait=True)

    def configure_hold(self, seconds):
        # Capturing thread applies this between frames; in-flight latches survive.
        self.requested_hold = float(seconds)

    def latest_jpeg(self):
        return self.latest

    def latest_pose_jpeg(self):
        return self.pose_preview

    def _status(self, status, detail):
        self.on_status({"camera_id": self.camera_id, "camera_status": status,
                        "camera_detail": detail, "model": self.model,
                        "source_type": "replay" if self.video else "camera",
                        "gesture_seconds": round(self.timer.seconds, 3),
                        "latched": self.timer.latched,
                        "hold_seconds": self.requested_hold,
                        "gesture_phase": self.timer.phase,
                        "gesture_trigger": self.timer.last_trigger,
                        "pose_status": self.pose_status,
                        "pose_detail": self.pose_detail,
                        "pose_latency_ms": self.pose_latency,
                        "pose_people": self.pose_people, "pose_revision": self.pose_revision})

    def _analyze(self, record_id, samples, final):
        try:
            from .analysis import analyze_scene
            result = analyze_scene(samples, model=self.model)
            self.on_analysis(record_id, "complete" if final else "provisional", result, None)
        except Exception as exc:
            fallback = None
            message = str(exc) or type(exc).__name__
            folder = os.getenv("SILENTSOS_FOCOOS_MODEL")
            if folder:
                try:
                    fallback = _limited_observations(folder, samples)
                except Exception as fallback_exc:
                    message += "; Focoos unavailable: " + str(fallback_exc)
            self.on_analysis(record_id, "failed", fallback, message)
        finally:
            if final:
                self.ai_slots.release()

    def _encode(self, recording):
        success = False
        try:
            write_clip(self.directory / f"{recording.id}.mp4", recording.frames)
            success = True
        except Exception:
            log.exception("Evidence encoding failed for %s", recording.id)
        finally:
            self.encode_slots.release()
            self.on_evidence(recording.id, success)

    def _finish(self, record):
        if record.analyze:
            self.ai.submit(self._analyze, record.id, sample_frames(record.frames), True)
        if self.encode_slots.acquire(blocking=False):
            self.encode.submit(self._encode, record)
        else:
            self.on_evidence(record.id, False)

    def _frame(self, timestamp, jpeg, palm):
        self.latest = jpeg
        self.buffer.append(timestamp, jpeg)
        for recording in self.pending[:]:
            if timestamp <= recording.end + 1e-8:
                recording.frames.append((timestamp, jpeg))
            if timestamp >= recording.end:
                self._finish(recording)
                self.pending.remove(recording)
        self.timer.configure(self.requested_hold)
        trigger = self.timer.update(timestamp, palm)
        if trigger:
            self.last_sos = timestamp
            self._confirm(timestamp, jpeg, self.timer.onset, trigger)
        self._poll_pose(timestamp, jpeg)

    def _confirm(self, timestamp, jpeg, onset, trigger):
        incident = uuid.uuid4().hex
        self.on_confirm(incident, self.camera_id, datetime.now(timezone.utc).isoformat(), trigger)
        frames = self.buffer.since(onset - 15)
        record = Recording(incident, timestamp + 15, frames, self.ai_slots.acquire(blocking=False))
        self.pending.append(record)
        try:
            (self.directory / f"{incident}.jpg").write_bytes(jpeg)
        except OSError:
            log.exception("Could not save confirmation thumbnail")
        if record.analyze:
            self.ai.submit(self._analyze, record.id, sample_frames(frames), False)
        else:
            self.on_analysis(record.id, "failed", None, "Local analysis queue is full.")

    def _poll_pose(self, timestamp, jpeg):
        if not self.pose or self.pose_status == "failed":
            return
        if self.pose_future is not None and self.pose_future.done():
            future, (captured, generation) = self.pose_future, self.pose_timestamp
            self.pose_future = None
            try:
                result = future.result()
            except Exception as exc:
                self.pose_status = "failed"
                self.pose_detail = str(exc) or type(exc).__name__
                self.welfare.reset()
                self.pose_preview = None
                self.pose.close()
                return
            if generation == self.pose_generation:
                self.pose_status = "online"
                self.pose_latency = result["latency_ms"]
                self.pose_people = result["people"]
                if timestamp - captured <= 3:
                    self.pose_preview = result.get("preview")
                    self.pose_revision += 1
                    boxes = result["boxes"]
                    self.pose_detail = "Horizontal posture candidate; human review only" if boxes else "No horizontal candidate in sampled frame"
                    confirmed = self.welfare.update(captured, boxes)
                    if confirmed and not self.timer.latched and (self.last_sos is None or timestamp-self.last_sos > 10):
                        self._confirm(timestamp, jpeg, self.welfare.onset, "welfare_check")
                else:
                    self.welfare.reset()
                    self.pose_preview = None
                    self.pose_detail = "Pose result stale; no welfare alert"
        if self.pose_future is None and timestamp >= self.pose_next:
            self.pose_next = timestamp + 1.0
            self.pose_timestamp = (timestamp, self.pose_generation)
            self.pose_future = self.pose_pool.submit(self.pose.infer, jpeg)

    def _disconnect(self):
        self.latest = None
        self.timer.reset()
        self.buffer = FrameBuffer(window=27)
        self.welfare.reset()
        self.pose_preview = None
        if self.pose_enabled and self.pose_status != 'failed':
            self.pose_status = 'paused'
            self.pose_detail = 'Camera unavailable; pose checks paused'
        self.pose_generation += 1
        self.pose_next = 0.0
        self.last_sos = None
        for record in self.pending:
            self._finish(record)
        self.pending.clear()

    def _capture(self, detector):
        import cv2
        if self.video:
            source = Path(self.video).resolve(strict=True)
            cap = cv2.VideoCapture(str(source))
        else:
            index = int(os.getenv("SILENTSOS_CAMERA_INDEX", "0"))
            cap = cv2.VideoCapture(index, cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY)
        try:
            if not cap.isOpened():
                raise RuntimeError("Cannot open video source. Check the camera connection and permissions.")
            if not self.video:
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            fps = cap.get(cv2.CAP_PROP_FPS)
            if self.video and (not math.isfinite(fps) or fps <= 0):
                raise ValueError("Video replay requires a valid frame rate")
            start = time.monotonic()
            frame_index, next_sample, next_status = 0, 0.0, 0.0
            detail = "Recorded file replay" if self.video else "Local camera connected"
            while not self.stop_event.is_set():
                ok, frame = cap.read()
                if not ok:
                    if self.video:
                        return
                    raise RuntimeError("Camera disconnected. Reconnecting.")
                timestamp = frame_index / fps if self.video else time.monotonic()
                frame_index += 1
                if timestamp + 1e-8 < next_sample:
                    continue
                if self.video and self.stop_event.wait(max(0, start + timestamp - time.monotonic())):
                    return
                next_sample = timestamp + 1 / 12
                height, width = frame.shape[:2]
                scale = min(1.0, 640 / max(height, width))
                if scale < 1:
                    frame = cv2.resize(frame, (round(width * scale), round(height * scale)),
                                       interpolation=cv2.INTER_AREA)
                palm = detector.observe(frame)
                ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 78])
                if not ok:
                    raise RuntimeError("Could not encode camera frame")
                self._frame(timestamp, jpeg.tobytes(), palm)
                if timestamp >= next_status:
                    self._status("online", detail)
                    next_status = timestamp + 0.2
        finally:
            cap.release()

    def _run(self):
        self._status("starting", "Loading local hand tracker")
        try:
            detector = HandDetector()
        except Exception as exc:
            self._status("offline", f"Hand tracker unavailable: {exc}")
            return
        try:
            while not self.stop_event.is_set():
                message = "Replay finished" if self.video else "Monitoring stopped"
                try:
                    self._capture(detector)
                except Exception as exc:
                    message = str(exc) or type(exc).__name__
                finally:
                    self._disconnect()
                    self._status("offline", message)
                if self.video or self.stop_event.wait(2):
                    break
        finally:
            detector.close()
