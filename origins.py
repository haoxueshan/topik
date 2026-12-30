"""Local, sense-aware origin checks. Readings alone are not dictionary evidence."""
import hashlib
import json
import re
import unicodedata
from pathlib import Path

RULE_VERSION = 3
UNKNOWN = dict(type="unknown", original=None, language=None, status="unknown")
CODES = {"N":"native", "H":"sino_korean", "L":"loanword", "M":"hybrid", "?":"unknown"}
H = r"[㐀-鿿豈-﫿]"
READINGS = {line[0]:line[1:] for line in Path(__file__).with_name("hanja_readings.txt")
            .read_text("utf8").splitlines() if line and not line.startswith("#")}
# Only convert known orthographic variants in a proposed original, never a gloss.
VARIANTS = str.maketrans("铭说研险积极护构筑学经济环权独创与损伤强术节变", "銘說硏險積極護構築學經濟環權獨創與損傷強術節變")
KOREAN = ("시키다","스럽다","하다","되다","답다","롭다")
CHINESE = dict(적="的", 화="化", 성="性", 력="力", 자="者")
NATIVE = set("하늘 마음 사람 먹다 어렵다 아름답다 마련하다 좋아하다".split())
LOANS = {"컴퓨터":("computer","英语"),"스트레스":("stress","英语"),
         "아르바이트":("Arbeit","德语"),"앙케트":("enquête","法语")}
HYBRIDS = dict(손목시계="손목 + 時計",인터넷망="Internet + 網")
# The suffix is only productive here for independently checked combinations.
# KRDICT 59498, 55339, 67367 (보유하다, 명심하다, 역설하다).
ROOTS = {
    "보유":("保有","持有|拥有|保有|持有量|具备|保留|占有|保持|持有权","하다"),
    "명심":("銘心","牢记|铭记|铭心|记住|谨记|切记|记在|铭刻","하다"),
    "역설":("力說","强调|力言|力陈|极力|力主|强烈主张|着重","하다"),
    "연구":("硏究","研究","하다 되다 자"),
    "보호":("保護","保护|防护","하다 되다 자"),
    "공부":("工夫","学习|用功|读书","하다 시키다"),
    "가속":("加速","加速|加快","화 하다 되다"),
    "위험":("危險","危险|风险","성 하다"),
    "적극":("積極","积极|主动","적"),
    "기술":("技術","技术|技能","력 자"),
    "구축":("構築","构建|建设|建立|构筑|搭建|建造|修建|铺设","하다 되다"),
    "부여":("附與","授予|赋予|给予","하다 되다"),
    "자극":("刺戟","刺激","하다"),
    "손상":("損傷","损伤|受损|损害|破损","하다 되다"),
    "저해":("沮害","妨碍|阻碍|损害","하다"),
}
SINO = dict(경제="經濟", 사회="社會", 문화="文化", 환경="環境", 학교="學校", 부작용="副作用",
            치아="齒牙", 보호막="保護膜", 취지="趣旨", 비일비재="非一非再")
SENSES = {
    "기사":{"記事":"新闻|报道|文章","技師":"技师|司机|工程师","騎士":"骑士"},
    "수도":{"首都":"首都|首府","水道":"自来水|水管|水道"},
    "강도":{"強度":"强度|强弱","強盜":"强盗|抢劫"},
    "산성":{"酸性":"酸性","山城":"山城"},
    "최소":{"最少":"最少","最小":"最小"},
    "대신":{"代身":"代替|替代|反而","大臣":"大臣"},
    "주역":{"主役":"主角|主导|主要角色|主力|核心|主导者|主人公","周易":"周易|易经"},
    "역설":{"力說":ROOTS["역설"][1],"逆說":"悖论|逆说|反论|矛盾"},
    "구축":{"構築":ROOTS["구축"][1],"驅逐":"驱逐|驱赶"},
}


def nfc(value):
    return unicodedata.normalize("NFC",value.strip()) if isinstance(value,str) else ""


def category(code):
    code = nfc(code)
    return CODES.get(code.upper(), code.lower())


def split_derivational_suffix(lemma):
    lemma = nfc(lemma)
    for suffix in (*KOREAN, *CHINESE):
        if lemma.endswith(suffix) and len(lemma)>len(suffix):
            return lemma[:-len(suffix)],suffix
    return lemma,""


def matches(text, lemma):
    return bool(text and len(text)==len(lemma) and
                all(syl in READINGS.get(c,"") for c,syl in zip(text,lemma)))


