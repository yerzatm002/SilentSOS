import asyncio
import logging
import json
import os
import re
import threading
from datetime import datetime, timezone
from pydantic import BaseModel, Field
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .store import SAFE_ID, Store


class SettingsUpdate(BaseModel):
    hold_seconds: int = Field(strict=True, ge=2, le=10)


ROOT = Path(__file__).resolve().parents[1]
LOG = logging.getLogger("silentsos")


def trusted_origin(headers):
    origin = headers.get("origin")
    if not origin:
        return True
    try:
        parsed = urlsplit(origin)
        return parsed.scheme in {"http", "https"} and parsed.hostname in {"127.0.0.1", "localhost", "::1"}
    except ValueError:
        return False


def clip_response(path, range_header):
    # Explicit ranges support seeking on the Windows machine's Starlette 0.38.
    size = path.stat().st_size
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "no-store"}
    if not range_header:
        return FileResponse(path, media_type="video/mp4", headers=headers)
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header)
    if not m or not any(m.groups()) or len(range_header) > 100:
        raise HTTPException(416, headers={"Content-Range": f"bytes */{size}"})
    left, right = m.groups()
    start = int(left) if left else max(0, size - int(right))
    end = min(size - 1, int(right)) if left and right else size - 1
    if start > end:
        raise HTTPException(416, headers={"Content-Range": f"bytes */{size}"})

    def chunks():
        with path.open("rb") as stream:
            stream.seek(start)
            remaining = end - start + 1
            while remaining:
                block = stream.read(min(remaining, 65536))
                if not block:
                    break
                remaining -= len(block)
                yield block

    headers.update({"Content-Range": f"bytes {start}-{end}/{size}", "Content-Length": str(end - start + 1)})
    return StreamingResponse(chunks(), status_code=206, media_type="video/mp4", headers=headers)


