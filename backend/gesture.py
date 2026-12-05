"""Local hand geometry and monotonic gesture state."""
from math import hypot


class GestureTimer:
    hold = 6.0
    tolerance = 0.3

    def __init__(self):
        self.reset()

    def reset(self):
        self.onset = None
        self.last_seen = None
        self.seconds = 0.0
        self.latched = False

    def update(self, now: float, detected: bool) -> bool:
        if self.last_seen is not None and now - self.last_seen > self.tolerance + 1e-8:
            self.reset()
        if not detected:
            return False
        if self.onset is None:
            self.onset = now
        self.last_seen = now
        self.seconds = min(self.hold, now - self.onset)
        if self.seconds >= self.hold and not self.latched:
            self.latched = True
            return True
        return False


def open_palm(points, width, height, handedness):
    """Use pixel-space angles (independent of aspect ratio or mirror setting)."""
    xy = [(p.x * width, p.y * height) for p in points]

    def distance(a, b):
        return hypot(xy[a][0] - xy[b][0], xy[a][1] - xy[b][1])

    def straight(a, b, c):
        ab, bc, ac = distance(a, b), distance(b, c), distance(a, c)
        # Cosine rule: joint angle exceeds approximately 145 degrees.
        return ab * bc > 0 and ac * ac > ab * ab + bc * bc + 1.64 * ab * bc

    palm = distance(0, 9)
    if palm < 8 or xy[9][1] > xy[0][1] - 0.25 * palm:
        return False
    # MediaPipe assigns handedness in selfie coordinates. The winding of the
    # wrist/index/pinky triangle changes sign for a mirror or dorsal view.
    # Reject edge-on hands with little projected palm area.
    wx, wy = xy[0]
    cross = (xy[5][0] - wx) * (xy[17][1] - wy) - (xy[5][1] - wy) * (xy[17][0] - wx)
    if handedness not in {"Left", "Right"}:
        return False
    facing = -cross if handedness == "Left" else cross
    if facing < 0.16 * palm * palm:
        return False
    if not straight(2, 3, 4) or distance(4, 17) < 1.05 * distance(5, 17):
        return False
    return all(straight(base, base + 1, base + 3)
               and distance(0, base + 3) > distance(0, base + 1) + 0.2 * palm
               for base in (5, 9, 13, 17))


class HandDetector:
    def __init__(self):
        import mediapipe as mp
        self.hands = mp.solutions.hands.Hands(
            max_num_hands=2, model_complexity=0,
            min_detection_confidence=0.6, min_tracking_confidence=0.55,
        )

    def observe(self, frame):
        import cv2
        result = self.hands.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        height, width = frame.shape[:2]
        observed = []
        for hand, side in zip(result.multi_hand_landmarks or [], result.multi_handedness or []):
            estimate = side.classification[0]
            if estimate.score < 0.6:
                continue
            points = hand.landmark
            wrist = (points[0].x * width, points[0].y * height)
            scale = hypot((points[9].x-points[0].x)*width, (points[9].y-points[0].y)*height)
            observed.append(HandObservation(estimate.label, wrist, scale,
                            hand_stage(points, width, height, estimate.label)))
        return observed

    def detect(self, frame):
        return any(h.stage == 'open' for h in self.observe(frame))

    def close(self):
        self.hands.close()


# Shared lightweight tracker: both activation methods use the same landmarks.
from dataclasses import dataclass


@dataclass(frozen=True)
class HandObservation:
    side: str
    wrist: tuple
    scale: float
    stage: str  # open, tucked, closed, other


