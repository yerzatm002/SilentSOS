# Local inference benchmark

Run this comparison from the repository root with Ollama available on loopback and the selected vision model installed. The default fixture requires no webcam, recordings, internet connection or human participant.

```powershell
.\.venv\Scripts\python.exe -m benchmarks.compare --out benchmarks/my-run.json
```

For a repeat using consenting participants, supply the clip and its observed six-second confirmation time. Keep the footage local. The script omits the illustration-specific quality score for custom clips.

```powershell
.\.venv\Scripts\python.exe -m benchmarks.compare --video C:\demo\consented.mp4 --confirmed-at 24 --period 8 --out benchmarks/my-clip.json
```

## What the two runs measure

The harness renders a 48-second illustrated room as an actual 320 × 240 MJPEG video at 4 FPS, reopens it with OpenCV and hashes the encoded file. One drawn figure is in view from 16 to 38 seconds. The annotated SOS confirmation is at 24 seconds. Both arms decode the same file. The annotation isolates VLM scheduling from hand detection. It does not measure recognition of a live person's gesture.

| Policy | When analysis runs | Available context |
| --- | --- | --- |
| Periodic | Every 8 seconds, including seconds 24 and 48 | Up to the preceding 21 seconds |
| Event-triggered | At second 24 and after completing the evidence window at second 39 | Begins 15 seconds before the annotated six-second hold |

Each call samples eight evenly spaced decoded frames and sends one contact sheet through the same production inference function. This accommodates Moondream's single-image interface. Both arms use the same schema, deterministic generation options and a cold model at the start. The Ollama model loads on the first observation and stays resident for the remaining calls. Replaying windows sequentially tests the amount of inference work a queue must process. It does not simulate concurrent requests.

Latency covers model availability checks, image preparation, generation and response validation. Prompt and output counts come directly from Ollama. Timing rows include the model load time reported by Ollama. RSS is the sampled sum of this benchmark process and running Ollama processes. Shared pages may appear more than once. VRAM is sampled total device memory usage, including desktop workloads. Peaks are approximate because the sampler uses a 500 ms interval plus the time required to query the driver. Model work can decrease while peak memory stays similar.

For this fixture, the semantic check counts a match when the model reports one visible person if any sampled frame includes the figure, or none if all sampled frames show the empty room. The two schedules revisit different windows. Both evaluate the same samples at second 24. A contact sheet can make a moving person look like several people. The result file preserves every observation and sampled timestamp so these errors can be inspected. This small, illustrated fixture provides no estimate of real-world emergency recognition or clinical accuracy.

## New measurement fields

New runs record wall time for **every attempted inference**, including failures (`attempt_latency_s`, `total_attempt_latency_s`). Token counts still cover successful responses only. `results.json` from the supplied archive predates these fields; the dashboard correctly shows "Not measured" rather than extrapolating them. Save a new run to `benchmarks/results.json` if you want the dashboard to display it; retain a copy of the old run for provenance. For a day-level estimate, report your assumed monitoring duration and event count: periodic calls = duration / interval; event-driven calls = two per completed incident in this implementation (provisional and final). This is a workload estimate, not measured energy/cost.

## Guided live hand trials

Close the camera dashboard, obtain participant consent and run:

```powershell
.\.venv\Scripts\python.exe -m benchmarks.live_trials --pairs 5
```

This records ten alternating positive and negative trials without saving images. Use `--pairs 10` for 20 trials if time permits. Review individual results and aborted trials before quoting totals. Detector latency excludes camera read and delivery. A six-second hold is not a clinically validated distress signal. Measure browser alert delivery separately with the replay smoke test. Try poor lighting and realistic camera positions manually; the guided tests do not establish accessibility or clinical safety.
