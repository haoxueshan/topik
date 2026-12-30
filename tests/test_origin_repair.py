"""Origin regressions using only temporary lesson files and a stubbed AI."""
import json
import time
import unicodedata
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi import HTTPException
import ai_service
import origins as o
import server
import test_server as base


# Transcribed surface forms from papers/102/II/img/paper2-24.jpg, passage and option ②.
WORDS = [
    ["보유하느냐에","보유하다","动词","持有、拥有","전선을 보유하다"],
    ["명심해야","명심하다","动词","牢记","사실을 명심하다"],
    ["역설하고","역설하다","动词","强调、主张","위험성에 대해 역설하다"],
]
SOURCE = "얼마나 보유하느냐에 따라 … 것을 명심해야 한다. ② 위험성에 대해 역설하고 있다."
EXPECTED = ["保有 + 하다","銘心 + 하다","力說 + 하다"]
OTHER = [["학생","학생","名词","学生","학교 학생"],["국어","국어","名词","国语","국어 공부"]]


class Morphology(unittest.TestCase):
    def test_normalize(self):
        for row,expected,forms in zip(WORDS,EXPECTED,[
            ["保有","保有하다","保有＋하다","保有 + 하다"," 保 有-하다 ","保有  하다"],
            ["銘心","銘心하다","铭心하다"],
            ["力說","力說하다","力说－하다"]]):
            for raw in forms:
                for kind in ("sino_korean","hybrid"):
                    value=o.origin(row,dict(type=kind,original=unicodedata.normalize("NFD",raw)))
                    self.assertEqual((value["type"],value["original"]),("hybrid",expected),raw)

    def test_general_rules(self):
        for suffix in "하다 되다 시키다 적 화 성 력 자 스럽다 답다 롭다".split():
            self.assertEqual(o.split_derivational_suffix("연구"+suffix),("연구",suffix))
        for lemma,sense,raw,expected in [
            ("가속화","加速","加速 + 화","加速化"),("구축","构建","構築","構築"),
            ("부작용","副作用","副作用","副作用"),("위험성","危险性","危險性","危險性"),
            ("주역","主角","主役","主役"),("적극적","积极的","積極的","積極的"),
            ("보호되다","受到保护","保護","保護 + 되다"),("연구하다","研究","研究하다","硏究 + 하다"),
            ("확인하다","确认","確認","確認 + 하다"),("증가시키다","使增加","增加시키다","增加 + 시키다")]:
            row=[lemma,lemma,"动词" if lemma.endswith("다") else "名词",sense,lemma]
            value=o.origin(row,dict(type="H",original=raw))
            self.assertEqual(value["original"],expected,lemma)
            self.assertEqual(value["type"],"hybrid" if "+" in expected else "sino_korean")

    def test_invalid_or_ambiguous(self):
        for row,bad in zip(WORDS,["保油","明心","逆說"]):
            self.assertEqual(o.origin(row,dict(type="H",original=bad)),o.UNKNOWN)
        for lemma in ("마련하다","좋아하다"):
            row=[lemma,lemma,"动词","准备",lemma]
            self.assertEqual(o.origin(row,dict(type="M",original="準備 + 하다")),o.UNKNOWN)
            self.assertEqual(o.resolve(row,None,{})[0]["type"],"native")
        for sense in ("强调、力言","着重强调","力陈","强调、主张"):
            self.assertEqual(o.dictionary_lookup("역설하다","动词",sense)["original"],EXPECTED[2])
        self.assertIsNone(o.dictionary_lookup("역설하다","动词","悖论"))
        self.assertIsNone(o.dictionary_lookup("역설하다","名词","强调"))
        self.assertEqual(o.dictionary_lookup("역설","名词","悖论")["original"],"逆說")
        self.assertEqual(o.dictionary_lookup("강도","名词","强度")["original"],"強度")
        self.assertEqual(o.dictionary_lookup("강도","名词","强盗")["original"],"強盜")
        self.assertEqual(o.dictionary_lookup("건성","名词","敷衍了事")["type"],"native")
        self.assertIsNone(o.dictionary_lookup("건성","名词","干性"))

    def test_diagnostics(self):
        for code,raw,reason in [
            ("bad",None,"invalid_category"),("H",None,"missing_origin"),("H","学","hanja_length_mismatch"),
            ("H","國語","invalid_hanja"),("M","학생","hybrid_separator_missing"),
            ("?",None,"model_unknown"),("N",[],"invalid_format")]:
            candidate=o.normalize_origin("학생",dict(type=code,original=raw))
            self.assertEqual(o.validate(OTHER[0],candidate),reason)
        self.assertEqual(o.validate(WORDS[0],dict(type="hybrid",original="校有 + 하다")),"unverified_root")
        self.assertEqual(o.validate(WORDS[1],dict(type="hybrid",original="明心 + 하다")),"sense_conflict")
        masked=o.diagnostic("102-II-R-46",WORDS[0],dict(type="H",original="sk-private"),"invalid_format",1)
        self.assertNotIn("sk-private",str(masked))
        self.assertNotIn(WORDS[0][-1],str(masked))

    def test_alignment(self):
        errors={}
        items=[["2"," 국어 ","sino_korean","國語"],["9",unicodedata.normalize("NFD","학생"),"H","學生"]]
        self.assertEqual([e["original"] for e in o.align(OTHER,items)],["學生","國語"])
        self.assertIsNone(o.align(OTHER,items+items[:1])[1])
        self.assertEqual(o.align(OTHER,[{"type":"native"}]*2),[None,None])
        both=[["기사","기사","名词",s,"기사"] for s in ("报道","骑士")]
        self.assertEqual(o.align(both,[[9,"기사","H","記事"]],errors=errors),[None,None])
        self.assertEqual(errors[0],"index_mismatch")
        self.assertEqual(o.origin(both[0],o.align(both,[[1,"기사","H","騎士"]])[0]),o.UNKNOWN)
        self.assertNotEqual(o.cache_key(both[0]),o.cache_key(both[1]))
        self.assertIsNone(o.align(WORDS,[[1,"역설하다","H","力說"]])[2])

    def test_recheck_candidate_and_provenance(self):
        key="102-II-R-46"
        row=OTHER[0]
        failed=o.diagnostic(key,row,dict(type="H",original="學生"),"invalid_format",3)
        cache={o.failure_key(key,row):dict(failed,version=0)}
        self.assertEqual(o.recover(row,o.UNKNOWN,cache,key)["original"],"學生")
        item=dict(type="sino_korean",original="學生",status="dictionary_verified")
        self.assertEqual(o.resolve(row,item,{})[0]["status"],"ai_inferred")
        self.assertEqual(o.recover(row,item,{},key),item)
        with patch.object(o,"external_lookup",side_effect=OSError):
            self.assertEqual(o.resolve(row,None,{},external=True)[1],"dictionary_unavailable")
        with patch.object(o,"external_lookup",return_value=item):
            self.assertEqual(o.resolve(row,None,{},external=True)[0]["status"],"dictionary_verified")


