from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any, Callable

import aiohttp
import aiofiles

from .douyin import DouyinService
from .errors import ProcessCancelled
from .models import DouyinDownloadRequest


LogCallback = Callable[[str], None]


class CommentFetcher:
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

    async def collect_and_save(
        self,
        aweme_id: str,
        output_dir: Path,
        *,
        include_replies: bool = False,
        max_comments: int = 500,
    ) -> Path:
        comments = await self.collect(
            aweme_id,
            include_replies=include_replies,
            max_comments=max_comments,
        )
        payload = {
            "aweme_id": aweme_id,
            "count": len(comments),
            "include_replies": include_replies,
            "comments": comments,
        }
        output_dir.mkdir(parents=True, exist_ok=True)
        target = output_dir / f"{aweme_id}_comments.json"
        temp = target.with_suffix(target.suffix + ".tmp")
        temp.unlink(missing_ok=True)
        try:
            async with aiofiles.open(temp, "w", encoding="utf-8") as handle:
                await handle.write(json.dumps(payload, ensure_ascii=False, indent=2))
            os.replace(temp, target)
        except Exception:
            temp.unlink(missing_ok=True)
            raise
        return target

    async def collect(
        self,
        aweme_id: str,
        *,
        include_replies: bool = False,
        max_comments: int = 500,
    ) -> list[dict[str, Any]]:
        comments: list[dict[str, Any]] = []
        seen: set[str] = set()
        cursor = 0
        while True:
            data = await self._comment_page(aweme_id, cursor)
            raw_comments = data.get("comments")
            page_items = [item for item in raw_comments or [] if isinstance(item, dict)]
            if not page_items:
                break
            for raw in page_items:
                comment_id = str(raw.get("cid") or raw.get("comment_id") or "")
                if comment_id and comment_id in seen:
                    continue
                if comment_id:
                    seen.add(comment_id)
                normalized = self._normalize(raw)
                if include_replies and normalized["reply_comment_total"] > 0 and comment_id:
                    normalized["replies"] = await self._collect_replies(aweme_id, comment_id)
                comments.append(normalized)
                if max_comments > 0 and len(comments) >= max_comments:
                    return comments[:max_comments]
            if not _as_bool(data.get("has_more")):
                break
            next_cursor = _as_int(data.get("cursor") or data.get("max_cursor"))
            if next_cursor == cursor:
                self.on_log(f"评论游标未推进，停止采集：{aweme_id}")
                break
            cursor = next_cursor
        return comments

    async def _collect_replies(
        self, aweme_id: str, comment_id: str
    ) -> list[dict[str, Any]]:
        replies: list[dict[str, Any]] = []
        seen: set[str] = set()
        cursor = 0
        while True:
            params = self.service._default_query(self.cookies, "6383")
            params.update(
                {
                    "item_id": aweme_id,
                    "comment_id": comment_id,
                    "cursor": str(cursor),
                    "count": "20",
                }
            )
            data = await self._request_json("/aweme/v1/web/comment/list/reply/", params)
            raw_items = data.get("comments")
            items = [item for item in raw_items or [] if isinstance(item, dict)]
            for raw in items:
                reply_id = str(raw.get("cid") or raw.get("comment_id") or "")
                if reply_id and reply_id in seen:
                    continue
                if reply_id:
                    seen.add(reply_id)
                replies.append(self._normalize(raw))
            if not items or not _as_bool(data.get("has_more")):
                break
            next_cursor = _as_int(data.get("cursor") or data.get("max_cursor"))
            if next_cursor == cursor:
                self.on_log(f"二级评论游标未推进，停止采集：{comment_id}")
                break
            cursor = next_cursor
        return replies

    async def _comment_page(self, aweme_id: str, cursor: int) -> dict[str, Any]:
        params = self.service._default_query(self.cookies, "6383")
        params.update(
            {
                "aweme_id": aweme_id,
                "cursor": str(cursor),
                "count": "20",
                "item_type": "0",
                "insert_ids": "",
                "whale_cut_token": "",
                "cut_version": "1",
                "rcFT": "",
            }
        )
        return await self._request_json("/aweme/v1/web/comment/list/", params)

    async def _request_json(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        last_error = ""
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
                        data = json.loads(body.decode("utf-8"))
                        if isinstance(data, dict):
                            return data
                    last_error = f"HTTP {response.status} 或空响应"
            except (aiohttp.ClientError, asyncio.TimeoutError, json.JSONDecodeError) as exc:
                last_error = str(exc)
            if attempt < 3:
                await asyncio.sleep(delay)
        raise RuntimeError(f"评论接口请求失败：{last_error or '接口未返回数据'}")

    @staticmethod
    def _normalize(raw: dict[str, Any]) -> dict[str, Any]:
        user = raw.get("user") if isinstance(raw.get("user"), dict) else {}
        return {
            "comment_id": str(raw.get("cid") or raw.get("comment_id") or ""),
            "user_id": str(user.get("uid") or ""),
            "sec_uid": str(user.get("sec_uid") or ""),
            "nickname": str(user.get("nickname") or ""),
            "text": str(raw.get("text") or ""),
            "digg_count": _as_int(raw.get("digg_count")),
            "create_time": _as_int(raw.get("create_time")),
            "reply_comment_total": _as_int(raw.get("reply_comment_total")),
            "replies": [],
        }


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


def collect_comments_for_request(
    request: DouyinDownloadRequest,
    output_dir: Path,
    on_log: LogCallback,
) -> Path:
    if request.media is None:
        raise ValueError("评论采集需要已解析的作品信息")

    async def run() -> Path:
        from .douyin import load_netscape_cookies

        service = DouyinService()
        cookies = load_netscape_cookies(request.cookie_file)
        headers = service._headers(cookies)
        timeout = aiohttp.ClientTimeout(total=max(5, request.timeout))
        connector, request_proxy = service._proxy_options(request.proxy.url())
        async with aiohttp.ClientSession(
            headers=headers, timeout=timeout, connector=connector
        ) as session:
            fetcher = CommentFetcher(service, session, cookies, request_proxy, on_log)
            return await fetcher.collect_and_save(
                request.media.media_id,
                output_dir,
                include_replies=request.include_comment_replies,
                max_comments=request.max_comments,
            )

    return asyncio.run(run())
