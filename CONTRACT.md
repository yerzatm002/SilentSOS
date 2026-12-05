# SilentSOS local API v1

Single origin on 127.0.0.1:8000. Browser paths are relative. GET /api/status returns {camera_id, camera_status, camera_detail, gesture_seconds, latched, model, source_type}, camera_status is starting|online|offline. GET /video streams multipart JPEG. GET /incidents returns newest-first Incident[]. GET /incidents/{id}, POST /incidents/{id}/acknowledge and POST /incidents/{id}/simulate-dispatch return one Incident. DELETE /incidents/{id} returns 204. GET /incidents/{id}/evidence returns browser-playable video when available.

Incident fields: id (string), camera_id, created_at (UTC ISO string), status (open|acknowledged|dispatched), evidence_status (recording|ready|failed), analysis_status (pending|provisional|complete|failed), analysis (null or {category,description,uncertainty,evidence_seconds:number[]}), analysis_error (nullable string). Evidence seconds are offsets from clip start. GET /incidents/{id}/thumbnail returns first available incident JPEG or 404.

WS /events messages are {type,data}. camera_status and gesture_progress carry complete status, incident_created, incident_updated and analysis_updated carry one Incident, incident_deleted carries {id}. On reconnect fetch status and history.

Python integration: backend.main:create_app(runtime=None,data_dir=None); default app uses backend.runtime.Runtime(data_dir, on_status, on_confirm, on_evidence, on_analysis). Runtime.start()/stop(), runtime.latest_jpeg() -> bytes|None. Thread-safe callbacks: on_status(status_dict), on_confirm(id,camera_id,created_at_iso), on_evidence(id,success_bool), on_analysis(id,status,analysis_or_none,error_or_none). Evidence files data_dir/evidence/{id}.mp4 and {id}.jpg. Runtime owns recording and AI tasks. Backend ignores late callbacks after deletion and cleans orphan files. Single server process.

GET /api/benchmarks returns {comparison, gesture_trials} from the two fixed local archive JSON files, or null for a missing/invalid file. Archived values are not live counters. Static dashboard files are served directly from frontend/public with no build step.


## v2 additions

- `PATCH /api/settings` with JSON `{"hold_seconds":4}`: integer 2–10, per-session, returns current requested threshold. Applying takes effect on the next captured frame and resets unconfirmed gestures.
- `GET /api/status` and camera events: add `hold_seconds`, `gesture_phase` (0–3), `gesture_trigger`, `pose_status`, `pose_detail`, `pose_latency_ms`, `pose_people`, `pose_revision`.
- `GET /api/pose-preview`: latest exact sampled frame annotated with visible Focoos keypoints, RAM-only, JPEG, no-store; 404 if unavailable. Not a live overlay.
- Incidents add `trigger_type` (`open_palm`, `signal_for_help`, `welfare_check`), `acknowledged_at` and `dispatched_at` (UTC ISO timestamps or null). Direct simulated dispatch implicitly acknowledges an open request. Existing database rows are migrated with null timestamps.
- A welfare check is an experimental alert for operator review, not an intentional SOS or a diagnosis. All incident events retain the original envelope.
