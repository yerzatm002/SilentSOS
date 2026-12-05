# SilentSOS v2 | Accessible emergency assistance on the edge

**Update:** See [V2_GUIDE.md](V2_GUIDE.md) for Signal for Help, configurable hold duration, optional real Focoos RTMO-S welfare checks, operator response timing, migration and exact Windows commands. The original benchmark is retained and labeled v1.

**CaLLMe Champ — Health & Well-being Track.** Hackathon prototype, not a medical device or emergency response service.

SilentSOS uses a visible open-palm gesture to provide an additional contact-free way to request assistance when a person cannot speak or reach a call button. A local hand detector confirms a configurable open-palm hold (default six seconds) or an ordered Signal for Help gesture; the station creates an SOS immediately, stores a short local incident clip and asynchronously asks a local vision-language model for observable context. A human operator reviews it. Dispatch is simulated only.

## Start on Windows (Python 3.11)

Extract the complete archive. Open PowerShell in the `SilentSOS` folder. If updating an existing workstation, use the new source files in that folder and keep its already working `.venv`; do not move a Windows virtual environment between machines or directories.

**First-time setup (internet required only to install dependencies and weights):**

```powershell
powershell -ExecutionPolicy Bypass -File .\Start-SilentSOS.ps1 -Setup
```

This creates `.venv` if needed, installs pinned edge dependencies and attempts to pull Moondream through local Ollama. Ollama must already be installed. If you have the dependencies and weights, skip setup. The dashboard is now dependency-free HTML/CSS/JavaScript served by FastAPI; Node.js, npm and CDN access are not required. This intentionally replaces the incomplete React/Vite shell in the submitted ZIP.

**Launch after setup (live webcam):**

```powershell
powershell -ExecutionPolicy Bypass -File .\Start-SilentSOS.ps1
```

Open <http://127.0.0.1:8000/>. Accept camera permissions in Windows if necessary and close other applications using the webcam. Try `-Camera 1` if camera 0 is wrong, or `-Port 8001` for an occupied port. The server binds to loopback only. Keep the terminal open. Ctrl+C stops it; queued local inference may take time to finish.

**No-model recovery:** the gesture and alert path is independent of Ollama. If a local model is missing or fails, the incident remains visible with a clear analysis error. Before the jury demo verify `ollama list` contains `moondream`. Download it with `ollama pull moondream` if missing. The option `-SetupOnly -SkipModelDownload` prepares Python without downloading weights; `-Model` selects another installed, local vision-capable Ollama model. The actual model must accept the requested structured JSON schema. Text-only Qwen is not a VLM.

**Recorded fallback demo:**

```powershell
powershell -ExecutionPolicy Bypass -File .\Start-SilentSOS.ps1 -Video .\data\demo-replay.avi
```

This is the supplied 42-second engineered image replay, not real live distress. The UI explicitly identifies it as recorded. It includes a brief gesture followed by a sustained gesture; it should produce one SOS. To recreate it: `.\.venv\Scripts\python.exe -m demo.replay`. Use consenting participants for a live demo; do not capture uninvolved people.

## Architecture

```text
Camera / labeled replay -> OpenCV -> MediaPipe hands -> gesture timer
                  |                         |  six seconds
                  v                         v
       27-second rolling RAM buffer (supports longer configurable hold) -> durable SQLite incident -> WebSocket -> dashboard
                                            |
                 +--------------------------+--------------------------+
                 v                                                     v
        bounded evidence worker                                bounded scene worker
     H.264 MP4: pre / hold / post                    sample frames -> local Ollama VLM
                 |                                  validated visible observations
                 +--------------------------+--------------------------+
                                            v
                         Operator acknowledgement / simulated dispatch / deletion
```

One capture thread, one AI worker and one encoding worker; the alert does not wait for inference. Evidence target is up to 15 seconds before gesture onset, the gesture interval (default six seconds for static hold) and 15 seconds after confirmation; a short buffer or interrupted camera can produce a shorter clip. The VLM receives a contact sheet of actual sampled frames, not a full motion sequence, and returns validated observations. No diagnosis or violence classification is inferred. Unknown and failed analysis do not suppress SOS.

The optional Focoos RTMO-S subprocess supports experimental posture checks, with local-only checkpoints and a sampled skeleton preview; see V2_GUIDE.md. An optional Focoos-only fallback from the original backend can be enabled by installing the Focoos SDK in this project's environment and setting `SILENTSOS_FOCOOS_MODEL` to a valid pre-downloaded local model directory. It reports limited object labels if VLM analysis fails, not VLM results. This fallback was not verified in the current revision; it is not required for the working SOS pipeline.

## Testing and jury evidence

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m tests.replay_station --model silentsos-absent-test-model --out benchmarks/replay-failure-new.json
.\.venv\Scripts\python.exe -m tests.replay_station --model moondream --out benchmarks/replay-vlm-new.json
```

The first command checks timer, buffer, encoding, API persistence, WebSocket events and JSON validation plus dashboard assets. The two replay commands exercise actual hand detection and video capture and respectively the absent-model fallback and successful local VLM. Close any running dashboard before the live tests. The replay smoke test measures confirmation-to-WebSocket delivery, not browser paint. The full success run must be repeated on the target Windows laptop.

For efficiency comparison (retaining original results):

```powershell
Copy-Item benchmarks\results.json benchmarks\results-supplied.json
.\.venv\Scripts\python.exe -m benchmarks.compare --out benchmarks/results.json
.\.venv\Scripts\python.exe -m benchmarks.live_trials --pairs 5
```

Use `--pairs 10` for 20 guided live trials if time permits. The live test does not save images. The dashboard's **Efficiency benchmark** section reads the saved comparison, not live inference statistics. See `benchmarks/README.md` and `JURY_DEMO.md` for methodology and honest reporting.

Optional browser smoke test on Windows (requires Playwright and its browser installation; not part of offline runtime):

```powershell
.\.venv\Scripts\python.exe -m pip install playwright
.\.venv\Scripts\python.exe -m playwright install chromium
$env:SILENTSOS_BROWSER_TEST='1'
.\.venv\Scripts\python.exe -m pytest -q tests/test_dashboard_browser.py
Remove-Item Env:SILENTSOS_BROWSER_TEST
```

Optional dependency-free fixture check of frontend JavaScript (if Node.js is already installed): `node tests/dashboard_logic.mjs`.

## Privacy and scope

The station is a single-user local hackathon prototype: no accounts, no real dispatch, no audio, no facial recognition, no cloud API, no external browser requests. Incident files and metadata live under `data/evidence/` and `data/incidents.sqlite3` (override root with `SILENTSOS_DATA_DIR`). The dashboard permits deletion; a file in use on Windows can require deferred cleanup. Evidence has no automatic retention policy yet. Real deployment requires consent, privacy review, access controls, retention limits, validated detection and an agreed human response protocol. An open palm is not a universally recognized distress signal. Some people cannot perform it; different hands may be mistaken for a continuous gesture. The prototype supplements, never replaces, existing emergency channels.

## Package notes

The original PRD, organizer presentations, backend, benchmark artifacts, and licensed replay assets are retained. The nonportable Windows `.venv`, caches, and unreferenced `data/qa-fixtures` research files are excluded from this portable ZIP; the original upload is unchanged. Read `QA_REPORT.md` for actual verification and open items.
