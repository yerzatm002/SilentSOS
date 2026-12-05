# SilentSOS v2 — multi-gesture assistance and experimental welfare checks

## Update the existing Windows project

Stop the existing station (Ctrl+C). Back up your project first. Extract the supplied ZIP and copy the contents of its `SilentSOS` directory into your existing `SilentSOS` directory, replacing source files. Keep the existing `.venv`, `data/incidents.sqlite3`, and evidence directory. The archive has no private incident database, no recordings of real participants, and no virtual environment or model weights. Existing SQLite rows are migrated automatically; old response timestamps remain unknown rather than being invented. Keep the demo clip if wanted.

### Run the two gestures without Focoos

```powershell
powershell -ExecutionPolicy Bypass -File .\Start-SilentSOS.ps1
```

Open http://127.0.0.1:8000. If your old environment is not present, run once with `-Setup`. No new dependencies are needed for gesture recognition, settings or response timing.

### Enable real Focoos RTMO-S inference

The Focoos SDK is optional and isolated in a separate Python process. Use the already-installed Focoos environment from the initial hackathon preparation. The following default path was used earlier; adjust it if your actual environment differs.

```powershell
powershell -ExecutionPolicy Bypass -File .\Setup-Pose.ps1 -FocoosPython "$env:USERPROFILE\hackaton\.venv\Scripts\python.exe"
```

The setup downloads `rtmo-s-coco` if missing, checks the local checkpoint and performs a blank-image inference. Internet is required only if installing the SDK or downloading model weights. If no compatible Focoos environment is available, `powershell -ExecutionPolicy Bypass -File .\Setup-Pose.ps1 -Install` creates/uses a separate `.pose-venv` rather than modifying the working hand-tracking environment. Git and Python 3.11 may be required.

Once preparation succeeds:

```powershell
powershell -ExecutionPolicy Bypass -File .\Start-SilentSOS.ps1 -EnablePose -PosePython "$env:USERPROFILE\hackaton\.venv\Scripts\python.exe"
```

If you used `-Install` instead, launch with `-EnablePose` (without `-PosePython`). Use the command printed by Setup-Pose if a different path was selected. The station forces the pose process onto CPU, preserving GPU capacity for Ollama. A single asynchronous pose request is outstanding at any time, with nominal 1-second sampling and no frame backlog. The dashboard reports actual last-sample round-trip latency and visible people count, and offers the last annotated frame with real body keypoints. No pose frames leave the machine; preview stays in RAM. Weights must already be cached for normal monitoring. The default cache path comes from the Focoos SDK's MODELS_DIR.

If Focoos fails, the UI shows the error and the hand-based SOS path continues. Do not reinstall the working MediaPipe environment to resolve optional Focoos dependencies. If the optional mode is too slow for the demo, restart without `-EnablePose`.

## New functionality

| Feature | Actual implementation | Limitation |
|---|---|---|
| Static open palm | Default 6 s; configurable 2–10 s via dashboard or `-HoldSeconds` | Initial threshold is not clinically validated |
| Signal for Help | open palm -> thumb tucked -> fingers closed over thumb; FSM with 120 ms state dwell, 4 s overall window, 300 ms tracking gap tolerance, 600 ms transition-pose allowance; same-hand association via handedness, wrist proximity and size; shared latch | Hand association is heuristic, not person identification; occlusion and unusual hand shapes may prevent detection |
| Welfare check | Actual Focoos RTMO-S COCO keypoints, visible shoulder/hip geometry plus wide body box; one spatial candidate for 4 s, at least 3 samples, max 3 s sample gap; stale results ignored | An experimental horizontal-posture indicator, not fall detection, illness detection or a confirmed SOS; false positives/negatives possible |
| Operator response timer | Live elapsed time from confirmation; persistent UTC acknowledgement and simulated-dispatch timestamps; a direct simulated dispatch implicitly acknowledges the open request | Does not measure actual arrival, treatment, or response by emergency services; no external dispatch |
| Data integrity | Existing incident pipeline, evidence buffer enlarged to 27 s to support 10 s gestures, existing VLM pipeline, additive SQLite migration | Early capture or interruptions can shorten evidence |

Settings apply to the current session, not across restart. Changing the hold threshold resets an unconfirmed candidate; confirmed requests stay active and latch until release. A static SOS and dynamic signal use one shared latch to avoid duplicating an incident from the same continuous hand gesture. A welfare check is distinct, amber, and lower priority than an explicit SOS. A recently confirmed explicit SOS suppresses redundant welfare checks for 10 seconds; a deliberate SOS can still be created after a welfare check.

## Jury demo: recommended sequence

1. Open the dashboard and show the default 6-second threshold. Wave briefly; no alert should appear. Hold an open palm for 6 seconds; confirm one alert, then release.
2. Change the threshold to 4 seconds and apply it. Demonstrate that this affects actual confirmation, not only the UI. Return to the default if desired.
3. Perform Signal for Help deliberately and slowly: palm toward camera; tuck the thumb while four fingers remain extended; close fingers over the thumb. Keep each position momentarily stable, complete the full sequence within 4 seconds, then release. Verify `Signal for Help` appears as the trigger type. Repeat a fist alone as a negative example. This is a new feature requiring camera testing; do not claim perfect recognition.
4. If Focoos was successfully prepared, show its online status and inspect the last sampled skeleton. With a consenting demo participant, use a safely staged horizontal posture. A `Welfare check` may appear after sustained observations; clarify that this is a request for human review, not a medical finding. Do not enact an actual fall or emergency.
5. Acknowledge the incident and show that the timer stops at the stored acknowledgement duration. Then simulate dispatch. Review the timestamps; no real emergency service is contacted.
6. Confirm the VLM output describes only visible observations. Test with Wi-Fi disabled after all models have been installed. If VLM or Focoos fails, the existing explicit SOS should still appear.

## Evidence and limits

The original `benchmarks/results.json` is an archived v1 comparison, not a measurement of new features. Re-run a comparable benchmark before making efficiency claims about v2. Measure the incremental CPU/RAM load of RTMO, the gesture recognition success rate and latency, false triggers, and acknowledgement time. The 4-second pose threshold and dynamic-state tolerances are prototype defaults, not established clinical safety thresholds. The original periodic-vs-event comparison does not account for continuous pose estimation.

Signal for Help is a known support-seeking gesture from Canadian Women's Foundation; the application recognizes a candidate movement sequence, not intent or a verified abusive situation. Use discreet operator review and consent. The product is a hackathon prototype that supplements established assistance channels, not a medical or emergency-service device.

Technical references:
- Focoos RTMO: https://focoosai.github.io/focoos/models/rtmo/
- Local Focoos inference: https://focoosai.github.io/focoos/inference/
- Signal for Help: https://canadianwomen.org/signal-for-help/
