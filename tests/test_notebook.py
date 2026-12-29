import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import notebook
import test_server as base

class Book(unittest.TestCase):
    setUp=base.ServerTests.setUp
    path="/api/notebook"

    def post(self,op,card=None,**kw):
        if card:
            kw.update(id=card["id"],revision=card["revision"])
        return self.client.post(self.path,json={"op":op,"opId":uuid.uuid4().hex,**kw})

    def word(self,key="102-II-R-1",meaning="新闻报道",original="記事"):
        return self.post("add",kind="word",key=key,row=["기사를","기사","名词",meaning,"기사를 읽다"],
                         origin=dict(type="sino_korean",original=original),quote="기사를 읽었다.")

    def test_merge(self):
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(self.word,["102-II-R-1","102-II-R-2","102-II-R-1"]))
        c=self.client.get(self.path).json()["cards"]
        self.assertEqual((len(c),len(c[0]["sources"])),(1,2))
        cards=self.word(meaning="骑士",original="騎士").json()["cards"]
        self.assertEqual([v["origin"]["original"] for v in cards],["記事","騎士"])
        card=cards[0]
        self.assertEqual(self.post("master",card).status_code,200)
        self.assertEqual(self.post("remove",card).status_code,409)
        current=self.client.get(self.path).json()["cards"][0]
        self.assertTrue(current["mastered"])
        self.assertEqual(len(self.post("remove",current).json()["cards"]),1)
        self.assertEqual(self.post("review",current,rating="easy").status_code,409)

    def test_spaced(self):
        card=self.word().json()["cards"][0]
        for rating,stage,delay in [("good",1,1),("good",2,3),("hard",2,1.5),("easy",4,14),("easy",6,60),
                                   ("good",7,120),("easy",7,120),("forgot",0,10/1440),("good",1,1)]:
            card=self.post("review",card,rating=rating).json()["cards"][0]
            self.assertEqual((card["stage"],card["nextReviewAt"]-card["lastReviewedAt"]),(stage,delay*notebook.DAY))
        self.assertEqual((card["lapseCount"],card["reviewCount"]),(1,9))

    def test_grammar(self):
        data=dict(op="add",opId="first",kind="grammar",category="敬语",key="102-II-L-1",
                  row=base.BASE["grammar"][0],detail=base.GRAMMAR)
        with patch("ai_service.complete") as model:
            card=self.client.post(self.path,json=data).json()["cards"][0]
            self.assertEqual(card["rules"],base.GRAMMAR["rules"])
            self.assertEqual(card["category"],"敬语")
            self.assertIsNone(self.client.get(self.path+"/"+card["id"]).json()["detail"])
            self.post("remove",card)
            self.assertFalse(self.client.post(self.path,json=data).json()["cards"])
            model.assert_not_called()