def create_app(runtime=None, data_dir=None):
    directory = Path(data_dir or os.environ.get("SILENTSOS_DATA_DIR", ROOT / "data")).resolve()
    lock = threading.RLock()
    subscribers = set()
    status = dict(camera_id="CAM-01", camera_status="starting", camera_detail="Opening capture device",
                  gesture_seconds=0.0, latched=False, hold_seconds=6, gesture_phase=0, gesture_trigger=None, pose_status="disabled", model=os.getenv("SILENTSOS_MODEL", "moondream"))
    loop = None
    store = None
    device = None

    def publish(kind, payload):
        if payload is None or loop is None or loop.is_closed():
            return
        message = {"type": kind, "data": payload}

        def deliver():
            for queue in tuple(subscribers):
                if queue.full():
                    # A slow client reconnects and reloads the durable incident list.
                    while not queue.empty():
                        queue.get_nowait()
                    queue.put_nowait(None)
                    subscribers.discard(queue)
                else:
                    queue.put_nowait(message)

        loop.call_soon_threadsafe(deliver)

    def clean_files(incident_id):
        for extension in ("mp4", "jpg"):
            path = store.file(incident_id, extension)
            try:
                path.unlink(missing_ok=True)
            except PermissionError:
                # Windows can hold an active playback handle until the response ends.
                LOG.warning("Evidence deletion deferred for %s", path.name)

    def sweep():
        with lock:
            live = {item["id"] for item in store.all()}
            for path in store.evidence.iterdir():
                if path.suffix in {".mp4", ".jpg"} and SAFE_ID.fullmatch(path.stem) and path.stem not in live:
                    clean_files(path.stem)

    async def janitor():
        while True:
            await asyncio.sleep(10)
            await asyncio.to_thread(sweep)

    def on_status(update):
        with lock:
            changed = update.get("camera_status", status["camera_status"]) != status["camera_status"]
            status.update(update)
            publish("camera_status" if changed else "gesture_progress", dict(status))

    def on_confirm(incident_id, camera_id, created_at, trigger_type="open_palm"):
        with lock:
            publish("incident_created", store.create(incident_id, camera_id, created_at, trigger_type))

    def on_evidence(incident_id, success):
        with lock:
            row = store.update(incident_id, evidence_status="ready" if success else "failed")
            if row is None:
                clean_files(incident_id)
            publish("incident_updated", row)

    def on_analysis(incident_id, stage, analysis, error):
        with lock:
            publish("analysis_updated", store.update(incident_id, analysis_status=stage, analysis=analysis, analysis_error=error))

    @asynccontextmanager
    async def lifespan(app):
        nonlocal store, device, loop
        store = Store(directory)
        # A terminated encoder can leave a private intermediate in this directory.
        # No capture workers exist during lifespan startup (single-process station).
        for partial in store.evidence.glob("*.partial.mp4"):
            if SAFE_ID.fullmatch(partial.name.removesuffix(".partial.mp4")):
                partial.unlink(missing_ok=True)
        loop = asyncio.get_running_loop()
        factory = runtime
        if factory is None:
            from .runtime import Runtime
            factory = Runtime
        device = factory(directory, on_status, on_confirm, on_evidence, on_analysis)
        await asyncio.to_thread(sweep)
        await asyncio.to_thread(device.start)
        worker = asyncio.create_task(janitor())
        try:
            yield
        finally:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
            await asyncio.to_thread(device.stop)
            loop = None

    app = FastAPI(title="SilentSOS", version="2.0", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        if request.method not in {"GET", "HEAD", "OPTIONS"} and not trusted_origin(request.headers):
            return Response(status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith(("/incidents", "/api/", "/video")):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/status")
    def get_status():
        with lock:
            return dict(status)

    @app.patch("/api/settings")
    def update_settings(settings: SettingsUpdate):
        if not hasattr(device, 'configure_hold'):
            raise HTTPException(503, 'Runtime does not support live configuration')
        with lock:
            device.configure_hold(settings.hold_seconds)
            status['hold_seconds'] = settings.hold_seconds
            return {'hold_seconds': settings.hold_seconds}

    @app.get("/api/pose-preview")
    def pose_preview():
        frame = device.latest_pose_jpeg() if hasattr(device, 'latest_pose_jpeg') else None
        if not frame:
            raise HTTPException(404, 'No current local pose sample')
        return Response(content=frame, media_type='image/jpeg', headers={'Cache-Control':'no-store'})

    @app.get("/api/benchmarks")
    def benchmark_results():
        # Only the two named, local result files are exposed, not arbitrary paths.
        result = {}
        for name, file in (("comparison", "results.json"), ("gesture_trials", "gesture-trials.json")):
            try:
                result[name] = json.loads((ROOT / "benchmarks" / file).read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                result[name] = None
        return result

    @app.get("/incidents")
    def incidents():
        return store.all()

    @app.get("/incidents/{incident_id}")
    def get_incident(incident_id: str):
        row = store.get(incident_id)
        if row is None:
            raise HTTPException(404, "Incident does not exist")
        return row

    def transition(incident_id, target):
        with lock:
            row = get_incident(incident_id)
            if row["status"] in {target, "dispatched"}:
                return row
            now = datetime.now(timezone.utc).isoformat()
            changes = {'status': target}
            if target == 'acknowledged':
                changes['acknowledged_at'] = now
            elif target == 'dispatched':
                # A direct dispatch also acknowledges the request. Preserve the
                # original acknowledgement when the operator already reviewed it.
                changes['dispatched_at'] = now
                if row['status'] == 'open':
                    changes['acknowledged_at'] = now
            row = store.update(incident_id, **changes)
            publish("incident_updated", row)
            return row

    @app.post("/incidents/{incident_id}/acknowledge")
    def acknowledge(incident_id: str):
        return transition(incident_id, "acknowledged")

    @app.post("/incidents/{incident_id}/simulate-dispatch")
    def simulate_dispatch(incident_id: str):
        return transition(incident_id, "dispatched")

    @app.delete("/incidents/{incident_id}", status_code=204)
    def delete(incident_id: str):
        with lock:
            if not store.delete(incident_id):
                raise HTTPException(404, "Incident does not exist")
            clean_files(incident_id)
            publish("incident_deleted", {"id": incident_id})
        return Response(status_code=204)

    @app.get("/incidents/{incident_id}/evidence")
    def evidence(incident_id: str, request: Request):
        row = get_incident(incident_id)
        path = store.file(incident_id, "mp4")
        if row["evidence_status"] != "ready" or not path.is_file():
            raise HTTPException(404, "Evidence is unavailable")
        return clip_response(path, request.headers.get("range"))

    @app.get("/incidents/{incident_id}/thumbnail")
    def thumbnail(incident_id: str):
        get_incident(incident_id)
        path = store.file(incident_id, "jpg")
        if not path.is_file():
            raise HTTPException(404, "Thumbnail is unavailable")
        return FileResponse(path, media_type="image/jpeg")

    @app.get("/video")
    async def video(request: Request):
        async def frames():
            last = None
            while not await request.is_disconnected():
                frame = device.latest_jpeg()
                if frame and frame is not last:
                    yield b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(frame)).encode() + b"\r\n\r\n" + frame + b"\r\n"
                    last = frame
                await asyncio.sleep(0.06)
        return StreamingResponse(frames(), media_type="multipart/x-mixed-replace; boundary=frame")

    @app.websocket("/events")
    async def events(ws: WebSocket):
        if not trusted_origin(ws.headers):
            await ws.close(code=1008)
            return
        await ws.accept()
        queue = asyncio.Queue(maxsize=128)
        subscribers.add(queue)
        disconnected = asyncio.create_task(ws.receive())
        try:
            while True:
                pending = asyncio.create_task(queue.get())
                try:
                    done, _ = await asyncio.wait((pending, disconnected), return_when=asyncio.FIRST_COMPLETED)
                    if disconnected in done:
                        if disconnected.result()["type"] == "websocket.disconnect":
                            break
                        disconnected = asyncio.create_task(ws.receive())
                    if pending in done:
                        message = pending.result()
                        if message is None:
                            await ws.close(code=1013)
                            break
                        await ws.send_json(message)
                finally:
                    pending.cancel()
        except (WebSocketDisconnect, OSError):
            pass
        finally:
            disconnected.cancel()
            subscribers.discard(queue)

    # Dependency-free frontend is served directly, including in offline demos.
    dashboard = ROOT / "frontend" / "public"
    if dashboard.is_dir():
        app.mount("/", StaticFiles(directory=dashboard, html=True), name="dashboard")
    return app


app = create_app()
