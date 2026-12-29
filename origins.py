"""Conservative origin validation. Format checks do not constitute dictionary verification."""
import re

UNKNOWN = dict(type="unknown", original=None, language=None, status="unknown")
NATIVE = set("하늘 마음 사람 먹다 어렵다 아름답다".split())
SINO = dict(경제="經濟", 사회="社會", 문화="文化", 환경="環境", 학교="學校", 연구="硏究")
LOANS = {"컴퓨터":("computer","英语"),"스트레스":("stress","英语"),
         "아르바이트":("Arbeit","德语"),"앙케트":("enquête","法语")}
HYBRIDS = dict(공부하다="工夫 + 하다",연구하다="硏究 + 하다",손목시계="손목 + 時計",
               인터넷망="Internet + 網",보호하다="保護 + 하다")
SENSES = {"기사":{"記事":"新闻|报道|文章", "技師":"技师|司机|工程师", "騎士":"骑士"},
          "수도":{"首都":"首都|首府", "水道":"自来水|水管|水道"}}


def dictionary_lookup(lemma, pos, sense, context):
    """Optional adapter. Return a sense-matched entry only after an actual lookup."""
    return None


def short(x):
    return isinstance(x,str) and 0 < len(x.strip()) <= 100 and not re.search(r"https?://|[<>]",x)


def origin(row, item, context="", lookup=False):
    _, lemma, pos, sense, _ = row
    verified = None
    if lookup:
        try:
            verified = dictionary_lookup(lemma,pos,sense,context)
        except Exception:
            pass  # Optional services cannot invalidate an otherwise usable lesson.
    if verified:
        item = verified
    if not isinstance(item,dict) or item.get("lemma",lemma)!=lemma:
        return UNKNOWN.copy()
    kind, original, lang = (item.get(k) for k in ("type","original","language"))
    if not isinstance(kind,str) or (original is not None and not short(original)):
        return UNKNOWN.copy()
    if kind=="native":
        valid = original is None
    elif kind=="sino_korean":
        valid = bool(re.fullmatch("[㐀-鿿豈-﫿]+",original or "")) and len(original)==len(lemma.replace(" ",""))
    elif kind=="loanword":
        valid = (short(lang) and len(lang)<=20 and bool(original) and any(c.isalpha() for c in original)
                 and not re.search("[가-힣]",original) and original!=sense and lang not in ("未知","不明","unknown"))
    elif kind=="hybrid":
        parts = [p.strip() for p in (original or "").split("+")]
        valid = (len(parts)>=2 and all(re.search("[가-힣㐀-鿿豈-﫿a-zA-Z]",p) for p in parts)
                 and sum(bool(re.search(p,original)) for p in ("[가-힣]","[㐀-鿿豈-﫿]","[a-zA-Z]"))>=2)
        original = " + ".join(parts)
    else:
        return UNKNOWN.copy()
    if not verified:
        if lemma in NATIVE:
            valid &= kind=="native"
        elif lemma in SINO:
            valid &= kind=="sino_korean" and original==SINO[lemma]
        elif lemma in HYBRIDS:
            valid &= kind=="hybrid" and original==HYBRIDS[lemma]
        elif lemma in LOANS:
            valid &= kind=="loanword" and (original,lang)==LOANS[lemma]
        elif lemma in SENSES:
            valid &= kind=="sino_korean" and [x for x,p in SENSES[lemma].items() if re.search(p,sense)]==[original]
    if not valid:
        return UNKNOWN.copy()
    return dict(type=kind,original=original,language=lang if kind=="loanword" else None,
                status="dictionary_verified" if verified else "ai_inferred")


def align(words, items):
    """Match compact AI rows by one-based index AND lemma, never by position alone."""
    result = [None] * len(words)
    if not isinstance(items, list):
        return result
    if not any(isinstance(item, list) for item in items):
        # Old unnumbered arrays are usable only when complete.
        return items if len(items) == len(words) else result
    seen = set()
    kinds = {"N":"native", "H":"sino_korean", "L":"loanword", "M":"hybrid", "?":"unknown"}
    for item in items:
        if not isinstance(item,list) or not 3 <= len(item) <= 5:
            continue
        number, lemma, code = item[:3]
        if type(number) is not int or not 1 <= number <= len(words) or not isinstance(code,str):
            continue
        i = number - 1
        if i in seen:
            result[i] = None
            continue
        seen.add(i)
        row = words[i]
        if not isinstance(row,list) or len(row)!=5 or row[1]!=lemma or code not in kinds:
            continue
        result[i] = dict(type=kinds[code], lemma=lemma, original=item[3] if len(item)>3 else None,
                         language=item[4] if len(item)>4 else None)
    return result


def clean_detail(data, entry, lemma):
    detail = data.pop("originDetail",None)
    if not isinstance(detail,dict) or not entry or entry["type"]=="unknown":
        return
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
