"""The only adapter that knows about the external session service."""
import os
import re
from dataclasses import dataclass
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from fastapi import HTTPException


@dataclass(frozen=True)
class Principal:
    id: str
    member: bool


class Platform:
    def __init__(self, origin, endpoint, prefix):
        url = urlsplit(origin)
        auth = urlsplit(endpoint)
        if (url.scheme not in ("http", "https") or not url.hostname or url.username
                or origin != f"{url.scheme}://{url.netloc}"
                or auth.scheme not in ("http", "https") or not auth.hostname or auth.username
                or auth.query or auth.fragment or not re.fullmatch(r"(?:/[a-zA-Z0-9_-]+)*", prefix)):
            raise RuntimeError("Check TOPIK_PUBLIC_ORIGIN, TOPIK_ACCESS_URL and TOPIK_PREFIX")
        self.origin, self.endpoint, self.prefix = origin, endpoint, prefix

    @classmethod
    def configured(cls):
        mode = os.getenv("TOPIK_MODE", "personal")
        if mode == "personal":
            return None
        if mode != "platform":
            raise RuntimeError("Unsupported TOPIK_MODE")
        return cls(os.environ["TOPIK_PUBLIC_ORIGIN"], os.environ["TOPIK_ACCESS_URL"],
                   os.getenv("TOPIK_PREFIX", "/topik"))

    async def resolve(self, client, request):
        token = request.cookies.get("classbridge_session", "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", token):
            raise HTTPException(401, "请先登录")
        try:
            # Never pass the entire browser cookie jar, remote user IDs or proxy headers.
            response = await client.get(self.endpoint, headers={"Cookie": "classbridge_session=" + token})
            if response.status_code in (401, 403):
                raise HTTPException(response.status_code, "请登录或检查账户状态")
            response.raise_for_status()
            data = response.json()
            if data["version"] != 1 or type(data["member"]) is not bool:
                raise ValueError()
            return Principal(str(UUID(str(data["user_id"]))), data["member"])
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            raise HTTPException(503, "账号服务暂不可用，请稍后重试") from None
