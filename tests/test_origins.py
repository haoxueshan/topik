import unittest
import origins
from ai_service import grounded_notes

class Origins(unittest.TestCase):
    def test_origins(self):
        for lemma,t,o,lang in [
            ("하늘","native",None,None),("어렵다","native",None,None),
            ("경제","sino_korean","經濟",None),("환경","sino_korean","環境",None),("학교","sino_korean","學校",None),
            ("컴퓨터","loanword","computer","英语"),("아르바이트","loanword","Arbeit","德语"),
            ("앙케트","loanword","enquête","法语"),("공부하다","hybrid","工夫 + 하다",None),
            ("손목시계","hybrid","손목 + 時計",None)]:
            result=origins.origin(["",lemma,"","含义",""],dict(type=t,original=o,language=lang,status="dictionary_verified"))
            self.assertEqual(result,dict(type=t,original=o,language=lang,status="ai_inferred"))
    def test_alignment(self):
        data=dict(source="학교에서 하늘 기사",grammar=[],words=[
            ["학교에서","학교","名词","学校","학교 앞"],["없는","없다","形容词","没有","돈이 없다"],
            ["하늘","하늘","名词","天空","파란 하늘"],["기사","기사","名词","新闻报道","기사 제목"],
            ["기사","기사","名词","骑士","기사 이야기"]],
            wordOrigins=[dict(type="sino_korean",original="學校"),None,dict(type="native"),
                         dict(type="sino_korean",original="記事"),dict(type="sino_korean",original="騎士")])
        out=grounded_notes(data,False)
        self.assertEqual([o["original"] for o in out["wordOrigins"]],["學校",None,"記事","騎士"])
        self.assertEqual(out["wordOrigins"][1]["type"],"native")
        data["wordOrigins"].pop()
        self.assertEqual(origins.align(data["words"],data["wordOrigins"],stored=True),[None]*5)
        self.assertTrue(all(x["status"]=="local_verified" for x in grounded_notes(data,False)["wordOrigins"]))
        for item in (None,{},dict(type="native",original="天"),dict(type="foo"),dict(type="sino_korean",original="天空"),dict(type="native",lemma="먹다")):
            self.assertEqual(origins.origin(["하늘","하늘","","天空",""],item),origins.UNKNOWN)
    def test_detail(self):
        entry=origins.origin(["학교","학교","","学校",""],dict(type="sino_korean",original="學校"))
        data={"originDetail":{**entry,"components":[dict(ko="학",original="學",meaning="学"),dict(ko="교",original="校",meaning="学校")]}}
        origins.clean_detail(data,entry,"학교")
        self.assertEqual(len(data["originDetail"]["components"]),2)

    def test_location_and_context(self):
        from ai_service import grammar_citation, choice_passages
        text="답을 고르세요. ① 온 지 ② 올 때 ③ 오거나 ④ 오다가"
        for origin in ("原文","题干","选项①"):
            self.assertIsNone(grammar_citation(origin,"【올 때】",text,choice_passages(text)))
        for sense, expected in [("首都","首都"),("自来水管道","水道")]:
            row=["수도를","수도","名词",sense,"수도를 보다"]
            for original in ("首都","水道"):
                entry=origins.origin(row,dict(type="sino_korean",original=original))
                self.assertEqual(entry["original"],original if original==expected else None)

    def test_grounding(self):
        for form,lemma,pos in [("먹는","읽다","动词"),("먹는","먹","动词"),("없는","없다","形容词"),("학교","학생","名词")]:
            self.assertIsNone(grounded_notes(dict(source="학교 먹는",words=[[form,lemma,pos,"测试","예문"]],grammar=[]),False))
        self.assertEqual(grounded_notes(dict(source="먹는",words=[["먹다","먹다","动词","吃","밥을 먹다"]],grammar=[]),False)["words"][0][0],"먹는")
        self.assertIsNone(grounded_notes(dict(source="가짜 원문",words=[["원문","원문","名词","原文","원문"]],grammar=[]),True,"102-II-R-1"))
