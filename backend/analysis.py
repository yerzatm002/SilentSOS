"""Local visual observations from sampled evidence. No model is on the alert path."""
import base64
import json
import math
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from time import perf_counter
from typing import Literal

import cv2
import numpy as np
from pydantic import BaseModel, ConfigDict


class AnalysisError(RuntimeError):
    pass


class VisualObservation(BaseModel):
    """Constrain visible claims before composing any operator-facing text."""
    model_config = ConfigDict(extra="forbid")
    people: Literal["none visible", "one visible", "multiple visible", "unclear"]
    posture: Literal["upright", "seated", "lying on the ground", "unclear"]
    setting: Literal["indoors", "outdoors", "unclear"]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
PROMPT = (
    "Look at these camera images, shown in chronological order. Describe only what is visible. "
    "Return JSON with people (none visible, one visible, multiple visible, unclear), "
    "posture (upright, seated, lying on the ground, unclear), setting (indoors, outdoors, unclear). "
    "Use unclear for obscured or ambiguous features. Count people in one view, not across panels."
)


def _request(path, payload, timeout):
    request = urllib.request.Request(
        "http://127.0.0.1:11434/api/" + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with _LOCAL.open(request, timeout=timeout) as response:
            data = json.loads(response.read(256 * 1024))
        if not isinstance(data, dict) or data.get("error"):
            raise AnalysisError("Ollama returned an invalid response.")
        return data
    except urllib.error.HTTPError as error:
        raise AnalysisError(f"Local Ollama {path} returned HTTP {error.code}. Check the installed vision model.") from error
    except (OSError, ValueError) as error:
        raise AnalysisError("Local Ollama is unavailable or exceeded its time limit.") from error


def local_model_info(model):
    if not re.fullmatch(r"[a-zA-Z0-9._:/-]{1,128}", model) or "cloud" in model.lower():
        raise AnalysisError("Select an installed local vision model.")
    info = _request("show", {"model": model}, 5)
    if info.get("remote_model") or info.get("remote_host") or "vision" not in (info.get("capabilities") or []):
        raise AnalysisError("The selected model must have local vision weights.")
    return info


def _contact_sheet(frames):
    if not frames:
        raise AnalysisError("No evidence frames are available.")
    indices = np.linspace(0, len(frames) - 1, min(8, len(frames)), dtype=int)
    times, tiles = [], []
    for i in indices:
        offset, jpeg = frames[i]
        if not math.isfinite(offset) or offset < 0 or (times and offset < times[-1]):
            raise AnalysisError("Invalid evidence timeline.")
        image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR) if jpeg else None
        if image is None:
            raise AnalysisError("Unable to decode evidence frame.")
        h, w = image.shape[:2]
        scale = min(256 / w, 192 / h)
        scaled = cv2.resize(image, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA)
        tile = np.zeros((192, 256, 3), np.uint8)
        top, left = (192 - scaled.shape[0]) // 2, (256 - scaled.shape[1]) // 2
        tile[top:top + scaled.shape[0], left:left + scaled.shape[1]] = scaled
        tiles.append(tile)
        times.append(round(float(offset), 3))
    cols = min(3, len(tiles))
    while len(tiles) % cols:
        tiles.append(np.zeros_like(tiles[0]))
    sheet = np.vstack([np.hstack(tiles[i:i + cols]) for i in range(0, len(tiles), cols)])
    ok, encoded = cv2.imencode(".jpg", sheet, [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not ok:
        raise AnalysisError("Unable to encode visual evidence.")
    return base64.b64encode(encoded).decode("ascii"), times


@dataclass
class Inference:
    analysis: dict
    observations: dict
    elapsed_s: float
    prompt_tokens: int | None
    generated_tokens: int | None
    load_ns: int | None


def infer(frames, model=None):
    started = perf_counter()
    model = model or os.getenv("SILENTSOS_MODEL", "moondream")
    local_model_info(model)
    image, times = _contact_sheet(frames)
    response = _request("generate", {
        "model": model, "images": [image], "prompt": PROMPT, "stream": False,
        "format": VisualObservation.model_json_schema(), "keep_alive": "5m",
        "options": {"temperature": 0, "seed": 7, "num_predict": 96, "num_ctx": 2048},
    }, 90)
    if response.get("done") is not True:
        raise AnalysisError("Local inference stopped before completion.")
    try:
        view = VisualObservation.model_validate_json(response["response"])
    except (KeyError, ValueError, TypeError) as error:
        raise AnalysisError("Local model output failed observation validation.") from error
    people = {"none visible": "The model could not see a person", "one visible": "One person appears visible",
              "multiple visible": "Multiple people appear visible", "unclear": "The number of people is unclear"}
    lines = [people[view.people] + "."]
    has_person = view.people in ("one visible", "multiple visible")
    if has_person and view.posture != "unclear":
        lines.append(f"A person appears {view.posture}.")
    if view.setting != "unclear":
        lines.append(f"The setting appears to be {view.setting}.")
    analysis = {
        "category": "person on ground" if has_person and view.posture == "lying on the ground" else "unknown emergency",
        "description": " ".join(lines),
        "uncertainty": "Sampled frames can miss movement or obscure posture. Review the clip to assess the request.",
        "evidence_seconds": times,
    }
    return Inference(analysis, view.model_dump(), perf_counter() - started, response.get("prompt_eval_count"),
                     response.get("eval_count"), response.get("load_duration"))


def analyze_scene(frames, model=None):
    return infer(frames, model).analysis
