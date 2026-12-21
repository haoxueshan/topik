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
from ai_service import KEYS, complete


class Provider(BaseHTTPRequestHandler):
    calls = []

    def do_POST(self):
        assert self.path == "/v1/chat/completions"
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.calls.append(body)
        content = ("## 重点词汇\n소포：包裹\n## 核心语法\n-고 싶다：想做某事"
                   if "## 重点词汇" in body["messages"][0]["content"] else "test-only")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"id":"test", "model":"test", "created":0,
                                    "object":"chat.completion", "choices":[{"index":0,
                                    "finish_reason":"stop", "message":{"role":"assistant", "content":content}}]}).encode())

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

    def test_clear_practice(self):
        attempts = [
            {"id": "exam", "mode": "exam", "testId": "102-II"},
            {"id": "practice", "mode": "practice", "testId": "102-II"},
            {"id": "redo", "mode": "redo", "testId": "102-II"},
            {"id": "other", "mode": "practice", "testId": "96-II"},
        ]
        records = {"attempts": attempts, "prefs": {"level":"II"}, "mastered": {"102-II|L:1":12}}
        server.update("records", records)
        server.update("active", {"testId":"102-II", "mode":"exam"})
        server.update("favorites", {"key":"102-II-L-1", "on":True})
        server.write("explanations/102-II-L-1", {"text":"saved"})
        for key in ("102-II-L-1", "102-II-R-1", "102-I-L-1", "96-II-L-2"):
            server.update("study", {"key":key,"answer":3})
        server.update("study", {"key":"102-II-W-53","draft":"한글"})
        path="/api/study/clear"
        before=server.read("study")
        for bad in ({}, {"scope":""}, {"scope":"102"}, {"scope":"102-I-W"},
                    {"scope":"all","includeAttempts":"false"}, {"scope":"102-II-R","includeAttempts":True}):
            self.assertEqual(self.client.post(path,json=bad).status_code,400)
        self.assertEqual(server.read("study"),before)
        result=self.client.post(path,json={"scope":"102-II-L"}).json()
        self.assertEqual(result["count"],1)
        self.assertNotIn("102-II-L-1",result["study"]["items"])
        self.assertEqual(result["study"]["last"],"102-II-W-53")
        self.assertEqual(result["study"]["items"]["102-II-W-53"]["draft"],"한글")
        self.assertEqual(server.read("records"),records)
        result=self.client.post(path,json={"scope":"102-II","includeAttempts":True}).json()
        self.assertEqual(set(result["study"]["items"]),{"102-I-L-1","96-II-L-2"})
        self.assertNotIn("last",result["study"])
        self.assertEqual(result["deleted"],["practice","redo"])
        self.assertEqual(server.read("records")["attempts"],[attempts[0],attempts[3]])
        self.client.post(path,json={"scope":"all","includeAttempts":True}).raise_for_status()
        self.assertEqual(server.read("study"),{"items":{}})
        self.assertEqual(server.read("records"),{**records,"attempts":attempts[:1]})
        self.assertEqual(server.read("active"),{"testId":"102-II","mode":"exam"})
        self.assertEqual(server.read("favorites"),["102-II-L-1"])
        self.assertEqual(server.read("explanations/102-II-L-1"),{"text":"saved"})

    def test_short_explanation_settings(self):
        with patch.dict(os.environ, AI_API_KEY="test", AI_MODEL="qwen3.8-max",
                        AI_BASE_URL="https://cn-beijing.maas.qianwenaiapi.com/compatible-mode/v1",
                        AI_MAX_TOKENS="8192"), patch("openai.OpenAI") as sdk:
            create = sdk.return_value.__enter__.return_value.chat.completions.create
            complete("test", [], writing=False)
            self.assertEqual(create.call_args.kwargs["extra_body"], {"enable_thinking": False})
            self.assertEqual(create.call_args.kwargs["max_tokens"], 1200)
            complete("test", [], writing=True)
            self.assertNotIn("extra_body", create.call_args.kwargs)
            self.assertEqual(create.call_args.kwargs["max_tokens"], 8192)
            os.environ.update(AI_MAX_TOKENS="800", AI_BASE_URL="https://example.org/v1")
            complete("test", [], writing=False)
            self.assertEqual(create.call_args.kwargs["max_tokens"], 800)
            self.assertNotIn("extra_body", create.call_args.kwargs)

    def test_existing_notes(self):
        name = "explanations/102-II-L-1"
        for grammar in ("4. 本题全部重要语法", "重点语法"):
            old = {"answer": 2, "text": f"## 答案依据\n②\n## 选项辨析\n其他\n## {grammar}\n고 싶다\n"
                   "## 核心词汇\n소포\n## 6. TOPIK 解题技巧\n其他"}
            server.write(name, old)
            result = self.client.post("/api/explain", json={"key":"102-II-L-1","cacheOnly":True})
            self.assertEqual(result.json(), {"text":"## 重点词汇\n소포\n\n## 核心语法\n고 싶다", "cached":True})
            self.assertEqual(server.read(name), old)

    def test_expanded_legacy_notes(self):
        name = "explanations/102-II-L-1"
        words = "\n".join(f"| 단어{i} | 词{i} |" for i in range(1, 11))
        grammar = "\n".join(f"**语法{i}**\n原文作用：用法{i}" for i in range(1, 6))
        old = {"answer": 2, "text": f"## 4. 本题全部重要语法\n**指令**\n原文作用：题干\n{grammar}\n"
                                   f"## 5. 核心词汇\n| 词 | 释义 |\n|---|---|\n{words}\n## 6. 技巧\n略"}
        server.write(name, old)
        result = self.client.post("/api/explain", json={"key":"102-II-L-1", "cacheOnly":True}).json()
        self.assertTrue(result["cached"])
        self.assertEqual(result["text"].count("| 단어"), 8)
        self.assertEqual(result["text"].count("原文作用"), 4)
        self.assertNotIn("指令", result["text"])
        self.assertEqual(server.read(name), old)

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
        with patch.dict(os.environ,AI_API_KEY="test",AI_MODEL="test",AI_BASE_URL=f"http://127.0.0.1:{provider.server_port}/v1",AI_MAX_TOKENS="8192"):
            generated = ask().json()
            self.assertFalse(generated["cached"])
            self.assertEqual(generated["text"],"## 重点词汇\n소포：包裹\n\n## 核心语法\n-고 싶다：想做某事")
            self.assertTrue(ask().json()["cached"])
            self.assertEqual(len(Provider.calls),1)
            self.assertEqual(Provider.calls[0]["max_tokens"],1200)
            prompt = Provider.calls[0]["messages"][0]["content"]
            self.assertIn("6–8 个", prompt)
            self.assertIn("3–4 个", prompt)
            self.assertEqual([s for s in prompt.splitlines() if s.startswith("## ")],["## 重点词汇","## 核心语法"])
            self.assertNotIn("enable_thinking",Provider.calls[0])
            content=Provider.calls[0]["messages"][1]["content"]
            self.assertIn("②",content[0]["text"])
            self.assertIn("包裹箱",content[0]["text"])
            self.assertEqual(sum(c["type"]=="image_url" for c in content),2)
            self.assertFalse(ask(refresh=True).json()["cached"])
            self.assertEqual(len(Provider.calls),2)
            r=self.client.post("/api/writing/review",json={"key":"102-II-W-53","draft":"한국어",
                  "areas":[{"doc":"paper1","page":18,"top":150,"bottom":800}]})
            self.assertEqual(r.json()["text"],"test-only")
            self.assertEqual(Provider.calls[-1]["max_tokens"],8192)
            self.assertIn("한국어",Provider.calls[-1]["messages"][1]["content"][0]["text"])
        self.assertTrue(ask().json()["cached"])
        self.assertEqual(ask(key="../.env").status_code,400)
        self.assertEqual(len(Provider.calls),3)
