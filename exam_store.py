"""Exam operations. The caller holds the existing cross-process data lock."""
import time
import uuid

from fastapi import HTTPException


def conflict(message="进度已在其他设备更新，请重新载入服务器进度。"):
    raise HTTPException(409, message)


def ident(value):
    if not isinstance(value, str) or not value or len(value) > 100:
        raise HTTPException(400, "缺少有效的考试 ID")
    return value


def save_sessions(write, sessions):
    # Keep the original layout for a single unfinished session.
    write("active", {"sessions": sessions} if len(sessions) > 1 else next(iter(sessions.values()), None))


def sessions_for(read, write, records):
    raw = read("active")
    if not raw:
        return {}
    sessions = raw.get("sessions")
    migrated = sessions is None and not {"sessionId","revision","status","updatedAt"} <= raw.keys()
    if sessions is None:
        sid = raw.get("sessionId") or raw.get("id") or uuid.uuid4().hex
        if migrated:
            raw.update(id=sid, sessionId=sid, revision=raw.get("revision",0), status="active", updatedAt=int(time.time()*1000))
        sessions = {sid: raw}
    # records.json is the commit point. Repair a crash before clearing active.json.
    closed = set(records.get("closedIds", []))
    closed.update(a.get("sessionId", a.get("id")) for a in records.get("attempts", []))
    live = {k: v for k, v in sessions.items() if k not in closed}
    if migrated or len(live) != len(sessions):
        save_sessions(write, live)
    return live


def check_revision(current, value):
    if not current or type(value.get("revision")) is not int:
        conflict()
    if value["revision"] != current["revision"]:
        # A save can reach the server while its acknowledgement is lost.
        if not (current.get("writeId") and value.get("previousWrite") == current["writeId"]
                and value["revision"] + 1 == current["revision"]):
            conflict()


def apply(name, value, read, write):
    if not isinstance(value, dict) or not value.get("op"):
        conflict("旧版整份保存已停用，请刷新页面。")
    op = value["op"]
    rec = read("records") or {}
    attempts = rec.setdefault("attempts", [])
    if name == "records" and op != "submit":
        if op == "prefs":
            patch = value.get("patch")
            if not isinstance(patch, dict) or set(patch) - {"level","zoom","follow","trans"}:
                raise HTTPException(400)
            rec.setdefault("prefs", {}).update(patch)
        elif op == "master":
            rec.setdefault("mastered", {})[ident(value.get("key"))] = int(time.time()*1000)
        elif op in ("delete", "score"):
            aid = ident(value.get("attemptId"))
            a = next((x for x in attempts if x["id"] == aid), None)
            if not a:
                conflict("这条成绩已删除。")
            if op == "delete":
                if value.get("revision") != a.get("revision", 0):
                    conflict()
                attempts.remove(a)
                rec.setdefault("closedIds", []).append(aid)
            else:
                key, score = ident(value.get("key")), value.get("score")
                if key not in a["keys"] or not key.startswith("W:") or (score is not None and type(score) is not int):
                    raise HTTPException(400)
                scores = a.setdefault("wself", {})
                if scores.get(key) != value.get("before") and scores.get(key) != score:
                    conflict("自评分已在其他设备修改，请刷新。")
                if score is None:
                    scores.pop(key, None)
                else:
                    scores[key] = score
                a["revision"] = a.get("revision", 0) + 1
        else:
            raise HTTPException(400)
        write("records", rec)
        return {"ok": True, "revision": a["revision"] if op == "score" else None}

    sid = ident(value.get("sessionId"))
    sessions = sessions_for(read, write, rec)
    current = sessions.get(sid)
    prior = next((x for x in attempts if x["id"] == sid), None)
    if sid in rec.get("closedIds", []):
        conflict("此考试已放弃或删除。")
    if name == "records":
        a = value.get("attempt")
        if (not isinstance(a, dict) or a.get("id") != sid or a.get("attemptId") != sid
                or a.get("sessionId") != sid or not isinstance(a.get("answers"), dict)
                or not isinstance(a.get("keys"), list) or "wself" in a or "revision" in a):
            raise HTTPException(400, "成绩和考试 ID 不匹配")
        if prior:
            if {k:v for k,v in prior.items() if k not in ("revision","wself")} != a:
                conflict("相同考试 ID 已提交不同答案。")
            return {"ok": True, "attempt": prior}
        check_revision(current, value)
        snap = value.get("snapshot")
        if (not isinstance(snap,dict) or snap.get("sessionId") != sid or
                any(a.get(k) != current.get(k) for k in ("testId","mode","startedAt","part")) or
                any(a.get(k) != snap.get(k) for k in ("answers","flags","used")) or
                a["keys"] != [key for b in current["booklets"] for key in b["keys"]]):
            conflict("成绩与考试会话不一致。")
        attempts.append(a)
        write("records", rec)
        del sessions[sid]
        save_sessions(write, sessions)
        return {"ok": True, "attempt": a}

    if prior:
        conflict("此场考试已交卷。")
    if op == "discard":
        check_revision(current, value)
        rec.setdefault("closedIds", []).append(sid)
        write("records", rec)
        del sessions[sid]
        save_sessions(write, sessions)
        return {"ok": True}
    if op not in ("start", "save"):
        raise HTTPException(400)
    state = value.get("state")
    token = ident(value.get("writeId"))
    if (not isinstance(state, dict) or state.get("id") != sid or state.get("sessionId") != sid
            or not isinstance(state.get("answers"), dict)
            or not isinstance(state.get("booklets"), list) or not state["booklets"]
            or not all(isinstance(b,dict) and isinstance(b.get("keys"),list)
                       and all(isinstance(k,str) for k in b["keys"]) for b in state["booklets"])):
        raise HTTPException(400, "进度格式错误")
    if current and current.get("writeId") == token:
        if any(current.get(k) != v for k,v in state.items() if k not in ("revision","updatedAt","writeId","status")):
            conflict()
        return {"ok": True, "revision":current["revision"]}
    if op == "start":
        if current or value.get("revision") != 0:
            conflict()
    else:
        check_revision(current, value)
        if any(state.get(k) != current.get(k) for k in ("testId","booklets","mode","startedAt","part")):
            conflict()
    revision = current["revision"] + 1 if current else 1
    sessions[sid] = {**state, "revision":revision, "writeId":token, "updatedAt":int(time.time()*1000), "status":"active"}
    save_sessions(write, sessions)
    return {"ok":True, "revision":revision}