def normalize_origin(lemma, item):
    """Normalize a candidate without consulting its Chinese translation."""
    if not isinstance(item,dict):
        return {}
    data = {**item, "type":category(item.get("type"))}
    original = data.get("original")
    if data["type"] not in ("sino_korean","hybrid") or not short(original):
        return data
    lemma = nfc(lemma)
    text = nfc(original)
    if re.search(H,text):
        text=text.translate(VARIANTS)
    text = re.sub(r"\s*[+＋]\s*", " + ", text)
    text = re.sub(rf"(?<={H})\s*[-‐‑–—－·]\s*(?=[가-힣㐀-鿿])", " + ", text)
    text = re.sub(rf"(?<={H})\s+(?={H})", "", text)
    text = re.sub(rf"(?<={H})\s*(?=[가-힣])|(?<=[가-힣])\s*(?={H})", " + ", text)
    root, suffix = split_derivational_suffix(lemma)
    if suffix in KOREAN and matches(text,root):
        text += " + " + suffix
    if suffix in KOREAN and text.endswith(" + "+suffix):
        data["type"]="hybrid"
    if suffix in CHINESE:
        base = text.split(" + ")[0]
        tail = text[len(base):]
        if matches(base,root) and (tail in (" + "+suffix," + "+CHINESE[suffix]) or
                (not tail and root in ROOTS and suffix in ROOTS[root][2].split())):
            text = base + CHINESE[suffix]
            data["type"]="sino_korean"
    data["original"]=text
    return data


def record(kind, original=None, language=None, status="local_verified"):
    return dict(type=kind, original=original, language=language, status=status)


def root_info(lemma):
    root,suffix=split_derivational_suffix(lemma)
    if root in ROOTS and suffix in ROOTS[root][2].split():
        return root,suffix
    return lemma,""


def dictionary_lookup(lemma, pos, sense, context=""):
    """Curated local entries only. Do not guess an ambiguous sense from spelling."""
    lemma=nfc(lemma)
    if lemma in NATIVE:
        return record("native")
    if lemma in LOANS:
        return record("loanword",*LOANS[lemma])
    if lemma in HYBRIDS:
        return record("hybrid",HYBRIDS[lemma])
    if lemma=="건성" and re.search("敷衍|漫不经心|马虎",sense) and "干性" not in sense:
        return record("native")
    if lemma=="칫솔질" and "刷牙" in sense:
        return record("hybrid","齒 + 솔 + 질")
    if lemma in SINO:
        return record("sino_korean",SINO[lemma])
    root,suffix=root_info(lemma)
    if suffix in KOREAN and re.search("名词|명사|noun",pos,re.I):
        return None
    if root in SENSES:
        options=[h for h,p in SENSES[root].items() if re.search(p,sense)]
        if len(options)!=1 or (lemma=="역설하다" and options[0]!="力說"):
            return None
        hanja=options[0]
    elif root in ROOTS and re.search(ROOTS[root][1],sense):
        hanja=ROOTS[root][0]
    else:
        return None
    if suffix in KOREAN:
        return record("hybrid",hanja+" + "+suffix)
    return record("sino_korean",hanja+CHINESE.get(suffix,""))


# Optional provider supplied by the host. No network dependency in the default path.
external_lookup = None


def short(x):
    return isinstance(x,str) and 0 < len(x.strip()) <= 100 and not re.search(r"https?://|[<>]",x)


