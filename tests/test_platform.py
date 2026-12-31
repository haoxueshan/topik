"""The gateway is mocked at HTTP level. No ClassBridge code or credentials required."""
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient

import ai_budget
import server
from platform_access import Platform
from study_store import StudyStore

ORIGIN = "https://campus.test"


class PlatformTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.users = {letter: str(uuid4()) for letter in "ab"}
        self.enterContext(patch.object(server, "DATA", self.root))
        self.enterContext(patch.object(server, "AVAILABLE", ["102-II"]))
        self.enterContext(patch.object(server, "platform", Platform(ORIGIN, "http://account/access", "/topik")))
        self.client = self.enterContext(TestClient(server.app, base_url=ORIGIN))

        def auth(request):
            key = request.headers["cookie"].split("=")[-1][0]
            if key == "x":
                return httpx.Response(503)
            if key == "y":
                return httpx.Response(403)
            return httpx.Response(200, json={"user_id": self.users[key], "member": key=="b", "version": 1})

        server.app.state.access = self.mock_client(auth)

    def mock_client(self, auth):
        # MockTransport does not open sockets.
        client = httpx.AsyncClient(transport=httpx.MockTransport(auth))
        self.addCleanup(self.client.portal.call, client.aclose)
        return client

    def headers(self, key):
        return {"cookie":"classbridge_session=" + key*64, "origin":ORIGIN,
                "x-page-owner":self.users.get(key, self.users["a"])}

    def test_stale_tab_cannot_read_or_write(self):
        self.assertEqual(self.client.get("/api/records").status_code, 401)
        self.assertEqual(self.client.get("/papers/missing", headers=self.headers("y")).status_code, 403)
        self.assertEqual(self.client.get("/api/records", headers=self.headers("x")).status_code, 503)
        stale = {**self.headers("a"), "cookie":self.headers("b")["cookie"]}
        for method in ("GET","POST"):
            self.assertEqual(self.client.request(method,"/api/study",headers=stale).status_code,409)
        bad = {**self.headers("a"), "origin":"https://foreign.test"}
        self.assertEqual(self.client.post("/api/study",headers=bad).status_code,403)
        self.assertIn(self.users["b"], self.client.get("/",headers=self.headers("b")).text)

    def test_new_user_starts_empty(self):
        for route, expected in [("favorites", []), ("study", {"items":{}}), ("active?sessions=true", [])]:
            result = self.client.get("/api/" + route, headers=self.headers("a"))
            self.assertEqual(result.json(), expected)

    def test_concurrent_private_updates(self):
        def update(key):
            return self.client.post("/api/study", headers=self.headers(key),
                                    json={"key":"102-II-L-1","answer":1}).status_code
        with ThreadPoolExecutor(10) as pool:
            self.assertEqual(list(pool.map(update, "ab"*10)), [200]*20)
        for key in "ab":
            state = self.client.get("/api/study", headers=self.headers(key)).json()
            self.assertEqual(state["items"]["102-II-L-1"]["wrong"], 10)
        self.client.post("/api/study/clear", headers=self.headers("a"), json={"scope":"all"})
        self.assertTrue(self.client.get("/api/study", headers=self.headers("b")).json()["items"])
        self.assertFalse((self.root/"study.json").exists())

    def test_shared_cache_and_quota(self):
        data = StudyStore(self.root, self.users["a"])
        data.write("explanations/102-II-L-1", {"answer":2,"text":"안녕하세요"})
        for key in "ab":
            result = self.client.post("/api/explain",headers=self.headers(key),
                                      json={"key":"102-II-L-1","cacheOnly":True})
            self.assertTrue(result.json()["cached"])
        self.assertIsNone(data.read("daily_usage"))
        def use(_):
            try:
                ai_budget.reserve(data,False,"word")
                return 1
            except HTTPException as error:
                self.assertEqual(error.status_code, 429)
                return 0
        with patch.dict("os.environ",TOPIK_FREE_AI_DAILY="3"), ThreadPoolExecutor(12) as pool:
            self.assertEqual(sum(pool.map(use, range(32))),3)
