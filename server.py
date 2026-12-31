"""Standalone or authenticated multi-user TOPIK service."""
import base64
import ipaddress
import json
import os
import secrets
import socket
import sys
import httpx
import anyio
import ai_budget
from platform_access import Platform
from study_store import StudyStore, owner
import threading
import time
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path

import exam_store
import notebook
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text("utf-8-sig").splitlines():
        key, sep, value = line.partition("=")
        if sep and not key.lstrip().startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))

HOST = os.getenv("APP_HOST", "127.0.0.1")
PORT = int(os.getenv("APP_PORT", "8080"))
PASSWORD = os.getenv("ACCESS_PASSWORD", "")
TESTS = json.loads((ROOT / "app/data/tests.js").read_text("utf8").split(" = ", 1)[1].strip().rstrip(";"))
platform = Platform.configured()


@asynccontextmanager
async def lifespan(app):
    app.state.ai_slots = anyio.CapacityLimiter(int(os.getenv("TOPIK_AI_WORKERS", "6")))
    async with httpx.AsyncClient(timeout=3, trust_env=False, follow_redirects=False) as client:
        app.state.access = client
        yield


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
INDEX = (ROOT / "app/index.html").read_text("utf8")


def store():
    return StudyStore(DATA, owner.get())


def locked():
    return store().locked()


def read(name, default=None):
    return store().read(name, default)


def write(name, value):
    store().write(name, value)


def inventory():
    available = []
    for tid, t in TESTS.items():
        base = ROOT / "papers" / str(t["n"]) / t["level"]
        tracks = ["full"] if t["audio"] == "full" else [f"{i:02}" for i in range(t["audio"])]
        files = [base / "audio" / (n + ".mp3") for n in tracks]
        files.extend(base / "img" / f"{doc}-{n+1:02}.jpg"
                     for doc, info in t["docs"].items() for n in range(info["pages"]))
        if all(p.is_file() and p.stat().st_size for p in files):
            available.append(tid)
        else:
            print("Incomplete paper:", tid)
    return available


AVAILABLE = inventory()


def init():
    if platform:
        DATA.mkdir(exist_ok=True)
        return
    with locked():
        (DATA / "explanations").mkdir(exist_ok=True)
        for key, initial in dict(records=None, active=None, favorites=[], study={"items": {}}).items():
            if not (DATA / (key + ".json")).exists():
                write(key, initial)
        exam_store.sessions_for(read, write, read("records") or {})
    if not AVAILABLE:
        raise SystemExit("Missing papers. Check papers/ and app/data/.")
    print(f"Ready: {len(AVAILABLE)} / {len(TESTS)} complete papers.")


@app.middleware("http")
async def protect(request: Request, call_next):
    if platform is None:
        return await personal(request, call_next)
    path = request.url.path
    entry = path in ("/", "/index.html", "/app/", "/app/index.html")
    if request.method not in ("GET", "HEAD") and request.headers.getlist("origin") != [platform.origin]:
        return JSONResponse({"detail": "请求来源错误"}, 403)
    try:
        principal = await platform.resolve(request.app.state.access, request)
    except HTTPException as exc:
        if entry and exc.status_code in (401, 403):
            return RedirectResponse("/", 303, headers={"Cache-Control":"no-store"})
        return JSONResponse({"detail": exc.detail}, exc.status_code, headers={"Cache-Control":"no-store"})
    if path.startswith("/api/") and request.headers.getlist("x-page-owner") != [principal.id]:
        return JSONResponse({"detail": "账号已切换，请刷新页面。"}, 409,
                            headers={"Cache-Control":"no-store"})
    request.state.principal = principal
    token = owner.set(principal.id)
    try:
        if entry:
            html = INDEX.replace('<html lang="zh-CN">', f'<html lang="zh-CN" data-owner="{principal.id}" data-prefix="{platform.prefix}">')
            response = HTMLResponse(html)
        else:
            response = await call_next(request)
        response.headers["Cache-Control"] = "no-store" if entry or path.startswith("/api/") else "private, no-cache"
        return response
    finally:
        owner.reset(token)