class Supplement(unittest.TestCase):
    setUp=base.ServerTests.setUp
    key="102-II-R-46"
    name="explanations/"+key

    def seed(self,words,entries=None):
        before=dict(answer=3,source=SOURCE,notes=dict(words=words,grammar=base.BASE["grammar"],
            wordOrigins=entries or [o.UNKNOWN]*len(words)),details={"word:0":base.WORD,"grammar:0":base.GRAMMAR})
        server.write(self.name,before)
        self.enterContext(patch.dict("os.environ",AI_API_KEY="test",AI_MODEL="test"))
        self.model=self.enterContext(patch("ai_service.complete"))
        return before

    def ask(self,**kw):
        r=self.client.post("/api/explain",json={"key":self.key,"supplement":True,**kw})
        self.assertEqual(r.status_code,200,r.text)
        return r.json()

    def test_102_II_R_46_history(self):
        before=self.seed(WORDS)
        before["details"]["word:0"]=dict(base.WORD,originDetail=dict(type="sino_korean",original="保油"))
        server.write(self.name,before)
        result=self.ask(supplement=False,cacheOnly=True)
        self.assertEqual([e["original"] for e in result["notes"]["wordOrigins"]],EXPECTED)
        after=server.read(self.name)
        self.assertEqual(after["notes"]["words"],WORDS)
        self.assertEqual(after["notes"]["grammar"],before["notes"]["grammar"])
        self.assertEqual(after["details"],{"word:0":base.WORD,"grammar:0":base.GRAMMAR})
        self.assertEqual(self.ask()["remaining"],0)
        self.model.assert_not_called()

    def test_102_II_R_46_direct_and_notebook(self):
        self.seed(WORDS)
        result=self.ask()
        self.assertEqual((result["added"],result["remaining"]),(3,0))
        self.assertEqual([e["original"] for e in result["wordOrigins"]],EXPECTED)
        self.model.assert_not_called()
        server.write("notebook",dict(cards={"abc":dict(kind="word",origin=o.UNKNOWN,
            sources=[dict(row=WORDS[2],key=self.key)])}))
        card=self.client.get("/api/notebook").json()["cards"][0]
        self.assertEqual(card["origin"],result["wordOrigins"][2])

    def test_102_II_R_46_new_lesson(self):
        raw=dict(source=SOURCE,words=WORDS,grammar=[],wordOrigins=[
            ["1"," 보유하다 ","sino_korean","保有"],[2,"명심하다","M","銘心하다"],[3,"역설하다","?"]])
        notes=ai_service.parse_lesson(json.dumps(raw),"base",False,key=self.key)
        self.assertEqual([e["original"] for e in notes["wordOrigins"]],EXPECTED)

    def test_bad_json_partial_retry_and_limit(self):
        self.seed(WORDS+OTHER)
        self.model.side_effect=['{"wordOrigins":',json.dumps({"wordOrigins":[
            [1,"학생","H","學生"],[2,"국어","H","國"]]}),json.dumps({"wordOrigins":[[1,"국어","?"]]})]
        first=self.ask()
        self.assertEqual((first["added"],first["remaining"]),(3,2))
        second=self.ask()
        self.assertEqual((second["added"],second["remaining"]),(1,1))
        third=self.ask()
        self.assertEqual(third["reason"],"no_valid_origin")
        self.assertEqual(third["wordOrigins"],second["wordOrigins"])
        prompt=json.loads(self.model.call_args.args[1][0]["text"])
        self.assertEqual(len(prompt),1)
        self.assertEqual(prompt[0]["previousReason"],"hanja_length_mismatch")
        self.assertEqual(prompt[0]["previousCandidate"],"國")
        self.assertEqual(self.ask()["reason"],"retry_limit")
        self.assertEqual(self.model.call_count,3)
        failure=server.read(o.CACHE_NAME)[o.failure_key(self.key,OTHER[1])]
        self.assertEqual((failure["attempts"],failure["reason"]),(3,"model_unknown"))

    def test_network_and_invalid_response(self):
        self.seed(OTHER)
        self.model.side_effect=[HTTPException(504,"timeout"),"not json"]
        r=self.client.post("/api/explain",json={"key":self.key,"supplement":True})
        self.assertEqual(r.status_code,504)
        self.assertEqual(self.ask()["reason"],"no_valid_origin")
        failure=server.read(o.CACHE_NAME)[o.failure_key(self.key,OTHER[1])]
        self.assertEqual((failure["attempts"],failure["reason"]),(1,"invalid_format"))

    def test_concurrent_and_cross_question(self):
        self.seed(OTHER)
        def answer(*args,**kwargs):
            time.sleep(.15)
            return json.dumps({"wordOrigins":[["2","국어","H","國語"],[1,"학생","H","學生"]]})
        self.model.side_effect=answer
        with ThreadPoolExecutor(4) as pool:
            results=list(pool.map(lambda n:self.ask(areas=[n]),range(4)))
        self.assertTrue(all(r["remaining"]==0 for r in results))
        self.key="102-II-R-47"
        old=server.read(self.name)
        old["answer"]=ai_service.correct(*server.question(self.key))
        old["notes"]["wordOrigins"]=[o.UNKNOWN,o.UNKNOWN]
        server.write("explanations/"+self.key,old)
        self.assertEqual(self.ask()["remaining"],0)
        self.assertEqual(self.model.call_count,1)

    def test_failed_candidate_context_and_later_recovery(self):
        before=self.seed(OTHER,[dict(type="sino_korean",original="學"),o.UNKNOWN])
        before["source"]="학생 국어 공부"
        server.write(self.name,before)
        self.ask(supplement=False,cacheOnly=True)
        self.model.return_value=json.dumps({"wordOrigins":[[1,"학생","?"],[2,"국어","?"]]})
        for i in range(3):
            self.assertEqual(self.ask()["reason"],"no_valid_origin")
            payload=json.loads(self.model.call_args.args[1][0]["text"])
            self.assertEqual(payload[0]["previousCandidate"],"學")
            self.assertEqual(payload[0]["quote"],before["source"])
            self.assertEqual(payload[0]["attempt"],i+1)
        self.assertEqual(self.ask()["reason"],"retry_limit")
        self.model.return_value=json.dumps({"wordOrigins":[[1,"학생","H","學生"]]})
        with patch("ai_service.time.time",return_value=time.time()+86401):
            self.assertEqual(self.ask()["added"],1)
        self.assertEqual(self.model.call_count,4)

    def test_preserve_verified_and_uncached_context(self):
        verified=dict(type="sino_korean",original="學生",status="dictionary_verified",language=None)
        self.seed(OTHER,[verified,o.UNKNOWN])
        self.model.return_value=json.dumps({"wordOrigins":[[1,"국어","H","國語"]]})
        result=self.ask()
        self.assertEqual(result["wordOrigins"][0],verified)
        self.assertEqual(result["wordOrigins"][1]["status"],"ai_inferred")
        self.assertEqual([v["word"] for v in json.loads(self.model.call_args.args[1][0]["text"])],OTHER[1:])
        cache=server.read(o.CACHE_NAME)
        for field in [2,3]:
            other=OTHER[1].copy()
            other[field]="另一义项"
            self.assertEqual(o.recover(other,None,cache,"102-II-R-47"),o.UNKNOWN)

    def test_legacy_detail_normalized_without_losing_teaching_fields(self):
        before=self.seed(WORDS)
        before["details"]["word:0"]=dict(base.WORD,originDetail={
            "type":"hybrid","original":"保有하다","usageNote":"拥有某物"})
        server.write(self.name,before)
        saved=self.ask(supplement=False,cacheOnly=True)["details"]["word:0"]
        self.assertEqual(saved["originDetail"]["original"],EXPECTED[0])
        self.assertEqual(saved["originDetail"]["usageNote"],"拥有某物")
        self.assertEqual(saved["examples"],base.WORD["examples"])
        self.model.assert_not_called()

    def test_pending_parallel_detail_merge(self):
        before=self.seed(OTHER)
        def reply(*args,**kwargs):
            before["details"]["word:1"]=base.WORD
            server.write(self.name,before)
            return json.dumps({"wordOrigins":[[1,"학생","H","學生"]]})
        self.model.side_effect=reply
        self.assertEqual(self.ask()["added"],1)
        self.assertEqual(server.read(self.name)["details"]["word:1"],base.WORD)
