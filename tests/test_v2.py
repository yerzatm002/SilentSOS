"""Deterministic tests of v2 logic. No live camera, Focoos weights or real SOS."""
from concurrent.futures import Future
from datetime import datetime, timezone
from types import SimpleNamespace
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient
from backend.gesture import GestureController, HandObservation, hand_stage
from backend.pose import WelfareTracker, horizontal_candidates, PoseProcess
from backend.runtime import Runtime
from backend.store import Store
from backend.main import create_app
from tests.test_api import Station


def h(stage, side='Left', wrist=(100,100), scale=50):
    return HandObservation(side,wrist,scale,stage)


def feed(controller, start, stage, steps=4, side='Left', wrist=(100,100)):
    return [result for i in range(steps) if (result:=controller.update(start+i*.1,[h(stage,side,wrist)]))]


def test_dynamic_sequence_and_shared_latch():
    c=GestureController()
    assert feed(c,0,'open')==[]
    assert c.phase==1
    assert feed(c,.4,'tucked')==[]
    assert c.phase==2
    assert feed(c,.8,'closed')==['signal_for_help']
    assert c.phase==3 and c.latched and c.onset==0
    assert not feed(c,1.2,'closed',30)
    assert not feed(c,4.2,'open',80)  # continuous hand, no second alert
    for n in range(6): c.update(12.2+n*.1,[])
    assert not c.latched
    assert feed(c,13,'open',61)==['open_palm']


@pytest.mark.parametrize('stages',[
    [('closed',.0),('closed',.4)],
    [('open',.0),('closed',.4),('closed',.8)],
    [('open',.0),('tucked',.4),('closed',5)],
    [('tucked',.0),('closed',.4)],
])
def test_incorrect_or_interrupted_sequence(stages):
    c=GestureController()
    assert not [kind for stage,start in stages for kind in feed(c,start,stage)]


def test_transition_motion_allowed_but_long_interruption_resets():
    c=GestureController();feed(c,0,'open');feed(c,.4,'tucked')
    assert not feed(c,.8,'other',4)
    assert feed(c,1.2,'closed')==['signal_for_help']
    c=GestureController();feed(c,0,'open');feed(c,.4,'tucked')
    assert not feed(c,.8,'other',9)
    assert not feed(c,1.7,'closed')


def test_different_hand_cannot_complete_signal():
    c=GestureController()
    feed(c,0,'open');feed(c,.4,'tucked')
    assert not feed(c,.8,'closed',side='Right')
    c=GestureController();feed(c,0,'open');feed(c,.4,'tucked')
    assert not feed(c,.8,'closed',wrist=(600,100))
    c=GestureController();feed(c,0,'open');feed(c,.4,'tucked')
    assert c.update(.8,[h('closed'),h('closed',wrist=(110,100))]) is None
    assert not c.latched


def test_configurable_hold_resets_unconfirmed_but_preserves_latched():
    c=GestureController()
    assert not feed(c,0,'open',31)
    c.configure(2)
    assert feed(c,3.1,'open',21)==['open_palm']
    c.configure(10)
    assert c.latched
    assert not feed(c,5.2,'open',120)


def test_stage_geometry_synthetic_landmarks():
    xy=[(.5,.85),(.62,.77),(.7,.72),(.77,.66),(.84,.60)]
    for x in (.63,.53,.43,.33): xy.extend((x,y) for y in (.58,.45,.35,.23))
    def classify(points,side='Left'):
        return hand_stage([SimpleNamespace(x=x,y=y) for x,y in points],640,480,side)
    assert classify(xy)=='open'
    xy[4]=(.48,.65);xy[3]=(.56,.67)
    assert classify(xy)=='tucked'
    for b in (5,9,13,17):
        x=xy[b][0];xy[b+1]=(x,.45);xy[b+2]=(x+.015,.48);xy[b+3]=(x+.025,.59)
    assert classify(xy)=='closed'
    mirrored=[(1-x,y) for x,y in xy]
    assert classify(mirrored,'Right')=='closed'


def pose_detection(horizontal=True, visibility=2):
    points=[[0,0,0] for _ in range(17)]
    for i,coords in {5:(30,40),6:(30,65),11:(150,40),12:(150,65)}.items():
        points[i]=[*coords,visibility]
    if not horizontal:
        for i in (5,6,11,12): points[i][0],points[i][1]=points[i][1],points[i][0]
    return {'bbox':[0,0,200,90] if horizontal else [0,0,90,200], 'conf':.93,'keypoints':points}


