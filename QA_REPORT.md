# v1 QA report (archived)

The below report covers the previous release. See QA_V2.md for new test coverage and limitations.

# SilentSOS — completion and verification report

## What was missing from the submitted archive

- `frontend/src`, compiled dashboard (`frontend/dist`) and `package-lock.json` were absent. The initial HTML referenced a nonexistent TypeScript entry point, and the startup script required `npm ci` and a successful build. The backend alone could not present the operator console as delivered.
- There was no top-level README, consolidated jury demo guide or completion report.
- The supplied benchmark tracked successful inference latency but did not retain elapsed time for failed attempts; its token totals were limited to successful responses.
- The supplied gesture validation used transformed static images, not live participants. The supplied replay end-to-end report exercised an intentionally absent model, not successful integrated VLM operation.

## Completed in this revision

- A responsive local dashboard: real MJPEG feed, gesture progress, camera health, immediate persistent SOS display, incident review, provisional/final/failed analysis states, timestamp offsets, video playback, acknowledgement, simulated dispatch, deletion, incident history, connection recovery and archived benchmark comparison.
- Direct serving of local static assets by FastAPI; no npm build, CDN or remote font dependency. The incomplete React/Vite shell was deliberately replaced with dependency-free HTML/CSS/JavaScript to remove its missing build artifacts and minimize hackathon setup risk. Existing Python backend, model logic and API contracts were retained.
- Windows start/setup script no longer depends on Node; an unavailable Ollama model no longer prevents starting the core alert system. Replay mode, model choice, camera and port parameters are documented.
- Benchmark endpoint and reporting, per-attempt elapsed time (including failures) in future comparison runs, broader Ollama runner memory sampling, a guided live-gesture validation script, operator-demo and judging guidance. Original measured files remain unchanged.
- Dashboard asset/API integration tests, JavaScript fixture logic test, and an opt-in browser smoke test for the target workstation.

## Verification actually performed in this environment

| Check | Result | Scope |
|---|---|---|
| `python -m pytest -q` | 24 passed, 1 skipped | Original 22 tests plus 2 asset/API checks; optional browser test skipped in final default run |
| `node --check frontend/public/app.js` | Passed | JavaScript syntax |
| `node tests/dashboard_logic.mjs` | Passed | Controlled DOM/transport fixtures: status, short gesture state, SOS, failed inference, evidence link, acknowledgement, simulated dispatch, deletion, camera loss |
| `python -m compileall -q backend benchmarks demo tests` | Passed | Python syntax |
| Browser navigation on a real HTTP server | Blocked by sandbox policy (`ERR_BLOCKED_BY_ADMINISTRATOR`) | No claim of browser rendering, playback or live socket integration |
| npm registry | Unreachable (DNS EAI_AGAIN) | Static implementation does not need it |

Tests were run in the available Linux/Python environment. Neither the Windows PowerShell start script nor webcam/MediaPipe/VLM inference on the actual GTX 1650 were run in this sandbox. The original fixture and model benchmark JSON are supplied artifacts, not new hardware measurements. The optional browser test should be run on Windows after dependency setup; test actual playback and the real full offline pipeline there. No emergency services were contacted.

## Remaining target-device acceptance checks

1. Start the server on Windows, open its actual dashboard and verify the browser receives live camera frames. Use only consenting participants. Confirm a brief gesture does not fire, a sustained gesture does, and a release allows a new request.
2. Verify one genuine Moondream analysis from captured evidence. Confirm the UI remains responsive while inference runs, including provisional/final updates. Separately test an unavailable model and camera interruption.
3. Review the MP4, acknowledge, simulate dispatch, delete, confirm local file cleanup. Exercise the labeled replay fallback.
4. Disable internet after dependencies/weights are installed and repeat the end-to-end flow. An external operator network or smartphone inference is not implemented.
5. Run the new benchmark and guided live trials if possible. Report all attempts, failures and measured latency, not a population-wide accuracy claim. VLM benchmark excludes ongoing hand-detector workload; peak VRAM in the supplied comparison was unchanged.

The single-camera proof of concept is not a validated healthcare or security product. Automatic retention, authentication, deployment hardening, robust multi-person gesture identity tracking, accessibility alternatives, actual emergency dispatch and clinical safety validation remain outside this MVP. Focoos is an optional unverified local fallback, not the primary VLM. No bonus or score can be guaranteed.