async def personal(request, call_next):
    client = request.client.host if request.client else ""
    local = client in ("127.0.0.1", "::1") and request.url.hostname in ("localhost", "127.0.0.1", "::1")
    if not local:
        if not PASSWORD:
            return JSONResponse({"error": "Remote access disabled"}, 403)
        auth = b"Basic " + base64.b64encode(("topik:" + PASSWORD).encode())
        if not secrets.compare_digest(auth, request.headers.get("authorization", "").encode()):
            return JSONResponse({}, 401, headers={"WWW-Authenticate": 'Basic realm="TOPIK", charset="UTF-8"'})
    if request.method == "POST":
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({}, 403)
    # The small entry page selects versioned scripts. Serve it afresh even when
    # an extracted update has the same size and timestamp as the previous build.
    path = request.url.path
    if request.method in ("GET", "HEAD") and path in ("/", "/index.html", "/app/", "/app/index.html"):
        return FileResponse(ROOT / "app" / "index.html", headers={"Cache-Control": "no-store"})
    response = await call_next(request)
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    elif path.endswith((".js", ".css")):
        response.headers["Cache-Control"] = "private, no-cache"
    return response


@app.get("/api/ping")
@app.post("/api/closing")
def ping():
    return {"ok": True}


@app.get("/api/health")
def health(request: Request):
    principal = getattr(request.state, "principal", None)
    return {"ok": True, "member": bool(principal and principal.member), "papers": AVAILABLE, "auto": os.getenv("AI_AUTO_EXPLAIN", "true").lower() == "true",
            "ai": bool(os.getenv("AI_MODEL") and os.getenv("AI_API_KEY"))}


async def body(request):
    # The original core uses text/plain fetch and sendBeacon, including literal null.
    try:
        return await request.json()
    except ValueError:
        raise HTTPException(400, "JSON 格式错误")


def question(key):
    try:
        tid, part, number = key.rsplit("-", 2)
        no = int(number)
        first = 51 if part == "W" else 31 if part == "R" and tid.endswith("-I") else 1
        if (tid in AVAILABLE and part in ("L", "R", "W") and str(no) == number
                and 0 <= no - first < len(TESTS[tid]["q"][part])):
            return tid, part, no, no - first
    except (AttributeError, KeyError, ValueError):
        pass
    raise HTTPException(400, "题号无效")


@app.get("/api/notebook")
def cards():
    with locked():
        return notebook.snapshot(read("notebook",{"cards":{}}),read)


@app.get("/api/notebook/{card_id}")
def card_detail(card_id:str):
    with locked():
        return {"detail":notebook.cached_detail(card_id,read)}


@app.post("/api/notebook")
def change_card(value:dict):
    with locked():
        return notebook.update(value,read,write,question)


@app.get("/api/{name}")
def get_data(name: str, sessions: bool = False):
    if name not in {"records", "active", "favorites", "study"}:
        raise HTTPException(404)
    with locked():
        if name == "active":
            live = exam_store.sessions_for(read, write, read("records") or {})
            ordered = sorted(live.values(), key=lambda s:s["updatedAt"], reverse=True)
            return ordered if sessions else next(iter(ordered), None)
        return read(name, {"study": {"items": {}}, "favorites": []}.get(name))


@app.post("/api/study/clear")
def clear_study(value: dict):
    # A scope is an exact paper or subject identifier, or an explicit "all".
    scope = value.get("scope")
    include = value.get("includeAttempts", False)
    if not isinstance(scope, str) or type(include) is not bool:
        raise HTTPException(400, "清除范围无效")
    if scope != "all" and scope not in TESTS:
        tid, _, part = scope.rpartition("-")
        if (tid not in TESTS or part not in ("L", "R", "W")
                or part not in TESTS[tid]["q"] or include):
            raise HTTPException(400, "清除范围无效")

    def matches(key):
        return scope == "all" or key.startswith(scope + "-")

    with locked():
        state = read("study", {"items": {}})
        removed = [key for key in state["items"] if matches(key)]
        for key in removed:
            del state["items"][key]
        if state.get("last") and matches(state["last"]):
            state.pop("last")
        write("study", state)

        deleted = []
        if include:
            records = read("records") or {}
            attempts = records.get("attempts", [])
            deleted = [a["id"] for a in attempts if a.get("mode") in ("practice", "redo")
                       and (scope == "all" or a.get("testId") == scope)]
            if deleted:
                records.setdefault("closedIds", []).extend(deleted)
                records["attempts"] = [a for a in attempts if a["id"] not in deleted]
                write("records", records)
        return {"study": state, "deleted": deleted, "count": len(removed)}


