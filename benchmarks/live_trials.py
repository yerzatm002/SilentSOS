"""Consented, guided live gesture validation. No video or images are saved.
Stop the dashboard before running; the test uses the same camera directly.
This measures detection on this setup, not real-world clinical effectiveness.
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from time import perf_counter

import cv2

from backend.gesture import GestureTimer, HandDetector


def percentile(values, proportion):
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered)-1, int(proportion*(len(ordered)-1)))], 2)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--camera', type=int, default=0)
    p.add_argument('--pairs', type=int, default=5, choices=range(1,11), help='Positive and negative trial pairs; default: ten total')
    p.add_argument('--out', type=Path, default=Path('benchmarks/live-trials.json'))
    args = p.parse_args()
    cap = cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        raise SystemExit('Camera unavailable. Stop other camera applications.')
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    detector = HandDetector()
    rows = []
    negatives = ['Brief open palm (under 5 seconds)', 'Wave normally (do not hold)', 'Closed fist', 'Hand at rest', 'Two-finger gesture']
    try:
        for n in range(args.pairs * 2):
            positive = n % 2 == 0
            instruction = 'Hold a visible open palm for at least 7 seconds' if positive else negatives[(n//2) % len(negatives)]
            answer = input(f'Trial {n+1}/{args.pairs*2}: {instruction}. Enter to start, S to skip, Q to quit: ').strip().lower()
            if answer == 'q': break
            if answer == 's': continue
            timer = GestureTimer(); marks = []; processing = []; frames = 0; errors = 0; started = perf_counter(); aborted = False
            while perf_counter() - started < 9:
                ok, image = cap.read()
                if not ok:
                    errors += 1
                    aborted = True
                    break
                t = perf_counter()
                height,width = image.shape[:2]; scale = min(1.,640/max(height,width))
                if scale < 1: image = cv2.resize(image,(round(width*scale),round(height*scale)))
                detected = detector.detect(image)
                now = perf_counter(); processing.append((now-t)*1000); frames += 1
                if timer.update(now, detected): marks.append(round(now-started,3))
                cv2.putText(image, f'Trial {n+1} | hold {timer.seconds:.1f}/6s | alerts {len(marks)}', (10,30), cv2.FONT_HERSHEY_SIMPLEX, .55, (0,255,255), 2)
                cv2.imshow('SilentSOS - live validation (Q cancels trial)', image)
                if cv2.waitKey(1) & 0xFF == ord('q'):
                    aborted=True;break
            cv2.destroyAllWindows()
            correct = None if aborted else len(marks)==int(positive)
            row = dict(trial=n+1, instruction=instruction, expected_alerts=int(positive), alerts_s=marks,
                       completed=not aborted, matched=correct, frames=frames, capture_errors=errors,
                       median_detector_ms=round(median(processing),2) if processing else None,
                       p95_detector_ms=percentile(processing,.95))
            rows.append(row); print(json.dumps(row))
    finally:
        detector.close(); cap.release(); cv2.destroyAllWindows()
    usable = [r for r in rows if r['completed']]
    result = dict(recorded_at=datetime.now(timezone.utc).isoformat(), source='consented guided live trials',
                  trials=rows, completed=len(usable), matched=sum(r['matched'] is True for r in usable),
                  missed_positive=sum(r['expected_alerts']==1 and len(r['alerts_s'])==0 for r in usable),
                  negative_trials_with_alert=sum(r['expected_alerts']==0 and len(r['alerts_s'])>0 for r in usable),
                  limitations='Small guided sample; not an estimate of population accuracy. No video retained.')
    args.out.parent.mkdir(parents=True,exist_ok=True);args.out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(result,indent=2))


if __name__ == '__main__': main()
