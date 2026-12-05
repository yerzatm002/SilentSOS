# SilentSOS — Product Requirements Document

**Version:** 0.1 | **Scope:** Hackathon MVP | **Team:** 3 | **Time budget:** 3–4 hours

## 1. Problem
A person facing violence, a medical emergency or another dangerous situation may be unable to reach a phone or speak. Conventional CCTV records events but does not necessarily give people a direct way to request assistance.

WHO's 2025 violence against women estimates report that approximately 840 million women worldwide have experienced intimate partner physical or sexual violence or non-partner sexual violence during their lifetime; approximately 316 million experienced intimate partner physical or sexual violence in the preceding year. These figures illustrate one dimension of the problem, not SilentSOS's addressable market or proven impact. Verify the figures against the WHO publication before presenting.

Source: WHO, Violence against women prevalence estimates, 2023 (published 2025), https://www.who.int/health-topics/violence-against-women

## 2. Solution and vision
SilentSOS turns an ordinary camera into a silent emergency request interface. A person holds an open palm toward the camera for six seconds. The system immediately creates an alert and uses local AI to provide observable scene context to a human operator.

**Tagline:** When you can't call for help, your camera can.

## 3. Target users
Universities, offices, shops and hotels; people who need assistance; security staff responsible for responding to incidents.

## 4. MVP user journey
1. Camera monitoring starts and displays a live feed.
2. A raised open palm with five extended fingers is detected. A progress indicator shows elapsed time.
3. After six seconds of sustained detection, an incident is created immediately.
4. The dashboard displays an SOS alert, timestamp and camera identifier. No AI result is required to trigger the alert.
5. The system preserves up to 15 seconds before gesture onset, the gesture itself, and 15 seconds after confirmation. If the buffer is not full, preserve what is available.
6. Local AI analyzes selected frames and provides a provisional scene description; update it after post-trigger frames become available.
7. An operator reviews footage and acknowledges the incident or simulates dispatch.

## 5. Functional requirements
- P0: Webcam feed; open-palm detection; monotonic six-second timer; visible progress; immediate alert; incident dashboard; local rolling buffer; local scene analysis; reviewable evidence; simulated dispatch.
- P0: Reset gesture timer on sustained loss of detection (initial tolerance 300 ms). Latch confirmed incidents until the hand is released; prevent duplicate alerts from the same continuous gesture.
- P0: Alert remains visible if scene analysis fails or returns unknown. Show camera disconnection and analysis errors explicitly.
- P1: Incident history, clip playback, additional gestures, multiple cameras, optional Focoos optimization.
- Out of scope: actual emergency-service calls, facial recognition, identity tracking, custom model training, cloud video storage, production deployment.

## 6. Technical architecture
Python/OpenCV captures frames. MediaPipe Hand Landmarker detects landmarks; geometric finger-extension checks and temporal logic validate the gesture. Use a bounded deque of timestamped compressed frames or low-resolution frames for the rolling buffer. FastAPI exposes the stream and incident API; WebSocket delivers status and alert events. React/Vite/Tailwind renders the dashboard. Store incident metadata in JSON or SQLite.

Local scene analysis: benchmark a lightweight local VLM (e.g. Moondream) on the available laptop immediately. Sample approximately 6–10 frames across the incident, reducing resolution as needed. Analyze asynchronously so inference never blocks capture or alert creation. If the VLM is impractical, use actual local pose/object observations and deterministic descriptions, explicitly labeled as limited analysis. Never substitute canned outputs for live inference.

Suggested API contract: GET /video, GET /incidents, GET /incidents/{id}, POST /incidents/{id}/acknowledge, POST /incidents/{id}/simulate-dispatch, WS /events. Events: gesture_progress, incident_created, analysis_updated, camera_status. Agree on payloads before parallel coding.

## 7. AI output
Return a category (possible physical violence, possible medical emergency, person on ground, possible threat, unknown emergency), observable description, uncertainty/limitations and evidence timestamps. Do not infer identity, intent, guilt or medical diagnosis. A single frame cannot establish an event sequence. The SOS remains active regardless of category.

## 8. Interface
One dark, minimal dashboard. Live video on the left; gesture progress, camera health, incident details, analysis status and review controls on the right. Red is reserved for SOS alerts. Clearly label simulated dispatch. Provide a visible analysis-pending state and a manual acknowledgement action.

## 9. Acceptance criteria and demo targets
- Five-second gesture does not trigger; six-second gesture triggers once; releasing and repeating can create a new incident.
- Alert appears within one second of confirmation on the demo laptop (target, not measured result).
- Camera remains responsive during local inference; test with network disabled.
- Test at least five deliberate gestures and five ordinary hand movements; report observed successes and false positives, not population-level accuracy.
- Evidence timestamps and analysis correspond to actual captured frames.
- Unknown or failed analysis never suppresses an alert.

## 10. Privacy, safety and limitations
Use consenting demo participants. Process footage locally, keep non-incident footage in a short-lived rolling buffer, provide deletion of incident evidence, and avoid recording audio. Real deployment requires privacy review, access controls, retention policy, signage, accessibility testing and an agreed emergency response protocol. An open palm is not a universally recognized distress signal; ordinary gestures can trigger alerts, and some people cannot hold a gesture for six seconds. The prototype supplements rather than replaces emergency channels. No real emergency dispatch in the demo.

## 11. Implementation plan
- 0:00–0:15: agree API contract, initialize repo, benchmark local model.
- 0:15–1:15: parallel work: person A capture/gesture/buffer; person B API/analysis; person C dashboard/pitch.
- 1:15–2:00: integrate and confirm end-to-end SOS.
- 2:00–2:45: local analysis and interface polish.
- 2:45–3:10: test positive/negative gestures, failure states, offline mode.
- 3:10–3:30: rehearse and record a backup demo.

## 12. Demo and pitch
Show normal monitoring, a brief non-triggering wave, then a consenting participant holding an open palm for six seconds. Show immediate alert, actual scene analysis and footage review, then simulated dispatch. Explain the two-stage architecture: lightweight continuous detection and event-triggered local inference. Demonstrate offline operation if verified. Close with the vision of making existing cameras a channel for requesting help, not merely recording emergencies.

## 13. Open decisions
Laptop hardware and measured inference speed; exact local model; camera resolution; gesture tolerance; clip encoding; final retention duration. These are implementation choices to validate, not reasons to delay the MVP.
