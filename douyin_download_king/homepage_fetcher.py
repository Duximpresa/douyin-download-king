from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import urlparse

import aiohttp

from .douyin import DouyinService
from .errors import ProcessCancelled
from .models import HomepageAnalysisResult
from .platforms import extract_douyin_url


LogCallback = Callable[[str], None]
_SEC_UID_RE = re.compile(r"^[A-Za-z0-9_-]{8,}$")
_USER_PATH_RE = re.compile(r"/user/([A-Za-z0-9_-]+)")
_SHORT_HOSTS = {"v.douyin.com", "v.iesdouyin.com", "iesdouyin.com"}
_RECOMMENDED_COOKIES = {"ttwid", "odin_tt", "passport_csrf_token"}


@dataclass(slots=True, frozen=True)
class HomepageIdentity:
    sec_uid: str
    url: str


@dataclass(slots=True)
class HomepagePage:
    items: list[dict[str, Any]]
    has_more: bool
    max_cursor: int
    status_code: int = 0
    login_required: bool = False


class HomepageFetcher:
    def __init__(
        self,
        service: DouyinService,
        session: aiohttp.ClientSession,
        cookies: dict[str, str],
        proxy: str | None,
        on_log: LogCallback,
    ) -> None:
        self.service = service
        self.session = session
        self.cookies = cookies
        self.proxy = proxy
        self.on_log = on_log

    async def resolve(self, source: str) -> HomepageIdentity:
        text = (source or "").strip()
        if _SEC_UID_RE.fullmatch(text) and "/" not in text:
            return HomepageIdentity(text, f"{self.service.BASE_URL}/user/{text}")

        url = extract_douyin_url(text)
        if not url:
            raise ValueError("请输入抖音用户主页链接、包含主页链接的分享文本或 sec_uid")
        host = (urlparse(url).hostname or "").lower()
        if host in _SHORT_HOSTS:
            self.on_log("正在解析主页短链接")
            async with self.session.get(
                url, allow_redirects=True, proxy=self.proxy
            ) as response:
                if response.status >= 400:
                    raise RuntimeError(f"主页短链接解析失败：HTTP {response.status}")
                url = str(response.url)
        match = _USER_PATH_RE.search(urlparse(url).path)
        if not match:
            raise ValueError("链接不是有效的抖音用户主页")
        return HomepageIdentity(match.group(1), url)

    async def get_profile(self, sec_uid: str) -> dict[str, Any]:
        params = self.service._default_query(self.cookies, "6383")
        params["sec_user_id"] = sec_uid
        data = await self._request_json("/aweme/v1/web/user/profile/other/", params)
        user = data.get("user")
        if not isinstance(user, dict):
            raise RuntimeError("无法获取主页作者信息，Cookie 可能失效或主页不可见")
        return user

    async def analyze(self, source: str) -> HomepageAnalysisResult:
        identity = await self.resolve(source)
        profile = await self.get_profile(identity.sec_uid)
        first_page = await self.get_page(identity.sec_uid, 0, 20)
        aweme_count = _optional_int(profile.get("aweme_count"))
        if not first_page.items and aweme_count != 0:
            if first_page.login_required:
                raise RuntimeError("主页接口要求登录，请更新 cookies.txt 后重新分析")
            raise RuntimeError(
                "主页作者信息可读取，但作品列表为空，Cookie 可能已过期、"
                "主页作品不可见或接口触发风控"
            )
        return HomepageAnalysisResult(
            source=source,
            resolved_url=identity.url,
            sec_uid=str(profile.get("sec_uid") or identity.sec_uid),
            author_name=str(profile.get("nickname") or ""),
            author_id=str(profile.get("uid") or ""),
            aweme_count=aweme_count,
            first_page_items=first_page.items,
            first_page_has_more=first_page.has_more,
            first_page_cursor=first_page.max_cursor,
        )

    async def get_page(
        self, sec_uid: str, max_cursor: int = 0, count: int = 20
    ) -> HomepagePage:
        params = self.service._default_query(self.cookies, "6383")
        params.update(
            {
                "sec_user_id": sec_uid,
                "max_cursor": str(max_cursor),
                "count": str(count),
                "locate_query": "false",
                "show_live_replay_strategy": "1",
                "need_time_list": "1",
                "time_list_query": "0",
                "whale_cut_token": "",
                "cut_version": "1",
                "publish_video_strategy_type": "2",
                "from_user_page": "1",
            }
        )
        data = await self._request_json("/aweme/v1/web/aweme/post/", params)
        raw_items = data.get("aweme_list")
        items = [item for item in raw_items or [] if isinstance(item, dict)]
        login_module = data.get("not_login_module")
        login_required = bool(
            isinstance(login_module, dict) and login_module.get("guide_login_tip_exist")
        )
        return HomepagePage(
            items=items,
            has_more=_as_bool(data.get("has_more")),
            max_cursor=_as_int(data.get("max_cursor")),
            status_code=_as_int(data.get("status_code")),
            login_required=login_required,
        )

    async def _request_json(
        self, path: str, params: dict[str, str], max_retries: int = 3
    ) -> dict[str, Any]:
        last_error = ""
        empty_200 = False
        for attempt, delay in enumerate((1, 2, 5), start=1):
            if self.service.cancelled:
                raise ProcessCancelled("任务已取消")
            url, user_agent = self.service._signed_url(path, params)
            try:
                async with self.session.get(
                    url, headers={"User-Agent": user_agent}, proxy=self.proxy
                ) as response:
                    body = await response.read()
                    if response.status == 200 and body:
                        try:
                            data = json.loads(body.decode("utf-8"))
                        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                            raise RuntimeError(
                                f"主页接口返回了无法解析的 JSON：{exc}"
                            ) from exc
                        if isinstance(data, dict):
                            return data
                        raise RuntimeError("主页接口返回的 JSON 结构无效")
                    if response.status == 200:
                        empty_200 = True
                        last_error = "HTTP 200 空响应"
                    else:
                        last_error = f"HTTP {response.status}"
            except RuntimeError:
                raise
            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                last_error = str(exc)
            if attempt < max_retries:
                self.on_log(f"主页接口请求失败，第 {attempt} 次重试")
                await asyncio.sleep(delay)
        if empty_200:
            if not self.cookies:
                raise RuntimeError(
                    "抖音主页接口返回 HTTP 200 空响应，匿名访问已被风控。"
                    "请在“工具 → 设置 → 抖音 Cookie”中导入有效的 Netscape cookies.txt，"
                    "然后重新分析主页。"
                )
            missing = sorted(_RECOMMENDED_COOKIES - self.cookies.keys())
            suffix = f"；当前 Cookie 缺少：{', '.join(missing)}" if missing else ""
            raise RuntimeError(
                "抖音主页接口返回 HTTP 200 空响应，Cookie 可能已过期或触发风控"
                f"{suffix}。请更新 cookies.txt 后重新分析主页。"
            )
        raise RuntimeError(f"抖音主页接口请求失败：{last_error or '接口未返回数据'}")


def _as_bool(value: Any) -> bool:
    try:
        return bool(int(value))
    except (TypeError, ValueError):
        return bool(value)


def _as_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _optional_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None
