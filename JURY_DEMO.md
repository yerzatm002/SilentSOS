# SilentSOS — jury demo and evidence

## Positioning

**Track:** Health & Well-being / healthcare accessibility.
**One scenario:** a consenting participant plays a patient in a supervised care setting who needs help but cannot use voice or reach the call button. SilentSOS provides an extra channel, not a replacement for existing clinical systems. An operator sees the request, reviews the clip and acknowledges it. Avoid claiming that the system detects violence, diagnoses illness, or calls emergency services.

**Tagline:** When you can't call for help, your camera can.

## Four criteria from the official scoring guide

| Criterion | Maximum | Demonstrate |
|---|---:|---|
| Efficiency | 30 | Actual local hardware; same-footage periodic vs event-triggered VLM; failures, calls, latency, memory, token counts, trade-offs |
| Technical Quality | 20 | Local hand detector and real VLM with bounded async queues; show an SOS survives a model failure |
| Presentation | 20 | One user journey from gesture to human review; distinguish measured results and expectations |
| Novelty & Impact | 20 | Added accessible channel without physical contact or speech; compare to existing call buttons and CCTV; explain adoption cost and limitations |
| VLM bonus | Not stated | Genuine local image-to-text analysis; show successful Moondream output on actual frames |

## Supplied benchmark results (not rerun during this revision)

The ZIP included `benchmarks/results.json`: a 48-second illustrated room fixture on Windows, GTX 1650 / 4 GiB VRAM, using Moondream, a periodic call every eight seconds versus two event-triggered calls (provisional and final). These are archived observations from the submitted file, not live medical or emergency validation. The benchmark excludes continuous detector overhead.

| Metric | Periodic | Event-triggered |
|---|---:|---:|
| Attempted VLM calls | 6 | 2 |
| Valid responses | 5/6 | 2/2 |
| Prompt + generated tokens, successful responses only | 4,199 | 1,680 |
| Median successful call latency | 4.886 s | 7.4795 s |
| Total successful-call time | 25.214 s | 14.959 s |
| Peak sampled total device VRAM | 2,163 MiB | 2,163 MiB |

The number of attempts was 66.7% lower on this fixture. Successful-response token totals were about 60.0% lower, but the failed periodic attempt has unreported token usage. The event run's median successful call took longer (cold-load influence); peak GPU memory did not decrease. Do **not** claim a 66.7% reduction in energy, peak memory, or end-to-end delay. Failed-call wall time and complete-pipeline energy were not recorded. New runs measure time for failed as well as successful calls.

The supplied `gesture-trials.json` records 10/10 matching expected alert counts on repeated static-image variants, not ten independent real people. `replay-no-model.json` records an earlier 36.083 s evidence clip, one incident and successful simulated operator actions despite model failure. Rerun on the real device and report exact outcomes.

For a **workload estimate only**, an eight-second periodic schedule produces 10,800 VLM attempts in 24 hours; ten completed incidents would schedule 20 event-triggered attempts. Real response needs, false positives and continuous hand-detector workload matter. Do not equate fewer calls with measured energy savings.

## Five-minute demo sequence

1. Show the real hardware and local dashboard. Confirm that the camera is online and the VLM is installed. Briefly wave or hold for less than five seconds; no SOS should appear.
2. A consenting teammate holds an open palm for at least six seconds. Show the alert before any scene output appears. If possible disconnect internet before this step, after local setup, and verify the full pipeline still works.
3. Review provisional AI observations; wait for post-event footage and final analysis. Point to timestamp offsets. If VLM fails, demonstrate that the alert and evidence still exist and disclose the error. Never present invented scene outputs.
4. Review the saved video, acknowledge the incident, simulate dispatch. No real emergency contact.
5. Open **Efficiency benchmark** and explain the actual numbers and trade-offs. Use the recorded fallback if live camera conditions prevent a successful demo; label it as fixture replay.

## Suggested short English pitch

A person may need help without being able to speak or reach a call button. SilentSOS adds a contact-free request channel to existing camera infrastructure. A lightweight local hand detector validates an open-palm gesture for six seconds and raises an immediate alert. Only then does a local vision-language model analyze sampled evidence frames. The alert is independent of AI interpretation; a human stays in control. On our archived fixture, event-triggered scheduling reduced VLM attempts from six to two, with unchanged peak sampled GPU memory. The system is designed to work offline on ordinary edge hardware. This prototype does not replace emergency call systems; it makes assistance more accessible when traditional interaction is unavailable.

## Pre-pitch gates

- Successful live gesture and no-alert negative example on target laptop.
- Successful genuine VLM inference on captured frames and a tested failure case.
- Live recording, playback, acknowledgement, simulated dispatch and deletion.
- Full offline test after all weights and dependencies are installed.
- Rerun benchmark and save measured evidence, or clearly label the supplied run.
- Consent, clear prototype disclaimer and no real dispatch.


## v2 demonstration supplement

See V2_GUIDE.md. The dynamic Signal for Help, adjustable gesture threshold, response timer, and optional Focoos RTMO-S welfare checks are new since the archived benchmark. Demonstrate actual recognition on the target laptop before claiming success. Do not equate horizontal posture with a fall or medical emergency. When optional RTMO is enabled, measure the additional resource cost; do not claim the original 66.7% call reduction is a complete-system v2 result.
