# SilentSOS v2 — QA report

## Verified in the editing environment

- `python -m pytest -q`: **42 passed, 1 skipped** (the opt-in real browser test).
- `node tests/dashboard_logic.mjs`: passed, including dynamic and welfare event labels, settings, timer values, acknowledgement, dispatch, failure and deletion paths. Uses deterministic frontend fixtures, not a live browser or live AI.
- `python -m compileall -q backend tests`: passed.
- Actual pose subprocess launch in this environment propagated the missing SDK error (`No module named 'focoos'`) to the parent rather than blocking capture.
- New tests cover synthetic hand-landmark geometry, three-stage ordered gesture and negative sequences, short transition tolerance, timeout, heuristic same-hand association, shared latch, configurable hold and actual onset-based evidence; welfare posture geometry, persistence, duplicate control, stale replies, isolated failure, distinct incident type, keypoint preview from input fixture and sample endpoint; settings validation and origin restrictions, persisted operator timestamps, SQLite migration and existing regressions.

## Not verified here

The editing environment uses Python 3.13 and has neither the original Windows MediaPipe package nor the Focoos SDK installed. The new dynamic gesture was tested on synthetic landmarks and timed sequences, **not** on a real hand with the actual MediaPipe tracker. RTMO-S was integrated against the documented SDK contract; its real model weights, output compatibility, CPU speed and on-device performance on the GTX 1650 laptop must be tested. The PowerShell scripts were reviewed but could not be executed in this Linux environment. The full browser, webcam, Moondream and offline end-to-end demo need workstation verification. No new real-device benchmark or clinical accuracy claim is made. The existing archived benchmark is kept unchanged and explicitly distinguished from the expanded v2 pipeline.

## Acceptance on Windows

Follow V2_GUIDE.md. Verify the default static gesture, configurable threshold, correct dynamic sequence and a fist alone; verify actual Focoos startup/preview and the welfare check separately; confirm that acknowledgement stops the response timer, and simulated dispatch does not contact anyone. Test with network disabled after setup. If optional pose processing fails or slows capture, run without `-EnablePose`; the explicit SOS path remains independently usable. For real deployment, a dedicated validation study, privacy safeguards, accessibility review and emergency response protocol are required.