def test_pose_geometry_and_welfare_latch():
    boxes=horizontal_candidates([pose_detection()]);assert len(boxes)==1
    assert not horizontal_candidates([pose_detection(False),pose_detection(visibility=0),{}])
    w=WelfareTracker();assert [t for t in range(10) if w.update(t,boxes)]==[4]
    assert not w.update(10,[])
    assert [t for t in range(11,17) if w.update(t,boxes)]==[15]
    w.reset();assert not w.update(0,boxes);assert not w.update(4,boxes) # gap resets
    assert not w.update(5,[[300,300,450,360]]) # different candidate


def test_pose_failure_never_blocks_gesture_alert(tmp_path,monkeypatch):
    monkeypatch.setenv('SILENTSOS_ENABLE_POSE','1')
    monkeypatch.setattr('backend.analysis.analyze_scene',lambda *_a,**_k:{})
    alerts=[]
    r=Runtime(tmp_path,lambda *_:None,lambda *a:alerts.append(a),lambda *_:None,lambda *_:None)
    r.directory.mkdir()
    def fail(_): raise RuntimeError('missing RTMO model')
    monkeypatch.setattr(r.pose,'infer',fail)
    try:
        r._frame(0,b'fixture',True)
        assert isinstance(r.pose_future.exception(timeout=2),RuntimeError)
        for i in range(1,63): r._frame(i/10,b'fixture',True)
        assert len(alerts)==1 and alerts[0][3]=='open_palm'
        assert r.pose_status=='failed'
    finally: r.stop()


def test_welfare_creates_distinct_incident_and_reuses_pipeline(tmp_path,monkeypatch):
    monkeypatch.setenv('SILENTSOS_ENABLE_POSE','1')
    monkeypatch.setattr('backend.analysis.analyze_scene',lambda *_a,**_k:{})
    alerts=[]
    r=Runtime(tmp_path,lambda *_:None,lambda *a:alerts.append(a),lambda *_:None,lambda *_:None)
    r.directory.mkdir()
    boxes=horizontal_candidates([pose_detection()])
    try:
        # Feed already-completed worker replies, not model predictions.
        for t in range(7):
            fut=Future();fut.set_result({'boxes':boxes,'people':1,'latency_ms':8.0})
            r.pose_future=fut;r.pose_timestamp=(t,r.pose_generation);r.pose_next=999
            r._frame(t,b'fixture',False)
        assert len(alerts)==1 and alerts[0][3]=='welfare_check'
        assert r.pose_status=='online'
        for i in range(70):r._frame(7+i/10,b'fixture',True)
        assert [a[3] for a in alerts]==['welfare_check','open_palm']
    finally:r.stop()


def test_settings_and_response_times_persist(tmp_path):
    devices=[]
    class Configurable(Station):
        def configure_hold(self,n):self.hold=n
    def factory(*args):
        device=Configurable(*args);devices.append(device);return device
    with TestClient(create_app(factory,tmp_path)) as client:
        assert client.patch('/api/settings',json={'hold_seconds':3}).json()=={'hold_seconds':3}
        assert devices[0].hold==3 and client.get('/api/status').json()['hold_seconds']==3
        for invalid in [1,11,2.5,'3',True]:
            assert client.patch('/api/settings',json={'hold_seconds':invalid}).status_code==422
        assert client.patch('/api/settings',json={'hold_seconds':3},headers={'Origin':'https://example.com'}).status_code==403
        devices[0].confirm('dynamic','CAM-01',datetime.now(timezone.utc).isoformat(),'signal_for_help')
        url='/incidents/dynamic';item=client.get(url).json()
        assert item['trigger_type']=='signal_for_help' and item['acknowledged_at'] is None
        ack=client.post(url+'/acknowledge').json()['acknowledged_at'];assert ack
        assert client.post(url+'/acknowledge').json()['acknowledged_at']==ack
        sent=client.post(url+'/simulate-dispatch').json();assert sent['acknowledged_at']==ack and sent['dispatched_at']>=ack
        assert client.post(url+'/simulate-dispatch').json()['dispatched_at']==sent['dispatched_at']
        devices[0].confirm('welfare','CAM-01',datetime.now(timezone.utc).isoformat(),'welfare_check')
        direct=client.post('/incidents/welfare/simulate-dispatch').json();assert direct['acknowledged_at']==direct['dispatched_at']
    with TestClient(create_app(factory,tmp_path)) as client:
        assert client.get(url).json()['acknowledged_at']==ack


