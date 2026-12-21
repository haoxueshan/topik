"""Local integration tests. All writes go to a temporary directory."""

import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import server
from ai_service import KEYS


class Provider(BaseHTTPRequestHandler):
    calls = []

    def do_POST(self):
        assert self.path == "/v1/chat/completions"
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.calls.append(body)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"id":"test", "model":"test", "created":0,
                                    "object":"chat.completion", "choices":[{"index":0,
                                    "finish_reason":"stop", "message":{"role":"assistant", "content":"test-only"}}]}).encode())

    def log_message(self, *args):
        pass


def local():
    return TestClient(server.app, base_url="http://127.0.0.1:8080", client=("127.0.0.1", 45001))


class ServerTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(server, "DATA", Path(directory)))
        self.enterContext(patch.dict(os.environ, AI_API_KEY="", AI_MODEL="", AI_CACHE_ENABLED="true"))
        server.init()
        self.client = self.enterContext(local())

    def test_resources(self):
        self.assertEqual(len(server.AVAILABLE),20)
        for tid in server.AVAILABLE:
            for part in ["L","R"]:
                self.assertEqual(sum(KEYS[tid][part]["pts"]),100)
                self.assertEqual(len(KEYS[tid][part]["ans"]),len(server.TESTS[tid]["q"][part]))
        path = "/papers/102/II/audio/01.mp3"
        for start,end in [(0,1),(2000,3000)]:
            r = self.client.get(path,headers={"Range":f"bytes={start}-{end}"})
            self.assertEqual(r.status_code,206)
            self.assertEqual(r.content,(server.ROOT / path[1:]).read_bytes()[start:end+1])
        self.assertEqual(self.client.get(path,headers={"Range":"bytes=99999999-"}).status_code,416)
        for path in ["/.env","/server.py","/data/active.json","/app/../.env","/papers/%2e%2e/.env"]:
            self.assertEqual(self.client.get(path).status_code,404)

    def test_access(self):
        with patch.object(server,"PASSWORD","secret"), TestClient(server.app) as remote:
            for path in ["/","/api/health","/api/records","/papers/102/II/audio/01.mp3"]:
                self.assertEqual(remote.get(path).status_code,401)
            self.assertTrue(remote.get("/api/health",auth=("topik","secret")).json()["ok"])
        with patch.object(server,"PASSWORD",""), TestClient(server.app) as remote:
            self.assertEqual(remote.get("/").status_code,403)
        self.assertEqual(self.client.post("/api/active",json={},headers={"Origin":"https://example.org"}).status_code,403)

    def test_storage(self):
        for path in ["/api/records","/api/active"]:
            for obj in [{"testId":"102-II","answers":{"W:53":"한글"}},None]:
                self.assertTrue(self.client.post(path,content=json.dumps(obj)).json()["ok"])
                self.assertEqual(self.client.get(path).json(),obj)
        def change(n):
            key=f"102-II-L-{n}"
            server.update("favorites",{"key":key,"on":True})
            server.update("study",{"key":"102-II-L-1","answer":3})
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(change, range(1,21)))
        self.assertEqual(len(self.client.get("/api/favorites").json()),20)
        item = self.client.get("/api/study").json()["items"]["102-II-L-1"]
        self.assertEqual((item["correct"],item["wrong"]),(2,20))

    def test_ai(self):
        provider=HTTPServer(("127.0.0.1",0),Provider)
        self.addCleanup(provider.server_close)
        self.addCleanup(provider.shutdown)
        threading.Thread(target=provider.serve_forever,daemon=True).start()
        Provider.calls.clear()
        request={"key":"102-II-L-1","areas":[{"doc":"paper1","page":4,"top":218,"bottom":910},
                                           {"doc":"script","page":0,"top":262,"bottom":1754}]}
        def ask(**kwargs):
            return self.client.post("/api/explain",json={**request,**kwargs})
        self.assertEqual(ask().status_code,503)
        with patch.dict(os.environ,AI_API_KEY="test",AI_MODEL="test",AI_BASE_URL=f"http://127.0.0.1:{provider.server_port}/v1"):
            self.assertFalse(ask().json()["cached"])
            self.assertTrue(ask().json()["cached"])
            self.assertEqual(len(Provider.calls),1)
            content=Provider.calls[0]["messages"][1]["content"]
            self.assertIn("②",content[0]["text"])
            self.assertIn("包裹箱",content[0]["text"])
            self.assertEqual(sum(c["type"]=="image_url" for c in content),2)
            self.assertFalse(ask(refresh=True).json()["cached"])
            self.assertEqual(len(Provider.calls),2)
            r=self.client.post("/api/writing/review",json={"key":"102-II-W-53","draft":"한국어",
                  "areas":[{"doc":"paper1","page":18,"top":150,"bottom":800}]})
            self.assertEqual(r.json()["text"],"test-only")
            self.assertIn("한국어",Provider.calls[-1]["messages"][1]["content"][0]["text"])
        self.assertTrue(ask().json()["cached"])
        self.assertEqual(ask(key="../.env").status_code,400)
        self.assertEqual(len(Provider.calls),3)
