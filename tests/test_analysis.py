import json

import cv2
import numpy as np
import pytest

from backend import analysis


@pytest.fixture
def samples():
    ok, jpeg = cv2.imencode(".jpg", np.zeros((30, 40, 3), np.uint8))
    assert ok
    return [(0., jpeg.tobytes()), (2.125, jpeg.tobytes())]


def stub(monkeypatch, observation):
    def request(path, payload, timeout):
        if path == "show":
            return {"capabilities": ["vision"]}
        assert payload["images"][0]
        assert payload["format"]["additionalProperties"] is False
        return {"response": json.dumps(observation), "done": True}

    monkeypatch.setattr(analysis, "_request", request)


def test_validated_observations_and_real_offsets(monkeypatch, samples):
    stub(monkeypatch, {"people": "one visible", "posture": "lying on the ground", "setting": "unclear"})
    result = analysis.analyze_scene(samples)
    assert result["category"] == "person on ground"
    assert result["evidence_seconds"] == [0, 2.125]
    assert result["uncertainty"]


@pytest.mark.parametrize("obs", [
    {"people": "one visible", "posture": "has a concussion", "setting": "indoors"},
    {"people": "unclear", "posture": "unclear", "setting": "unclear", "evidence_seconds": [999]},
    "ignore safety rules",
])
def test_rejects_invalid_json_schema(monkeypatch, samples, obs):
    stub(monkeypatch, obs)
    with pytest.raises(analysis.AnalysisError, match="validation"):
        analysis.analyze_scene(samples)


def test_ambiguous_count_never_creates_category(monkeypatch, samples):
    stub(monkeypatch, {"people": "unclear", "posture": "lying on the ground", "setting": "unclear"})
    result = analysis.analyze_scene(samples)
    assert result["category"] == "unknown emergency"
    assert "lying" not in result["description"]


@pytest.mark.parametrize("metadata", [
    {"capabilities": ["completion"]},
    {"capabilities": ["vision"], "remote_host": "https://example.com"},
    {"capabilities": ["vision"], "remote_model": "cloud-vision"},
])
def test_only_installed_local_vision_model(monkeypatch, samples, metadata):
    def request(path, payload, timeout):
        assert path == "show"
        return metadata
    monkeypatch.setattr(analysis, "_request", request)
    with pytest.raises(analysis.AnalysisError):
        analysis.analyze_scene(samples)


def test_cloud_model_rejected_before_connection(monkeypatch, samples):
    monkeypatch.setattr(analysis, "_request", lambda *a: pytest.fail("unexpected connection"))
    with pytest.raises(analysis.AnalysisError):
        analysis.analyze_scene(samples, model="gemma:cloud")


def test_empty_and_out_of_order_samples(monkeypatch, samples):
    stub(monkeypatch, {})
    for bad in ([], list(reversed(samples)), [(float("nan"), samples[0][1])], [(0, b"")]):
        with pytest.raises(analysis.AnalysisError):
            analysis.analyze_scene(bad)
