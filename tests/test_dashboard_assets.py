"""Check the complete static dashboard is served, including archived metrics."""
from html.parser import HTMLParser
from pathlib import Path
import re
import shutil
import subprocess

from fastapi.testclient import TestClient
from backend.main import create_app


class StaticStation:
    def __init__(self, *_): pass
    def start(self): pass
    def stop(self): pass
    def latest_jpeg(self): return None


class IDs(HTMLParser):
    def __init__(self): super().__init__();self.ids=[]
    def handle_starttag(self, tag, attrs):
        for k,v in attrs:
            if k=='id': self.ids.append(v)


def test_dashboard_served_and_all_element_references_resolve(tmp_path):
    with TestClient(create_app(StaticStation,tmp_path)) as client:
        html=client.get('/'); assert html.status_code==200
        css=client.get('/app.css'); assert css.status_code==200
        js=client.get('/app.js'); assert js.status_code==200
        assert client.get('/mark.svg').status_code==200
        assert 'SilentSOS' in html.text and '/app.css' in html.text and '/app.js' in html.text
        parser=IDs();parser.feed(html.text)
        assert len(parser.ids)==len(set(parser.ids))
        refs=re.findall(r"(?:\$|text|show|tag)\(\s*['\"]([^'\"]+)['\"]",js.text)
        assert set(refs) <= set(parser.ids), set(refs)-set(parser.ids)
        assert '/api/status' in js.text and '/incidents' in js.text and '/events' in js.text
        if shutil.which('node'):
            path=tmp_path/'app.js';path.write_text(js.text,encoding='utf-8');subprocess.run(['node','--check',str(path)],check=True)


def test_benchmark_endpoint_uses_archived_local_results(tmp_path):
    with TestClient(create_app(StaticStation,tmp_path)) as client:
        response=client.get('/api/benchmarks');assert response.status_code==200
        report=response.json();assert set(report)=={'comparison','gesture_trials'}
        assert response.headers['cache-control']=='no-store'
        if report['comparison']:
            assert {'periodic','event'} <= report['comparison'].keys()
