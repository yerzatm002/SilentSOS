"""Experimental horizontal-posture welfare checks, not fall/diagnosis detection."""
import base64
import json
import math
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
from time import perf_counter


def horizontal_candidates(detections):
    """RTMO COCO shoulder/hip landmarks plus wide bounding box. Fail on missing evidence."""
    candidates = []
    for d in detections:
        try:
            box = [float(v) for v in d['bbox']]
            x1,y1,x2,y2 = box
            points = d['keypoints']
            conf = float(d['conf'])
            if not all(math.isfinite(v) for v in box+[conf]) or conf < .5:
                continue
            if x2-x1 < 24 or y2-y1 < 12 or x2-x1 < 1.15*(y2-y1):
                continue
            joints = [[float(v) for v in points[i][:3]] for i in (5,6,11,12)]
            if any(len(p)!=3 or not all(math.isfinite(v) for v in p) or p[2]<.5 for p in joints):
                continue
            dx = abs((joints[0][0]+joints[1][0]-joints[2][0]-joints[3][0])/2)
            dy = abs((joints[0][1]+joints[1][1]-joints[2][1]-joints[3][1])/2)
            if dx >= max(10,1.7*dy):
                candidates.append(box)
        except (KeyError, TypeError, ValueError, IndexError, OverflowError):
            continue
    return candidates


def iou(a,b):
    w=max(0,min(a[2],b[2])-max(a[0],b[0])); h=max(0,min(a[3],b[3])-max(a[1],b[1]))
    union=(a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-w*h
    return w*h/union if union>0 else 0


class WelfareTracker:
    hold = 4.0
    max_gap = 3.0

    def __init__(self):
        self.reset()

    def reset(self):
        self.onset = self.last = self.box = None
        self.samples = 0
        self.latched = False

    def update(self, now, boxes):
        if self.last is not None and (now-self.last > self.max_gap or now < self.last):
            self.reset()
        if not boxes:
            self.reset()
            return False
        if self.box is not None:
            matches = [b for b in boxes if iou(b,self.box)>=.3]
            if len(matches) != 1:
                self.reset()
                return False
            box=matches[0]
        else:
            if len(boxes)!=1:
                return False  # ambiguous scene; no claim about identity
            box=boxes[0]
            self.onset=now
        self.last=now; self.box=box; self.samples+=1
        if self.samples>=3 and now-self.onset>=self.hold and not self.latched:
            self.latched=True
            return True
        return False


class PoseProcess:
    """One persistent local subprocess; allows an independent Focoos venv.

    The capture thread never invokes this synchronously. Timeouts kill the worker;
    it is not allowed to queue frames or make cloud inference calls.
    """
    def __init__(self, python=None):
        self.python=python or sys.executable
        self.process=None
        self.lock=threading.Lock()
        self.closed=False
        self.messages=queue.Queue(maxsize=4)

    def _read(self, process):
        try:
            for line in process.stdout:
                if line.startswith('POSE_JSON '):
                    try: self.messages.put_nowait(json.loads(line[10:]))
                    except (ValueError,queue.Full): break
        finally:
            try: self.messages.put_nowait({'error':'Focoos worker stopped. Check local SDK/model setup.'})
            except queue.Full: pass

    def _start(self):
        with self.lock:
            if self.closed: raise RuntimeError('Pose worker closed')
            if self.process is not None: return
            env=dict(os.environ,CUDA_VISIBLE_DEVICES='-1',PYTHONUNBUFFERED='1')
            worker=Path(__file__).with_name('pose_worker.py')
            self.process=subprocess.Popen([self.python,str(worker)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                text=True,encoding='utf-8',bufsize=1,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            threading.Thread(target=self._read,args=(self.process,),daemon=True).start()
        message=self._receive(60)
        if message.get('status')!='ready': raise RuntimeError('Unexpected Focoos startup response')

    def _receive(self, timeout):
        try: message=self.messages.get(timeout=timeout)
        except queue.Empty:
            self.close()
            raise RuntimeError('Local Focoos worker timed out')
        if message.get('error'): raise RuntimeError(str(message['error']))
        return message

    def infer(self, jpeg):
        self._start()
        start=perf_counter()
        with self.lock:
            if self.closed or self.process is None: raise RuntimeError('Pose worker closed')
            self.process.stdin.write(json.dumps({'jpeg':base64.b64encode(jpeg).decode('ascii')})+'\n')
            self.process.stdin.flush()
        message=self._receive(20)
        return {'boxes':horizontal_candidates(message['detections']), 'people':len(message['detections']),
                'latency_ms':round((perf_counter()-start)*1000,1),
                'preview':base64.b64decode(message['preview'],validate=True) if message.get('preview') else None}

    def close(self):
        with self.lock:
            self.closed=True
            p=self.process
            if p is not None:
                if p.poll() is None: p.kill()
                try: p.wait(timeout=5)
                except subprocess.TimeoutExpired: pass
                if p.stdin:
                    try: p.stdin.close()
                    except OSError: pass
