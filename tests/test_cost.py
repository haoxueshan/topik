import json
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import ai_service
import server
import test_server as base
from page_geometry import pdf_point, vertical_bounds


class Budget(unittest.TestCase):
    setUp=base.ServerTests.setUp
    key="102-II-L-1"

    def ask(self, **kw):
        return self.client.post("/api/explain",json={"key":self.key,"areas":base.AREAS,**kw})

    def test_batch(self):
        name="explanations/"+self.key
        before=dict(answer=2,notes=dict(words=base.BASE["words"],grammar=base.BASE["grammar"]),details={"word:0":base.WORD})
        server.write(name,before)
        with patch.dict("os.environ",AI_API_KEY="test",AI_MODEL="test"),patch("ai_service.complete") as model:
            self.assertNotIn("wordOrigins",self.ask().json()["notes"])
            model.return_value=json.dumps({"wordOrigins":[dict(type="native")]})
            for _ in range(2):
                self.assertEqual(self.ask(supplement=True).json()["wordOrigins"][0]["type"],"native")
            self.assertEqual(model.call_count,1)
            self.assertEqual(server.read(name)["details"],before["details"])
            self.assertEqual(server.read(name)["notes"]["grammar"],before["notes"]["grammar"])
            usage=server.read("ai_usage")["origins"]
            self.assertEqual((usage["unknown"],usage["hits"]),(1,1))
            self.assertNotIn("total",usage)
            server.write(name,dict(answer=2,text="## 重点词汇\n|학교|学校|학교 앞|\n## 核心语法\n가다"))
            model.return_value=json.dumps({"wordOrigins":[dict(type="sino_korean",original="學校")]})
            self.assertEqual(self.ask(supplement=True).json()["wordOrigins"][0]["original"],"學校")
            self.assertIn("가다",server.read(name)["text"])

    def test_inflight(self):
        def respond(*args,**kw):
            ai_service._stats.tokens=[10,20,30]
            time.sleep(.1)
            if kw["kind"]=="word":return json.dumps(base.WORD)
            return json.dumps({**base.RAW,"source":"이쪽에서 고르시면 돼요. 학교",
                      "words":base.BASE["words"]+[["학교","학교","名词","学校","학교 앞"]]})
        with patch.dict("os.environ",AI_API_KEY="test",AI_MODEL="test"),patch("ai_service.complete",side_effect=respond) as model,ThreadPoolExecutor(4) as pool:
            results=list(pool.map(lambda _:self.ask(refresh=True).json(),range(3)))
            self.assertEqual(model.call_count,1)
            self.assertEqual(server.read("ai_usage")["base"]["total"],30)
            words=results[0]["notes"]["words"]
            list(pool.map(lambda row:self.ask(detail=dict(kind="word",row=row)), words))
            self.assertEqual(len(self.ask(cacheOnly=True).json()["details"]),2)
            self.assertEqual(model.call_count,3)
            saved=server.read("explanations/"+self.key)
            model.side_effect=None
            model.return_value='{"words":'
            self.assertEqual(self.ask(refresh=True).status_code,502)
            self.assertEqual(server.read("explanations/"+self.key),saved)
            self.assertEqual(server.read("ai_usage")["base"]["failures"],1)

    def test_partial_origins(self):
        name="explanations/"+self.key
        words=[[w,w,"名词",m,w] for w,m in zip(["학교","하늘","컴퓨터","환경"],["学校","天空","电脑","环境"])]
        before=dict(answer=2,notes=dict(words=words,grammar=base.BASE["grammar"],
                    wordOrigins=[{},dict(type="native"),{},{}]),details={"word:0":base.WORD})
        server.write(name,before)
        with patch.dict("os.environ",AI_API_KEY="test",AI_MODEL="test"),patch("ai_service.complete") as model,patch("origins.dictionary_lookup") as lookup:
            model.return_value=json.dumps({"wordOrigins":[[3,"환경","H","環境"],[1,"학교","H","學校"]]})
            result=self.ask(supplement=True).json()
            self.assertEqual(result["added"],2)
            self.assertEqual(json.loads(model.call_args.args[1][0]["text"]),[words[i] for i in (0,2,3)])
            self.assertEqual([o["type"] for o in result["wordOrigins"]],["sino_korean","native","unknown","sino_korean"])
            saved=server.read(name)
            self.assertEqual(saved["details"],before["details"])
            self.assertEqual(saved["notes"]["grammar"],before["notes"]["grammar"])
            model.return_value=json.dumps({"wordOrigins":[[1,"학교","H","學校"]]})
            self.assertEqual(self.ask(supplement=True).status_code,502)
            self.assertEqual(saved,server.read(name))
            model.return_value=json.dumps({"wordOrigins":[[1,"컴퓨터","L","computer","英语"]]})
            self.assertEqual(self.ask(supplement=True).json()["added"],1)
            self.assertEqual(json.loads(model.call_args.args[1][0]["text"]),[words[2]])
            self.assertTrue(self.ask(supplement=True).json()["cached"])
            self.assertEqual(model.call_count,3)
            lookup.assert_not_called()

    def test_bounds(self):
        self.assertEqual(vertical_bounds(200,600,1000,2000),(400,1200))
        self.assertEqual(vertical_bounds(0,1754,1754,1755),(0,1755))
        for angle,expected in [(0,(20,150)),(90,(50,20)),(180,(80,50)),(270,(150,80))]:
            self.assertEqual(pdf_point(20,50,100,200,angle,(100,200) if angle%180==0 else (200,100)),expected)
        with self.assertRaises(ValueError):vertical_bounds(-1,50,500,500)

    def test_scoped_ocr(self):
        for key,doc,bad,good in [("102-II-L-47","paper1","문제인데오","문제인데요"),
                                 ("102-II-R-48","paper2","관리하다 보니까","관리하다 보니")]:
            raw=dict(source=bad,words=[],grammar=[["原文","【"+bad+"】","V-다","测试","译文"]])
            with patch.dict("os.environ",AI_API_KEY="test",AI_MODEL="test"),patch("ai_service.complete",return_value=json.dumps(raw,ensure_ascii=False)):
                self.key=key
                response=self.ask(areas=[dict(doc=doc,page=4,top=100,bottom=600)]).json()
                self.assertEqual(response["notes"]["grammar"][0][3],good)
                self.assertEqual(response["source"],bad)
                self.assertEqual(response["sourceStatus"],"model_transcription")