def validate(row, item):
    _,lemma,pos,sense,_=row
    lemma=nfc(lemma)
    if not isinstance(item,dict):
        return "missing_origin"
    if "lemma" in item and nfc(item["lemma"])!=lemma:
        return "lemma_mismatch"
    kind, original, lang = (item.get(k) for k in ("type","original","language"))
    if kind not in CODES.values():
        return "invalid_category"
    if kind=="unknown":
        return "model_unknown"
    if original is not None and not short(original):
        return "invalid_format"
    if kind!="native" and original is None:
        return "missing_origin"
    if kind=="native" and original is not None:
        return "invalid_hanja"
    if kind=="loanword" and not (short(lang) and len(lang)<=20 and any(c.isalpha() for c in original)
            and not re.search("[가-힣]",original) and original!=sense and lang not in ("未知","不明","unknown")):
        return "invalid_format"
    local=dictionary_lookup(lemma,pos,sense)
    root,suffix=root_info(lemma)
    if root in SENSES and not local:
        return "sense_conflict"
    if kind=="sino_korean":
        if not re.fullmatch(H+"+",original):
            return "invalid_hanja"
        if len(original)!=len(lemma.replace(" ","")):
            return "hanja_length_mismatch"
        if not matches(original,lemma.replace(" ","")):
            return "invalid_hanja"
    if kind=="hybrid" and lemma not in HYBRIDS and not (lemma=="칫솔질" and local):
        parts=original.split(" + ")
        if len(parts)<2:
            return "hybrid_separator_missing"
        base,ending=split_derivational_suffix(lemma)
        if ending in KOREAN:
            if len(parts)!=2 or ending!=parts[1]:
                return "invalid_format"
            if base in LOANS and LOANS[base][0]==parts[0]:
                return None
            if len(base)!=len(parts[0]):
                return "hanja_length_mismatch"
            if not matches(parts[0],base):
                return "unverified_root"
        else:
            # Token-by-token agreement for compounds such as 손목 + 時計.
            offset=0
            han=ko=False
            for part in parts:
                segment=lemma[offset:offset+len(part)]
                if matches(part,segment):
                    han=True
                elif part==segment and re.fullmatch("[가-힣]+",part):
                    ko=True
                else:
                    return "unverified_root"
                offset+=len(part)
            if not (han and ko and offset==len(lemma)):
                return "unverified_root"
    if local and (kind,original,lang if kind=="loanword" else None)!=(
            local["type"],local["original"],local["language"]):
        return "sense_conflict"
    if kind=="native" and lemma in ("건성","칫솔질") and not local:
        return "sense_conflict"
    if not local and root in ROOTS:
        if suffix in KOREAN and re.search("名词|명사|noun",pos,re.I):
            return "sense_conflict"
        if kind not in ("sino_korean","hybrid") or not original.startswith(ROOTS[root][0]):
            return "unverified_root"
    return None


def origin(row,item,context="",lookup=False):
    if lookup:
        local=dictionary_lookup(*row[1:4],context)
        if local:
            return local
    data=normalize_origin(row[1],item)
    if validate(row,data):
        return UNKNOWN.copy()
    kind=data["type"]
    return record(kind,data.get("original"),data.get("language") if kind=="loanword" else None,"ai_inferred")


def align(words, items, *, stored=False, errors=None):
    """Only saved parallel arrays may omit identifiers. Never zip untrusted responses."""
    result=[None]*len(words)
    if errors is None:
        errors={}
    if not isinstance(items,list):
        errors.update(dict.fromkeys(range(len(words)),"missing_origin" if items is None else "invalid_format"))
        return result
    if stored and all(isinstance(v,dict) or v is None for v in items) and not any(
            isinstance(v,dict) and "index" in v for v in items):
        return items if len(items)==len(words) else result
    lemmas=[nfc(w[1]) if isinstance(w,list) and len(w)==5 else "" for w in words]
    seen=set()
    for item in items:
        if isinstance(item,list) and 3<=len(item)<=5:
            number,lemma,code=item[:3]
            data=dict(type=code,original=item[3] if len(item)>3 else None,language=item[4] if len(item)>4 else None)
        elif isinstance(item,dict):
            number,lemma=item.get("index"),item.get("lemma")
            data={k:item.get(k) for k in ("type","original","language")}
        else:
            continue
        lemma=nfc(lemma)
        if isinstance(number,str) and re.fullmatch(r"[0-9]{1,6}",number.strip()):
            number=int(number.strip())
        i=number-1 if type(number) is int and 1<=number<=len(words) else None
        if type(number) is not int and number is not None:
            for j,l in enumerate(lemmas):
                if l==lemma:
                    errors[j]="index_mismatch"
            continue
        if i is None or not lemma or lemmas[i]!=lemma:
            if i is not None:
                errors[i]="lemma_mismatch"
            if not lemma or lemmas.count(lemma)!=1 or root_info(lemma)[0] in SENSES:
                for j,l in enumerate(lemmas):
                    if l==lemma:
                        errors[j]="index_mismatch"
                continue
            i=lemmas.index(lemma)
        if i in seen:
            result[i]=None
            errors[i]="index_mismatch"
            continue
        seen.add(i)
        result[i]=dict(data,lemma=lemma)
    for i,v in enumerate(result):
        if v is None:
            errors.setdefault(i,"missing_origin")
        else:
            errors.pop(i,None)
    return result


CACHE_NAME="origin_cache"
MAX_TRIES=3


