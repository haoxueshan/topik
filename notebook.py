"""Incremental, revision-checked study cards. Caller holds the server data lock."""
import time
import uuid
from fastapi import HTTPException
from ai_service import valid_point, valid_row
import origins

DAY = 86400000
INTERVALS = (1,3,7,14,30,60,120)
CATEGORIES = ("基础语法","原因与结果","转折与对比","条件与假设","目的与意图","时间与顺序",
              "推测与判断","间接引用","敬语","高级书面语","其他")


def card_origin(card,cache):
    if card["kind"]=="word" and card["sources"]:
        src=card["sources"][-1]
        row=src["row"]
        item=card.get("origin") or {}
        # Saved cards can predate a corrected lesson. Keep review state untouched.
        if item.get("status")!="dictionary_verified":
            current=origins.recover(row,None,cache,src["key"])
            if current["type"]!="unknown":
                return current
        return origins.recover(row,item,cache,src["key"],src.get("quote",""))


def snapshot(data,read=None):
    if read:
        cache=origins.load(read)
        for card in data["cards"].values():
            if card["kind"]=="word" and card["sources"]:
                card["origin"]=card_origin(card,cache)
    return {"cards":list(data["cards"].values()),"categories":CATEGORIES}


def schedule(card, rating, now):
    stage=min(max(card["stage"],0),len(INTERVALS))
    if rating=="forgot":
        card["lapseCount"]+=1
        stage,delay=0,600000
    elif rating=="hard":
        delay=INTERVALS[max(0,stage-1)]*DAY//2
    elif rating in ("good","easy"):
        stage=min(len(INTERVALS),stage+(2 if rating=="easy" else 1))
        delay=INTERVALS[stage-1]*DAY
    else:
        raise HTTPException(400,"无效的复习等级")
    card.update(stage=stage,reviewCount=card["reviewCount"]+1,lastReviewedAt=now,
                nextReviewAt=now+delay,lastRating=rating,mastered=False)


def short(value):
    return value[:500] if isinstance(value,str) else ""


def parts(detail):
    return {k:[r for r in detail[k][:8] if valid_row(r,size)]
            for k,size in (("rules",3),("examples",2),("compare",3))
            if isinstance(detail,dict) and isinstance(detail.get(k),list)}


def add(data, value, question, now):
    row,kind,key=value.get("row"),value.get("kind"),value.get("key")
    if not valid_point(kind,row) or not isinstance(key,str):
        raise HTTPException(400,"收藏内容无效")
    tid,part,no,_=question(key)
    word=kind=="word"
    lemma,meaning=(row[1],row[3]) if word else (row[0],row[1])
    pos=row[2] if word else ""
    source=dict(key=key,testId=tid,part=part,number=no,row=row,
                quote=short(value.get("quote")) if word else row[3])
    if word and row[0] not in source["quote"]:
        source["quote"]=""
    cards=data["cards"]
    card=next((c for c in cards.values() if (c["kind"],c["lemma"],c["meaning"],c["pos"])==
               (kind,lemma,meaning,pos)),None)
    if not card:
        card=dict(id=uuid.uuid4().hex,kind=kind,revision=0,lemma=lemma,meaning=meaning,pos=pos,
                  sources=[],createdAt=now,reviewCount=0,stage=0,nextReviewAt=now,lastReviewedAt=None,
                  lapseCount=0,lastRating=None,mastered=False)
        if word:
            card.update(form=row[0],pronunciation=short(value.get("pronunciation")),
                        origin=origins.origin(row,value.get("origin"),source["quote"],lookup=True),pair=row[4])
        else:
            category=value.get("category")
            card.update(category=category if category in CATEGORIES else "其他",quote=row[3],translation=row[5])
        cards[card["id"]]=card
    existing = next((s for s in card["sources"] if s["key"]==key and s["row"]==row), None)
    changed = False
    if not existing:
        card["sources"].append(source)
        changed = True
    elif not existing.get("quote") and source["quote"]:
        existing["quote"] = source["quote"]
        changed = True
    if word and card["origin"]["type"]=="unknown":
        improved=origins.origin(row,value.get("origin"),source["quote"],lookup=True)
        if improved["type"]!="unknown":
            card["origin"]=improved
            changed=True
    if not word:
        for field, rows in parts(value.get("detail")).items():
            if rows and not card.get(field):
                card[field]=rows
                changed=True
    if changed:
        card["revision"]+=1


def update(value,read,write,question):
    data=read("notebook",{"cards":{},"applied":{}})
    op,token=value.get("op"),value.get("opId")
    if not isinstance(token,str) or not 1<=len(token)<=100:
        raise HTTPException(400,"缺少操作编号")
    if token in data["applied"]:
        return snapshot(data,read)
    now=int(time.time()*1000)
    if op=="add":
        add(data,value,question,now)
    else:
        card=data["cards"].get(short(value.get("id")))
        if not card or value.get("revision")!=card["revision"]:
            raise HTTPException(409,"收藏已在其他设备修改，请刷新后重试。")
        if op=="remove":
            del data["cards"][card["id"]]
        elif op=="review":
            schedule(card,value.get("rating"),now)
        elif op=="master":
            card.update(mastered=not card["mastered"],nextReviewAt=now)
        elif op=="category" and card["kind"]=="grammar" and value.get("category") in CATEGORIES:
            card["category"]=value["category"]
        else:
            raise HTTPException(400,"操作无效")
        card["revision"]+=1
    data["applied"][token]=now
    write("notebook",data)
    return snapshot(data,read)


def cached_detail(card_id,read):
    from ai_service import valid_detail
    card=read("notebook",{"cards":{}})["cards"].get(card_id)
    if not card:
        raise HTTPException(404)
    kind=card["kind"]
    for src in reversed(card["sources"]):
        try:
            lesson=read("explanations/"+src["key"]) or {}
            rows=lesson["notes"]["words" if kind=="word" else "grammar"]
            detail=lesson["details"][kind+":"+str(rows.index(src["row"]))]
            if valid_detail(kind,detail):
                if kind=="word" and "originDetail" in detail:
                    origins.clean_detail(detail,card_origin(card,origins.load(read)),card["lemma"])
                return detail
        except (KeyError,ValueError,AttributeError,TypeError):
            continue
    return None