def hand_stage(points, width, height, handedness):
    """Classify the three observed poses; unknown/occluded poses fail closed.

    Thumb visibility is often lost in the final pose; we require the preceding
    tucked-thumb state and a curled hand, not a medical or intent inference.
    """
    if len(points) != 21:
        return 'other'
    if open_palm(points, width, height, handedness):
        return 'open'
    xy = [(p.x * width, p.y * height) for p in points]
    def d(a, b):
        return hypot(xy[a][0] - xy[b][0], xy[a][1] - xy[b][1])
    palm = d(0, 9)
    if palm < 8 or handedness not in {'Left', 'Right'}:
        return 'other'
    def straight(a, b, c):
        ab, bc, ac = d(a, b), d(b, c), d(a, c)
        return ab * bc > 0 and ac * ac > ab * ab + bc * bc + 1.64 * ab * bc
    # Thumb tip is near the interior of the projected palm, rather than outside it.
    center = tuple(sum(xy[i][k] for i in (0, 5, 9, 13, 17)) / 5 for k in (0, 1))
    tucked = (hypot(xy[4][0]-center[0], xy[4][1]-center[1]) < .68*palm
              and d(4, 17) < 1.15*d(5, 17))
    extended = [straight(b, b+1, b+3) and d(0,b+3) > d(0,b+1)+.2*palm for b in (5,9,13,17)]
    curled = [not straight(b,b+1,b+3) and d(0,b+3) < d(0,b+1)+.12*palm for b in (5,9,13,17)]
    wx,wy = xy[0]
    cross = (xy[5][0]-wx)*(xy[17][1]-wy)-(xy[5][1]-wy)*(xy[17][0]-wx)
    facing = -cross if handedness == 'Left' else cross
    if facing >= .16*palm*palm and all(extended) and tucked:
        return 'tucked'
    if all(curled) and tucked:
        return 'closed'
    return 'other'


class GestureController:
    """Single candidate, monotonic FSM, shared latch for both SOS methods.

    Association uses handedness, nearest wrist and scale, not identity. Ambiguous
    matches reset a candidate. No guarantee of identity through occlusions.
    """
    tolerance = .3
    stage_dwell = .12
    transition_tolerance = .6
    sequence_timeout = 4.0

    def __init__(self, hold=6):
        self.hold = float(hold)
        self.reset()

    def reset(self):
        self.onset = self.last_seen = self.open_since = None
        self.seconds = 0.0
        self.latched = False
        self.track = None
        self.phase = 0
        self.stage = None
        self.stage_since = None
        self.sequence_start = None
        self.release_since = None
        self.last_trigger = None

    def configure(self, hold):
        if self.hold != float(hold):
            self.hold = float(hold)
            if not self.latched:
                self.reset()

    def _associated(self, observations):
        candidates = [h for h in observations if h.side == self.track.side
                      and .5 <= h.scale / max(self.track.scale, 1e-8) <= 2
                      and hypot(h.wrist[0]-self.track.wrist[0], h.wrist[1]-self.track.wrist[1]) <= 1.1*max(h.scale,self.track.scale)]
        return candidates[0] if len(candidates)==1 else None

    def update(self, now, observations):
        # Boolean compatibility for legacy deterministic fixture and benchmark calls.
        if isinstance(observations, bool):
            observations = [HandObservation('Left',(0,0),1,'open')] if observations else []
        if self.latched:
            h = self._associated(observations) if self.track else None
            if h is not None and h.stage in ('open','tucked','closed'):
                self.track = h
                self.release_since = None
            elif self.release_since is None:
                self.release_since = now
            elif now - self.release_since > self.tolerance + 1e-8:
                self.reset()
            return None
        if self.last_seen is not None and now - self.last_seen > self.tolerance + 1e-8:
            self.reset()
        if self.track is None:
            palms = [h for h in observations if h.stage == 'open']
            if len(palms) != 1:
                return None
            h = palms[0]
            self.track = h
            self.onset = self.open_since = self.sequence_start = now
        else:
            h = self._associated(observations)
            if h is None:
                # A visible different/ambiguous hand cannot finish the sequence.
                if observations:
                    self.reset()
                return None
        self.track = h
        self.last_seen = now
        if h.stage != self.stage:
            self.stage, self.stage_since = h.stage, now
        stable = now - self.stage_since + 1e-8 >= self.stage_dwell
        if h.stage == 'open':
            if self.open_since is None:
                self.open_since = self.onset = self.sequence_start = now
                self.phase = 0
            self.seconds = min(self.hold, now-self.open_since)
            if stable and self.phase == 0:
                self.phase = 1
            if self.seconds + 1e-8 >= self.hold:
                return self._fire('open_palm', self.open_since)
        else:
            self.open_since = None
            self.seconds = 0.0
            if self.sequence_start is None or now-self.sequence_start > self.sequence_timeout:
                self.reset()
                return None
            if h.stage == 'tucked' and self.phase in (1,2):
                if stable: self.phase = 2
            elif h.stage == 'closed' and self.phase == 2:
                if stable:
                    self.phase = 3
                    return self._fire('signal_for_help', self.sequence_start)
            elif h.stage != 'other' or now-self.stage_since > self.transition_tolerance:
                self.reset()
        return None

    def _fire(self, kind, onset):
        self.latched = True
        self.onset = onset
        self.last_trigger = kind
        self.release_since = None
        return kind
