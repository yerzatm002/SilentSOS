"""Opt-in real station smoke test. Uses a temporary SQLite DB and evidence folder."""
import argparse
import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import cv2
import httpx
import websockets

from demo.replay import make_replay


async def verify(directory, model):
    source = directory / "fixture.avi"
    make_replay(source)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = dict(os.environ, SILENTSOS_VIDEO=str(source), SILENTSOS_DATA_DIR=str(directory / "station"),
               SILENTSOS_MODEL=model)
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.main:app", "--port", str(port),
                             "--host", "127.0.0.1", "--log-level", "warning"], env=env)
    try:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", trust_env=False) as client:
            for attempt in range(120):
                try:
                    (await client.get("/api/status")).raise_for_status()
                    break
                except httpx.TransportError:
                    if proc.poll() is not None or attempt == 119:
                        raise
                    await asyncio.sleep(.2)
            events, statuses = [], []
            delivery_ms = None
            started = time.monotonic()
            async with websockets.connect(f"ws://127.0.0.1:{port}/events") as ws:
                # Exercise the actual multipart endpoint before the gesture.
                async with client.stream("GET", "/video", timeout=30) as stream:
                    async for chunk in stream.aiter_bytes():
                        assert b"--frame" in chunk and b"image/jpeg" in chunk
                        break
                while True:
                    remaining = 240 - (time.monotonic() - started)
                    msg = json.loads(await asyncio.wait_for(ws.recv(), remaining))
                    kind, data = msg["type"], msg["data"]
                    if kind == "incident_created":
                        confirmed_at = datetime.fromisoformat(data["created_at"])
                        delivery_ms = round((datetime.now(timezone.utc) - confirmed_at).total_seconds() * 1000, 2)
                    if kind in ("gesture_progress", "camera_status"):
                        statuses.append(data)
                    else:
                        events.append((kind, data, round(time.monotonic() - started, 3)))
                    created = [v for k, v, _ in events if k == "incident_created"]
                    if created and statuses and statuses[-1]["camera_detail"] == "Replay finished":
                        item = (await client.get("/incidents/" + created[0]["id"])).json()
                        if item["evidence_status"] == "ready" and item["analysis_status"] in ("failed", "complete"):
                            break
            assert len(created) == 1 and created[0]["analysis_status"] == "pending"
            assert len((await client.get("/incidents")).json()) == 1
            assert any(s["latched"] for s in statuses)
            url = "/incidents/" + item["id"]
            clip = await client.get(url + "/evidence")
            clip.raise_for_status()
            reviewed = directory / "review.mp4"
            reviewed.write_bytes(clip.content)
            reader = cv2.VideoCapture(str(reviewed))
            try:
                duration = reader.get(cv2.CAP_PROP_FRAME_COUNT) / reader.get(cv2.CAP_PROP_FPS)
                assert 35 <= duration <= 37 and reader.read()[0]
            finally:
                reader.release()
            assert (await client.get(url + "/evidence", headers={"Range": "bytes=0-63"})).status_code == 206
            assert (await client.post(url + "/acknowledge")).json()["status"] == "acknowledged"
            assert (await client.post(url + "/simulate-dispatch")).json()["status"] == "dispatched"
            assert (await client.delete(url)).status_code == 204
            assert (await client.get(url + "/evidence")).status_code == 404
            assert not list((directory / "station" / "evidence").iterdir())
            result = dict(source="42-second labeled image replay", model=model, created=len(created),
                          clip_seconds=round(duration, 3), frames_streamed=True, operator_actions_passed=True,
                          confirmation_to_websocket_ms=delivery_ms,
                          analysis_status=item["analysis_status"], analysis=item["analysis"],
                          analysis_error=item["analysis_error"],
                          event_seconds=[{"event": k, "analysis_status": v["analysis_status"], "elapsed": t}
                                         for k, v, t in events])
            if model == "moondream":
                assert item["analysis_status"] == "complete", result
            return result
    finally:
        proc.terminate()
        proc.wait(timeout=15)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="moondream")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        result = asyncio.run(verify(Path(temp), args.model))
    output = json.dumps(result, indent=2)
    print(output)
    if args.out:
        args.out.write_text(output + "\n", encoding="utf-8")
