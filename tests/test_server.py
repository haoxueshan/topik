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
from ai_service import KEYS, complete, parse_lesson, stem_info


BASE = {
    "wordOrigins":[{"type":"unknown","original":None,"language":None,"status":"unknown"}],
    "words": [["고르시면", "고르다", "动词", "挑选", "상자를 고르다"]],
    "grammar": [["V-(으)시면 되다", "您只要……就行", "原文", "이쪽에서 고르시면 돼요.", "고르시면 돼요", "您在这边选就行。"]],
}
RAW = {
    "source": "이쪽에서 고르시면 돼요.",
    "words": BASE["words"],
    "grammar": [["原文", "이쪽에서 【고르시면 돼요】.", "V-(으)시면 되다", "您只要……就行", "您在这边选就行。"]]
}
WORD = {"change": "错误变形", "examples": [["선물을 골랐어요.", "选好了礼物。"]]}
GRAMMAR = {"rules": [["无收音", "-시면 되다", "가다 → 가시면 돼요"]], "change": "고르다 → 고르시면 돼요",
           "parts": "시 表敬意", "usage": "给顾客说明步骤", "examples": [["여기 앉으시면 돼요.", "您坐这里就行。"]]}
AREAS = [{"doc": "paper1", "page": 4, "top": 218, "bottom": 910},
         {"doc": "script", "page": 0, "top": 265, "bottom": 1754}]


