"""Local filesystem adapter. Sessions own private records, not shared lesson assets."""
import json
import os
import tempfile
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

owner = ContextVar("owner", default=None)


@contextmanager
def file_lock(directory: Path, name=".lock"):
    # A new open file description per acquisition also serializes worker threads.
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / name).open("a+b") as handle:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield


class StudyStore:
    def __init__(self, root, user_id):
        self.private = root / "users" / user_id if user_id else root
        self.shared = root / "shared" if user_id else root

    def path(self, name):
        directory = self.shared if name.startswith("explanations/") or name == "origin_cache" else self.private
        return directory / (name + ".json")

    def locked(self):
        return file_lock(self.private)

    def cache_lock(self):
        return file_lock(self.shared)

    def generation(self, key):
        # Only validated question keys reach this method. Never hold the account
        # or the cache metadata lock while waiting on a model request.
        return file_lock(self.shared / "generation", key + ".lock")

    def read(self, name, default=None):
        path = self.path(name)
        return json.loads(path.read_text("utf-8-sig")) if path.exists() else default

    def write(self, name, value):
        path = self.path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf8") as handle:
            tmp = Path(handle.name)
            try:
                json.dump(value, handle, ensure_ascii=False, allow_nan=False)
                handle.flush()
                os.fsync(handle.fileno())
                handle.close()
                os.replace(tmp, path)
            finally:
                tmp.unlink(missing_ok=True)
