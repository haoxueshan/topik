import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from fastapi import HTTPException
import server


class Exams(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(server,"DATA",Path(self.enterContext(tempfile.TemporaryDirectory()))))
        server.init()

    def start(self, sid):
        state=dict(id=sid,sessionId=sid,testId="102-II",mode="exam",answers={},booklets=[dict(keys=["W:51"])])
        server.update("active",dict(op="start",sessionId=sid,revision=0,state=state,writeId=sid+"0"))
        return dict(sessionId=sid,revision=1)

    def submit(self, meta):
        a=dict(id=meta["sessionId"],attemptId=meta["sessionId"],sessionId=meta["sessionId"],
               testId="102-II",mode="exam",answers={"W:51":"한글"},keys=["W:51"])
        return dict(op="submit",**meta,snapshot=a,attempt=a)

    def rejected(self, name, obj):
        with self.assertRaises(HTTPException) as err:
            server.update(name,obj)
        self.assertEqual(err.exception.status_code,409)

    def test_two_devices(self):
        requests=[self.submit(self.start(i)) for i in ["a","b"]]
        with ThreadPoolExecutor(4) as pool:
            self.assertTrue(all(r["ok"] for r in pool.map(lambda x:server.update("records",x),requests*2)))
        self.assertEqual(len(server.read("records")["attempts"]),2)
        self.rejected("records",{"attempts":[]})
        self.rejected("records",{**requests[0],"attempt":{**requests[0]["attempt"],"seconds":999}})
        server.update("records",dict(op="score",attemptId="a",key="W:51",score=5,before=None))
        self.assertEqual(server.update("records",requests[0])["attempt"]["wself"]["W:51"],5)
        server.update("records",dict(op="delete",attemptId="a",revision=1))
        self.rejected("records",requests[0])
        self.start("c")
        self.rejected("active",None)
        self.rejected("active",dict(id="a",answers={},booklets=[dict(keys=["W:51"])]))
        self.rejected("active",dict(op="discard",sessionId="a",revision=1))
        self.assertEqual(server.get_data("active")["sessionId"],"c")

    def test_recover(self):
        req=self.submit(self.start("a"))
        original=server.write
        def fail(name,data):
            if name=="active": raise OSError()
            original(name,data)
        with patch.object(server,"write",fail),self.assertRaises(OSError):
            server.update("records",req)
        server.init()
        self.assertIsNone(server.read("active"))
        self.assertTrue(server.update("records",req)["ok"])
        self.assertEqual(len(server.read("records")["attempts"]),1)

    def test_legacy_and_conflict(self):
        server.write("active",{"id":"a","booklets":[{"keys":["W:51"]}],"answers":{},"testId":"102-II","mode":"exam"})
        first=server.get_data("active")
        self.assertEqual(first["revision"],0)
        req=dict(op="save",state=first,sessionId="a",revision=0,writeId="save1")
        self.assertEqual(server.update("active",req)["revision"],1)
        self.assertEqual(server.update("active",req)["revision"],1)
        self.rejected("active",{**req,"writeId":"stale"})
        self.rejected("records",self.submit(dict(sessionId="a",revision=0)))
        self.assertTrue(server.update("records",self.submit(dict(sessionId="a",revision=0,previousWrite="save1")))["ok"])