class Provider(BaseHTTPRequestHandler):
    calls = []

    def do_POST(self):
        assert self.path == "/v1/chat/completions"
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.calls.append(body)
        content = json.dumps(RAW) if '"words"' in body["messages"][0]["content"] else "test-only"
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

    def test_frontend_cache(self):
        entry = (server.ROOT / "app/index.html").read_bytes()
        for path in ("/", "/index.html", "/app/", "/app/index.html?ipad=1228"):
            with self.subTest(path=path):
                head = self.client.head(path)
                self.assertEqual(head.status_code, 200)
                self.assertEqual(head.content, b"")
                self.assertEqual(head.headers["cache-control"], "no-store")
                for validator in ({"If-None-Match":head.headers["etag"]},
                                  {"If-Modified-Since":head.headers["last-modified"]}):
                    page = self.client.get(path, headers=validator)
                    self.assertEqual(page.status_code, 200)
                    self.assertEqual(page.content, entry)
                    self.assertEqual(page.headers["cache-control"], "no-store")
        for path in ("/ai.js?v=3", "/app/study.css", "/pronunciation.js"):
            asset = self.client.get(path)
            self.assertEqual(asset.headers["cache-control"], "private, no-cache")
            cached = self.client.get(path, headers={"If-None-Match":asset.headers["etag"]})
            self.assertEqual(cached.status_code, 304)
            self.assertEqual(cached.headers["cache-control"], "private, no-cache")
        self.assertEqual(self.client.get("/api/health").headers["cache-control"], "no-store")
        self.assertNotIn("no-store", self.client.get("/favicon.svg").headers.get("cache-control", ""))

    def test_access(self):
        with patch.object(server,"PASSWORD","secret"), TestClient(server.app) as remote:
            for path in ["/","/app/","/index.html","/app/index.html","/api/health","/api/records","/papers/102/II/audio/01.mp3"]:
                self.assertEqual(remote.get(path).status_code,401)
            self.assertTrue(remote.get("/api/health",auth=("topik","secret")).json()["ok"])
        with patch.object(server,"PASSWORD",""), TestClient(server.app) as remote:
            self.assertEqual(remote.get("/").status_code,403)
        self.assertEqual(self.client.post("/api/active",json={},headers={"Origin":"https://example.org"}).status_code,403)

    def test_storage(self):
        for path in ["/api/records","/api/active"]:
            for obj in [{"testId":"102-II","answers":{"W:53":"한글"}},None]:
                self.assertEqual(self.client.post(path,content=json.dumps(obj)).status_code,409)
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
        server.write("records", records)
        server.write("active", {"testId":"102-II", "mode":"exam"})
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
        self.assertEqual(server.read("records"),{**records,"attempts":attempts[:1],"closedIds":["practice","redo","other"]})
        self.assertEqual(server.read("active"),{"testId":"102-II","mode":"exam"})
        self.assertEqual(server.read("favorites"),["102-II-L-1"])
        self.assertEqual(server.read("explanations/102-II-L-1"),{"text":"saved"})

    def test_explanation_settings(self):
        with patch.dict(os.environ, AI_API_KEY="test", AI_MODEL="qwen4-35b-a3b",
                        AI_BASE_URL="https://cn-beijing.maas.qianwenaiapi.com/compatible-mode/v1",
                        AI_MAX_TOKENS="8192", AI_THINKING_BUDGET="512"), patch("openai.OpenAI") as sdk:
            create = sdk.return_value.__enter__.return_value.chat.completions.create
            for kind, budget in (("base",3000), ("word",800), ("grammar",1500), ("writing",8192)):
                complete("test", [], kind=kind)
                self.assertEqual(create.call_args.kwargs["max_tokens"], budget)
                if kind == "writing":
                    self.assertNotIn("extra_body", create.call_args.kwargs)
                else:
                    opts = create.call_args.kwargs
                    self.assertTrue(opts["extra_body"]["enable_thinking"])
                    self.assertLess(opts["extra_body"]["thinking_budget"], budget)
                    self.assertEqual(opts["response_format"], {"type":"json_object"})
            os.environ["AI_THINKING_BUDGET"] = "0"
            complete("test", [], kind="base")
            self.assertEqual(create.call_args.kwargs["extra_body"], {"enable_thinking": False})
            os.environ.update(AI_MAX_TOKENS="500", AI_BASE_URL="https://example.org/v1")
            complete("test", [], kind="base")
            self.assertEqual(create.call_args.kwargs["max_tokens"], 500)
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
        self.assertEqual(result["text"].count("| 단어"), 10)
        self.assertEqual(result["text"].count("原文作用"), 5)
        self.assertNotIn("指令", result["text"])
        self.assertEqual(server.read(name), old)

    def test_point_details(self):
        req = {"key": "102-II-L-1", "areas": AREAS}
        def ask(kind=None, **kw):
            if kind:
                kw["detail"] = {"kind": kind, "row": BASE["words" if kind=="word" else "grammar"][0]}
            return self.client.post("/api/explain", json={**req, **kw})
        with patch.dict(os.environ, AI_API_KEY="test", AI_MODEL="test"), patch("ai_service.complete") as model:
            model.side_effect = [json.dumps(RAW), json.dumps(WORD), "bad", json.dumps(GRAMMAR), "请检查原卷"]
            self.assertEqual(ask().json()["notes"], BASE)
            word = ask("word").json()["detail"]
            self.assertIn("고르 + 시", word["change"])
            self.assertIn("골랐어요", word["irregular"])
            self.assertTrue(ask("word").json()["cached"])
            self.assertEqual(ask("grammar").status_code, 502)
            self.assertEqual(ask(cacheOnly=True).json()["details"], {"word:0": word})
            grammar = ask("grammar").json()["detail"]
            self.assertIn("만드시면", grammar["rules"][2][2])
            self.assertEqual(ask(refresh=True).status_code, 502)
            self.assertEqual(ask(cacheOnly=True).json()["details"], {"word:0": word, "grammar:0": grammar})
            self.assertEqual(ask(detail={"kind":"word","row":["x"]*5}).status_code, 409)
            self.assertEqual(ask(detail={"kind":"other","row":[]}).status_code, 400)
            self.assertEqual(model.call_count, 5)
            self.assertEqual([c.kwargs["kind"] for c in model.call_args_list], ["base","word","grammar","grammar","base"])
            self.assertIn("고르시면", model.call_args_list[1].args[1][0]["text"])
            os.environ["AI_CACHE_ENABLED"] = "false"
            self.assertIsNone(ask(cacheOnly=True).json()["text"])
            model.side_effect = [json.dumps(WORD)]
            self.assertFalse(ask("word").json()["cached"])

    def test_corruption_and_legacy(self):
        name = "explanations/102-II-L-1"
        req = {"key":"102-II-L-1", "areas":AREAS}
        server.write(name, {"answer":2, "text":"## 核心语法\n고 싶다\n## 解题技巧\n不显示"})
        self.assertEqual(self.client.post("/api/explain", json=req).json()["text"], "## 核心语法\n고 싶다")
        (server.DATA / (name+".json")).write_text("{broken", "utf8")
        with patch.dict(os.environ, AI_API_KEY="test", AI_MODEL="test"), patch("ai_service.complete") as model:
            model.return_value = json.dumps({**RAW, "words": BASE["words"] * 2})
            self.assertEqual(self.client.post("/api/explain", json=req).json()["notes"], BASE)
            saved = server.read(name)
            server.write(name, {**saved, "details": {"word:0": {}, "grammar:0": GRAMMAR}})
            self.assertEqual(self.client.post("/api/explain", json=req).json()["details"], {"grammar:0": GRAMMAR})
            server.write(name, {"answer":2, "notes":{"grammar":[None]}})
            self.assertFalse(self.client.post("/api/explain", json=req).json()["cached"])
            model.side_effect = RuntimeError("sensitive provider error")
            result = self.client.post("/api/explain", json={**req,"refresh":True})
            self.assertEqual(result.status_code, 502)
            self.assertNotIn("sensitive", result.text)
            self.assertEqual(server.read(name), saved)

    def test_reading_grammar_options(self):
        req = {"key":"102-II-R-1", "areas":[{"doc":"paper2","page":4,"top":262,"bottom":524}]}
        grammar = [["选项"+n,"【"+quote+"】",name,meaning,meaning] for n,name,quote,meaning in [
            ("①","V-(으)ㄴ 지","온 지","来了以后经过……"), ("②","V-(으)ㄹ 때","올 때","来时"),
            ("③","V/A-거나","오거나","来或……"), ("④","V-다가","오다가","来的途中")]]
        source = "이 동네로 이사를 ( ) 일 년이 됐다. ① 온 지 ② 올 때 ③ 오거나 ④ 오다가"
        with patch.dict(os.environ, AI_API_KEY="test", AI_MODEL="test"), patch("ai_service.complete") as model:
            for bad in (grammar[:3], [["选项①","【왔을 때】",*grammar[0][2:]], *grammar[1:]]):
                model.return_value = json.dumps({"source":source, "words":[],"grammar":bad})
                self.assertEqual(self.client.post("/api/explain", json=req).status_code, 502)
            model.return_value = json.dumps({"source":source,"words":[],"grammar":grammar})
            result = self.client.post("/api/explain", json=req).json()
            self.assertEqual([g[4] for g in result["notes"]["grammar"]], ["온 지","올 때","오거나","오다가"])
            self.assertIn("四个选项",model.call_args.args[0])

    def test_reading_option_formatting_and_cache(self):
        req = {"key":"102-II-R-1", "areas":[{"doc":"paper2","page":4,"top":262,"bottom":524}]}
        question = "1. 이 동네로 이사를 ( ) 일 년이 됐다.\n"
        raw = {"source":question + "① 온 지 ② 올 때 ③ 오거나 ④ 오다가",
               "words":[["이사","이사","名词","搬家","이사 오다"]],
               "grammar":[["选项 ①","① 【온지】","V--(으)ㄴ 지","以来","来了以后"],
                          ["②","【올  때】","V--(으)ㄹ 때","时间","来时"],
                          ["选项3","【오거나】","V/A-거나","选择","来或者"],
                          ["选项（4）","【오다가】","V/-다가","转换","来的途中"]]}
        with patch.dict(os.environ, AI_API_KEY="test", AI_MODEL="test"), patch("ai_service.complete") as model:
            for source in [raw["source"], question + "1) 온 지 2) 올 때 3) 오거나 4) 오다가"]:
                model.return_value = json.dumps({**raw, "source":source})
                result = self.client.post("/api/explain", json={**req, "refresh":True}).json()
                rows = result["notes"]["grammar"]
                self.assertEqual([r[2] for r in rows], ["选项"+n for n in "①②③④"])
                self.assertEqual([r[4] for r in rows], ["온 지","올 때","오거나","오다가"])
                self.assertEqual([r[0] for r in rows], ["V-(으)ㄴ 지","V-(으)ㄹ 때","V/A-거나","V-다가"])
            for wrong in ["② 올 때 ① 온 지 ③ 오거나 ④ 오다가", "① 올 때 ② 온 지 ③ 오거나 ④ 오다가",
                          "① 온 지 ② 올 때 ③ 오거나", "① 온 지 ② 올 때 ③ 오거나 ③ 오다가"]:
                model.return_value = json.dumps({**raw, "source":question + wrong})
                self.assertEqual(self.client.post("/api/explain", json={**req,"refresh":True}).status_code, 502)
            cached = self.client.post("/api/explain", json={**req,"cacheOnly":True}).json()
            self.assertTrue(cached["cached"])
            self.assertEqual(cached["notes"], result["notes"])
            self.assertEqual(model.call_count, 6)

    def test_reading_ocr_correction_is_specific_to_question_one(self):
        source = "① 온 지 ② 올 때 ③ 오거나 ④ 오다가"
        grammar = [["选项"+n, "【"+form+"】", label, "含义", "译文"] for n,form,label in [
            ("①","온 지","V-(으)ㄴ 지"), ("②","올 때","V-(으)ㄹ 때"),
            ("③","오거나","V/A-거나"), ("④","오다가","V-다가")]]
        for bad_source, bad_citation in [(True, False), (False, True), (True, True)]:
            with self.subTest(source=bad_source, citation=bad_citation):
                grammar[1][1] = "【을 때】" if bad_citation else "【올 때】"
                raw = {"source":source.replace("올", "을") if bad_source else source,
                       "words":[], "grammar":grammar}
                result = parse_lesson(json.dumps(raw), "base", True, key="102-II-R-1")
                self.assertEqual(result["grammar"][1][:5], ["V-(으)ㄹ 때","含义","选项②","올 때","올 때"])
        other = parse_lesson(json.dumps(raw), "base", True, key="96-II-R-1")
        self.assertEqual(other["grammar"][1][3:5], ["을 때","을 때"])

    def test_grounded_korean(self):
        self.assertIn("无收音",stem_info("고르다"))
        self.assertIn("有收音ㄹ",stem_info("만들다"))
        self.assertIn("有收音ㄱ",stem_info("먹다"))
        for source, form, lemma, target, label in [
            ("퇴직금 체불이 빈번히 발생해 왔다.", "발생해", "발생하다", "발생해 왔다","V-아/어 오다"),
            ("번호를 바로 해지함으로써 도용 가능성도 미연에 방지할 수 있을 것으로 기대됩니다.",
             "해지함으로써", "해지하다", "해지함으로써", "V-(으)ㅁ으로써")]:
            raw = {"source":source, "words":[[lemma,lemma,"动词","测试","문맥"], *BASE["words"]],
                   "grammar":[["原文", "【"+target+"】",label,"测试","译文"], *RAW["grammar"]]}
            notes = parse_lesson(json.dumps(raw), "base", False)
            self.assertEqual([w[0] for w in notes["words"]], [form])
            self.assertEqual([g[4] for g in notes["grammar"]], [target])

    def test_ai(self):
        provider=HTTPServer(("127.0.0.1",0),Provider)
        self.addCleanup(provider.server_close)
        self.addCleanup(provider.shutdown)
        threading.Thread(target=provider.serve_forever,daemon=True).start()
        Provider.calls.clear()
        request={"key":"102-II-L-1", "areas":AREAS}
        def ask(**kwargs):
            return self.client.post("/api/explain",json={**request,**kwargs})
        self.assertEqual(ask().status_code,503)
        with patch.dict(os.environ,AI_API_KEY="test",AI_MODEL="test",AI_BASE_URL=f"http://127.0.0.1:{provider.server_port}/v1",AI_MAX_TOKENS="8192"):
            generated = ask().json()
            self.assertFalse(generated["cached"])
            self.assertEqual(generated["notes"],BASE)
            self.assertIn("原文形式",generated["text"])
            self.assertTrue(ask().json()["cached"])
            self.assertEqual(len(Provider.calls),1)
            self.assertEqual(Provider.calls[0]["max_tokens"],3000)
            prompt = Provider.calls[0]["messages"][0]["content"]
            self.assertIn("无固定数量",prompt)
            self.assertIn("语法不限数量",prompt)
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