def test_existing_sqlite_migrates_without_fabricated_timestamps(tmp_path):
    with sqlite3.connect(tmp_path/'incidents.sqlite3') as db:
        db.execute("""CREATE TABLE incidents(id TEXT PRIMARY KEY,camera_id TEXT NOT NULL,created_at TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'open',evidence_status TEXT NOT NULL DEFAULT 'recording',analysis_status TEXT NOT NULL DEFAULT 'pending',analysis TEXT,analysis_error TEXT)""")
        db.execute("INSERT INTO incidents(id,camera_id,created_at,status) VALUES('old','CAM','2026-01-01','acknowledged')")
    item=Store(tmp_path).get('old')
    assert item['trigger_type']=='open_palm' and item['status']=='acknowledged' and item['acknowledged_at'] is None


def test_pose_sample_preview_uses_actual_input_and_keypoints():
    import base64
    from io import BytesIO
    from PIL import Image
    from backend.pose_worker import infer
    jpeg=BytesIO();Image.new('RGB',(200,90),(0,0,0)).save(jpeg,format='JPEG')
    det=pose_detection();fixture=SimpleNamespace(**det)
    model=SimpleNamespace(infer=lambda *args,**kwargs:SimpleNamespace(detections=[fixture]))
    result=infer(model,jpeg.getvalue())
    assert horizontal_candidates(result['detections'])
    preview=Image.open(BytesIO(base64.b64decode(result['preview'])))
    assert preview.size==(200,90)
    assert max(preview.getpixel((90,40)))>100  # visible shoulder-to-hip connection


def test_pose_preview_endpoint_no_cache(tmp_path):
    class PreviewStation(Station):
        def latest_pose_jpeg(self): return b'jpeg preview fixture'
    with TestClient(create_app(PreviewStation,tmp_path)) as client:
        reply=client.get('/api/pose-preview');assert reply.status_code==200
        assert reply.content==b'jpeg preview fixture' and reply.headers['cache-control']=='no-store'


def test_runtime_dynamic_signal_uses_actual_onset_for_evidence(tmp_path,monkeypatch):
    monkeypatch.setenv('SILENTSOS_ENABLE_POSE','0')
    monkeypatch.setattr('backend.analysis.analyze_scene',lambda *_a,**_k:{})
    alerts=[];clips=[]
    monkeypatch.setattr('backend.runtime.write_clip',lambda path,frames:clips.append((frames[0][0],frames[-1][0])))
    r=Runtime(tmp_path,lambda *_:None,lambda *a:alerts.append(a),lambda *_:None,lambda *_:None)
    r.directory.mkdir()
    try:
        for n in range(400):
            t=n/10
            stage='open' if 20<=t<20.4 else 'tucked' if 20.4<=t<20.8 else 'closed' if 20.8<=t<21.4 else None
            r._frame(t,b'fixture',[h(stage)] if stage else [])
        assert len(alerts)==1 and alerts[0][3]=='signal_for_help'
    finally:r.stop()
    assert clips==[(5.0,36.0)]


def test_stale_pose_sample_cannot_confirm_welfare(tmp_path,monkeypatch):
    monkeypatch.setenv('SILENTSOS_ENABLE_POSE','1')
    alerts=[]
    r=Runtime(tmp_path,lambda *_:None,lambda *a:alerts.append(a),lambda *_:None,lambda *_:None)
    r.directory.mkdir()
    try:
        boxes=horizontal_candidates([pose_detection()])
        for t in range(5):r.welfare.update(t,boxes)
        r.welfare.latched=False
        fut=Future();fut.set_result({'boxes':boxes,'people':1,'latency_ms':5000,'preview':b'fixture'})
        r.pose_future=fut;r.pose_timestamp=(5,r.pose_generation);r.pose_next=999
        r._frame(10,b'fixture',False)
        assert not alerts and r.pose_preview is None and 'stale' in r.pose_detail
    finally:r.stop()
