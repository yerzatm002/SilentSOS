"""Optional live browser smoke test on a workstation with loopback access.
Run explicitly with SILENTSOS_BROWSER_TEST=1 and Playwright installed.
Uses a controlled runtime; does not claim live hand or VLM validation.
"""
import os
import shutil
import socket
import threading
import time
from datetime import datetime, timezone

import cv2
import numpy as np
import pytest
import uvicorn

from backend.evidence import write_clip
from backend.main import create_app

pytestmark = pytest.mark.skipif(os.getenv('SILENTSOS_BROWSER_TEST') != '1',
                                reason='Opt-in workstation browser test; requires loopback browser access')


@pytest.fixture
def browser_station(tmp_path):
    pw = pytest.importorskip('playwright.sync_api')
    chromium = os.getenv('SILENTSOS_CHROMIUM') or shutil.which('chromium')
    jpeg_ok, jpeg = cv2.imencode('.jpg', np.full((240, 320, 3), (55, 75, 65), np.uint8))
    assert jpeg_ok
    frame = jpeg.tobytes()
    devices = []

    class FixtureRuntime:
        def __init__(self, path, on_status, on_confirm, on_evidence, on_analysis):
            self.path, self.status, self.confirm, self.evidence, self.analysis = path, on_status, on_confirm, on_evidence, on_analysis
            devices.append(self)
        def start(self):
            self.status(dict(camera_id='CAM-TEST', camera_status='online', camera_detail='Controlled test camera', gesture_seconds=0, latched=False, model='test-fixture'))
        def stop(self): pass
        def latest_jpeg(self): return frame

    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
    server=uvicorn.Server(uvicorn.Config(create_app(FixtureRuntime,tmp_path),host='127.0.0.1',port=port,log_level='warning'))
    thread=threading.Thread(target=server.run,daemon=True);thread.start()
    try:
        deadline=time.monotonic()+10
        while not server.started and time.monotonic()<deadline: time.sleep(.025)
        assert server.started
        with pw.sync_playwright() as p:
            browser=p.chromium.launch(executable_path=chromium,headless=True)
            try:
                page=browser.new_page(viewport={'width':1360,'height':920})
                yield page,devices[0],frame,f'http://127.0.0.1:{port}'
            finally: browser.close()
    finally:
        server.should_exit=True;thread.join(timeout=10)


def test_dashboard_live_events_review_and_delete(browser_station):
    page,device,frame,url=browser_station
    errors=[];page.on('pageerror',lambda err:errors.append(str(err)))
    page.goto(url,wait_until='domcontentloaded')
    page.wait_for_function("document.querySelector('#connection').textContent === 'LIVE EVENTS'")
    page.wait_for_function("document.querySelector('#camera-stat').textContent === 'Online'")
    device.status({'gesture_seconds':5.0,'latched':False})
    page.wait_for_function("document.querySelector('#gesture-time').textContent === '5.0'")
    assert not page.locator('#alert').is_visible()
    device.confirm('browsercase','CAM-TEST',datetime.now(timezone.utc).isoformat())
    device.status({'gesture_seconds':6.,'latched':True})
    page.locator('#alert').wait_for(state='visible')
    assert page.locator('#open-count').inner_text()=='1'
    assert page.locator('#analysis-status').inner_text().lower()=='pending'
    device.analysis('browsercase','failed',None,'Fixture VLM unavailable')
    page.get_by_text('Fixture VLM unavailable').wait_for()
    assert page.locator('#alert').is_visible()
    write_clip(device.path/'evidence'/'browsercase.mp4',[(0,frame),(1,frame)])
    device.evidence('browsercase',True)
    page.locator('#evidence-video').wait_for(state='visible')
    assert page.locator('#evidence-video').get_attribute('src')=='/incidents/browsercase/evidence'
    page.locator('#acknowledge').click();page.wait_for_function("document.querySelector('#incident-status').textContent === 'Acknowledged'")
    assert not page.locator('#alert').is_visible()
    page.locator('#dispatch').click();page.wait_for_function("document.querySelector('#incident-status').textContent === 'Dispatch simulated'")
    page.locator('.benchmark summary').click();page.get_by_text('Fewer VLM attempts',exact=True).wait_for()
    device.status({'camera_status':'offline','camera_detail':'Fixture disconnected','gesture_seconds':0,'latched':False})
    page.wait_for_function("document.querySelector('#camera-stat').textContent === 'Offline'")
    page.locator('#delete').click();page.get_by_role('button',name='Delete permanently').click();page.wait_for_function("document.querySelector('#total-count').textContent === '0'")
    assert page.locator('#empty-incident').is_visible()
    assert not (device.path/'evidence'/'browsercase.mp4').exists()
    assert not errors
