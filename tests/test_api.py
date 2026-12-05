import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app


class Station:
    def __init__(self, path, status, confirm, evidence, analysis):
        self.started = threading.Event()
        self.path = path
        self.status = status
        self.confirm = confirm
        self.evidence = evidence
        self.analysis = analysis

    def start(self):
        self.started.set()

    def stop(self):
        self.started.clear()

    def latest_jpeg(self):
        return None


@pytest.fixture
def station(tmp_path):
    instances = []

    def factory(*args):
        device = Station(*args)
        instances.append(device)
        return device

    with TestClient(create_app(factory, tmp_path)) as client:
        yield client, instances[0]


def trigger(device, key="case1"):
    device.confirm(key, "CAM-01", "2026-12-05T13:03:00+00:00")


def test_alert_is_durable_before_any_worker_result(station):
    client, device = station
    with client.websocket_connect("/events") as ws:
        trigger(device)
        event = ws.receive_json()
        assert event["type"] == "incident_created"
        assert event["data"]["status"] == "open"
        assert client.get("/incidents").json() == [event["data"]]
        device.analysis("case1", "failed", None, "Ollama is offline")
        failed = ws.receive_json()["data"]
        assert failed["analysis_error"] == "Ollama is offline"
        assert failed["status"] == "open"


def test_duplicate_and_transitions(station):
    client, device = station
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: trigger(device), range(8)))
    assert len(client.get("/incidents").json()) == 1
    url = "/incidents/case1"
    assert client.post(url + "/acknowledge").json()["status"] == "acknowledged"
    for action in ("simulate-dispatch", "simulate-dispatch", "acknowledge"):
        assert client.post(url + "/" + action).json()["status"] == "dispatched"


def test_evidence_and_late_callback_after_delete(station):
    client, device = station
    trigger(device)
    path = device.path / "evidence" / "case1.mp4"
    thumbnail = path.with_suffix(".jpg")
    path.write_bytes(b"0123456789")
    thumbnail.write_bytes(b"jpeg")
    url = "/incidents/case1"
    assert client.get(url + "/evidence").status_code == 404
    device.evidence("case1", True)
    part = client.get(url + "/evidence", headers={"Range": "bytes=3-5"})
    assert (part.status_code, part.content) == (206, b"345")
    assert part.headers["content-range"] == "bytes 3-5/10"
    assert client.get(url + "/evidence", headers={"Range": "bytes=20-"}).status_code == 416
    assert client.get(url + "/thumbnail").content == b"jpeg"
    assert client.delete(url).status_code == 204
    assert not path.exists() and not thumbnail.exists()
    path.write_bytes(b"late")
    device.evidence("case1", True)
    device.analysis("case1", "complete", {}, None)
    assert not path.exists()
    assert client.get(url).status_code == 404


def test_recovery_and_persistence(tmp_path):
    def device(*args):
        capture = Station(*args)
        trigger(capture)
        return capture

    with TestClient(create_app(device, tmp_path)) as client:
        assert client.post("/incidents/case1/acknowledge").status_code == 200
    with TestClient(create_app(Station, tmp_path)) as client:
        item = client.get("/incidents/case1").json()
        assert (item["status"], item["evidence_status"], item["analysis_status"]) == ("acknowledged", "failed", "failed")


def test_camera_health_and_foreign_origin(station):
    client, device = station
    device.status({"camera_status": "offline", "camera_detail": "Capture disconnected"})
    assert client.get("/api/status").json()["camera_detail"] == "Capture disconnected"
    trigger(device)
    assert client.delete("/incidents/case1", headers={"Origin": "https://example.com"}).status_code == 403
    assert client.get("/incidents/case1").status_code == 200