def update(name, value):
    with locked():
        if name in {"records", "active"}:
            return exam_store.apply(name, value, read, write)
        elif name == "favorites":
            key = value["key"]
            question(key)
            items = [k for k in read(name, []) if k != key]
            if value.get("on"):
                items.insert(0, key)
            write(name, items)
            return items
        elif name == "study":
            state = read(name, {"items": {}})
            key = value["key"]
            _, part, _, _ = question(key)
            state["last"] = key
            item = state["items"].setdefault(key, {})
            if "draft" in value and part == "W":
                item["draft"] = str(value["draft"])[:12000]
            if "answer" in value and part != "W":
                from ai_service import correct
                ans = value["answer"]
                if type(ans) is not int or not 1 <= ans <= 4:
                    raise HTTPException(400)
                item.update(answer=ans, correct=correct(*question(key)), ts=int(time.time()*1000))
                if ans != item["correct"]:
                    item["wrong"] = item.get("wrong", 0) + 1
                    item["lastWrong"] = item["ts"]
                    item["wrongAnswer"] = ans
            write(name, state)
            return item
        else:
            raise HTTPException(404)
    return {"ok": True}


@app.post("/api/explain")
@app.post("/api/writing/review")
async def explain(request: Request, value: dict):
    import ai_service
    key = value.get("key")
    q = question(key)
    if (q[1] == "W") != request.url.path.endswith("/review"):
        raise HTTPException(400)
    principal = getattr(request.state, "principal", None)
    if principal and value.get("refresh"):
        raise HTTPException(403, "共享解析只允许管理员更新")
    data = store()

    def work():
        options = {}
        if principal:
            options = dict(account=principal.id, usage_lock=data.locked,
                           before_call=lambda kind: ai_budget.reserve(data, principal.member, kind),
                           generation=data.generation)
        return ai_service.generate(ROOT, key, q, TESTS[q[0]], value,
                                   data.cache_lock, data.read, data.write, **options)

    return await anyio.to_thread.run_sync(work, limiter=getattr(request.app.state, "ai_slots", None))


@app.post("/api/{name}")
async def save(name: str, request: Request):
    from starlette.concurrency import run_in_threadpool
    value = await body(request)
    if name in {"favorites", "study"} and (not isinstance(value, dict) or "key" not in value):
        raise HTTPException(400)
    return await run_in_threadpool(update, name, value)


app.mount("/papers", StaticFiles(directory=ROOT / "papers"), name="papers")
app.mount("/app", StaticFiles(directory=ROOT / "app", html=True), name="app")
app.mount("/", StaticFiles(directory=ROOT / "app", html=True), name="home")


if __name__ == "__main__":
    init()
    if "--init" in sys.argv:
        sys.exit()
    if platform is None and HOST not in ("localhost", "127.0.0.1", "::1") and not PASSWORD:
        sys.exit("Set ACCESS_PASSWORD in .env before enabling remote access.")
    addr = "127.0.0.1" if HOST in ("0.0.0.0", "localhost") else HOST
    url = f"http://{'['+addr+']' if ':' in addr else addr}:{PORT}/"
    print("TOPIK", url, flush=True)
    if HOST == "0.0.0.0":
        for ip in sorted(set(socket.gethostbyname_ex(socket.gethostname())[2])):
            if not ipaddress.ip_address(ip).is_loopback:
                label = "Tailscale" if ipaddress.ip_address(ip) in ipaddress.ip_network("100.64.0.0/10") else "LAN"
                print(label, f"http://{ip}:{PORT}/", flush=True)
    if "--open" in sys.argv:
        def launch():
            for _ in range(50):
                try:
                    with socket.create_connection((addr, PORT), timeout=.3):
                        webbrowser.open(url)
                        return
                except OSError:
                    time.sleep(.15)
        threading.Thread(target=launch, daemon=True).start()
    uvicorn.run(app, host=HOST, port=PORT, proxy_headers=False, access_log=False)
