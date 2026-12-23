"""End-to-end browser checks with disposable study data and a local Chrome profile."""
import asyncio
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from fastapi.responses import HTMLResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server

os.environ.update(AI_API_KEY="", AI_MODEL="")
result = []
finished = threading.Event()


@server.app.middleware("http")
async def tests(request, call_next):
    if request.url.path == "/check":
        return HTMLResponse(Path(__file__).with_name("browser.html").read_text("utf8"))
    if request.url.path == "/report":
        result.append((await request.body()).decode())
        finished.set()
        return HTMLResponse("ok")
    return await call_next(request)


def run(temp):
    chrome = next((path for base in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
                   if (path := Path(os.getenv(base,"")) / "Google/Chrome/Application/chrome.exe").is_file()), None)
    if not chrome:
        raise SystemExit("Google Chrome installation not found.")
    server.DATA = temp / "data"
    server.init()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        uv = uvicorn.Server(uvicorn.Config(server.app, log_level="error", proxy_headers=False))
        # Chrome cancels large MP3 transfers while navigating between questions.
        def serve():
            with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as loop:
                loop.run(uv.serve(sockets=[sock]))

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        try:
            while not uv.started:
                if not thread.is_alive():
                    raise RuntimeError("Test server failed")
                time.sleep(.05)
            cmd = [chrome, "--headless", "--mute-audio", "--disable-audio-output", "--no-first-run",
                   f"--user-data-dir={temp / 'profile'}", "--window-size=1200,900",
                   "--autoplay-policy=no-user-gesture-required", f"http://127.0.0.1:{port}/check"]
            with subprocess.Popen(cmd, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW) as proc:
                try:
                    if not finished.wait(45):
                        raise SystemExit("Browser tests timed out")
                    time.sleep(.5)
                finally:
                    proc.terminate()
        finally:
            uv.should_exit = True
            thread.join(5)
    print(result[0])
    if not all(line.startswith("OK ") for line in result[0].splitlines()):
        raise SystemExit(1)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        run(Path(directory))