def cache_key(row):
    _,lemma,pos,sense,pair=map(nfc,row)
    # Require the same collocation for unknown or ambiguous senses.
    fields=[lemma,pos,sense]
    if root_info(lemma)[0] in SENSES or not sense or sense in ("未知","不明","未标注"):
        fields.append(pair)
    return hashlib.sha256(json.dumps(fields,ensure_ascii=False).encode()).hexdigest()


def load(read):
    try:
        cache=read(CACHE_NAME,{})
    except ValueError:
        cache={}
    return cache if isinstance(cache,dict) else {}


def resolve(row, item, cache, *, trusted=False, context="", external=False):
    """Trust verification flags only from server storage, never from the AI/browser."""
    if (trusted and isinstance(item,dict) and item.get("status")=="dictionary_verified"
            and nfc(item.get("lemma",row[1]))==nfc(row[1])
            and (item.get("type")=="native" or
                 (item.get("type") in ("sino_korean","loanword","hybrid") and short(item.get("original"))))):
        return item,None
    slot=cache.get(cache_key(row),{})
    known=slot.get("entry",{})
    if known.get("status")=="dictionary_verified":
        return known,None
    local=dictionary_lookup(*row[1:4],context)
    if local:
        return local,None
    if external and external_lookup:
        try:
            verified=external_lookup(*row[1:4],context)
            if verified and not validate(row,normalize_origin(row[1],verified)):
                return dict(origin(row,verified),status="dictionary_verified"),None
        except Exception:
            return UNKNOWN.copy(),"dictionary_unavailable"
    if item:
        candidate=origin(row,item)
        if candidate["type"]!="unknown":
            return candidate,None
    if known and slot.get("version")==RULE_VERSION:
        candidate=origin(row,known)
        if candidate["type"]!="unknown":
            return candidate,None
    reason=validate(row,normalize_origin(row[1],item)) if item else "missing_origin"
    return UNKNOWN.copy(),reason


def remember(cache,row,entry):
    if entry["type"]=="unknown":
        return
    key=cache_key(row)
    if cache.get(key,{}).get("entry",{}).get("status")!="dictionary_verified":
        cache[key]=dict(version=RULE_VERSION,entry=entry)


def failure_key(key,row):
    return key+":"+cache_key(row)


def diagnostic(key,row,item,reason,attempts):
    data=item if isinstance(item,dict) else {}
    # Whitelist short lexical data, never store raw responses or sentences.
    def safe(value):
        return nfc(value) if short(value) and re.fullmatch(r"[\w +＋·‐–—?-]{1,64}",nfc(value)) and not re.search(r"sk-|Bearer",value,re.I) else None
    return dict(version=RULE_VERSION,status="unknown",questionKey=key,lemma=safe(row[1]),category=safe(data.get("type")),
                original=safe(data.get("original")),language=safe(data.get("language")),
                normalized=safe(normalize_origin(row[1],data).get("original")),reason=reason,attempts=attempts)


def recover(row,item,cache,key,context=""):
    entry,reason=resolve(row,item,cache,trusted=True,context=context)
    failure=cache.get(failure_key(key,row),{})
    if reason and failure.get("version")!=RULE_VERSION and failure.get("original"):
        entry,_=resolve(row,dict(type=failure.get("category"),original=failure["original"],
                                 language=failure.get("language")),cache)
    return entry


def clean_detail(data, entry, lemma):
    detail = data.pop("originDetail",None)
    if not isinstance(detail,dict) or not entry or entry["type"]=="unknown":
        return
    detail=normalize_origin(lemma,detail)
    if detail.get("type")!=entry["type"] or detail.get("original")!=entry["original"]:
        return
    clean = dict(entry)
    for field in ("usageNote","originalMeaning","abbreviation"):
        if short(detail.get(field)):
            clean[field]=detail[field]
    parts = detail.get("components")
    if (entry["type"] in ("hybrid","sino_korean") and isinstance(parts,list) and parts
            and all(isinstance(p,dict) and all(short(p.get(k)) for k in ("ko","meaning")) for p in parts)
            and "".join(p["ko"] for p in parts)==lemma.replace(" ","")
            and all(p.get("original") is None or short(p["original"]) for p in parts)
            and "".join(p.get("original") or p["ko"] for p in parts)==entry["original"].replace(" + ","")):
        clean["components"]=[{k:p[k] for k in ("ko","original","meaning","role","type") if short(p.get(k))} for p in parts]
    related=detail.get("related")
    if isinstance(related,list):
        clean["related"]=[r for r in related if isinstance(r,list) and len(r)==3 and short(r[0])
                          and short(r[2]) and (r[1] is None or short(r[1]))][:4]
    data["originDetail"]=clean
