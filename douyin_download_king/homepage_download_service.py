from __future__ import annotations

import asyncio
import threading
from pathlib import Path
from typing import Any, Callable

import aiohttp

from .comment_fetcher import CommentFetcher
from .douyin import DouyinService, load_netscape_cookies, resolve_douyin_output_dir
from .download_db import DownloadDatabase, DownloadRecord, encode_paths
from .errors import ProcessCancelled
from .homepage_fetcher import HomepageFetcher, HomepagePage
from .models import (
    DouyinDownloadRequest,
    HomepageDownloadRequest,
    HomepageAnalysisResult,
    HomepageProgress,
    HomepageResult,
    TaskProgress,
)
from .time_filter import TimeRange
from .utils import sanitize_filename


ProgressCallback = Callable[[HomepageProgress], None]
LogCallback = Callable[[str], None]


class HomepageAnalysisService:
    def __init__(self) -> None:
        self.service = DouyinService()

    def cancel(self) -> None:
        self.service.cancel()

    def run(
        self, request: HomepageDownloadRequest, on_log: LogCallback
    ) -> HomepageAnalysisResult:
        self.service.cancelled = False
        return asyncio.run(self._run(request, on_log))

    async def _run(
        self, request: HomepageDownloadRequest, on_log: LogCallback
    ) -> HomepageAnalysisResult:
        cookies = load_netscape_cookies(request.cookie_file)
        headers = self.service._headers(cookies)
        timeout = aiohttp.ClientTimeout(total=max(5, request.timeout))
        connector, request_proxy = self.service._proxy_options(request.proxy.url())
        async with aiohttp.ClientSession(
            headers=headers, timeout=timeout, connector=connector
        ) as session:
            fetcher = HomepageFetcher(
                self.service, session, cookies, request_proxy, on_log
            )
            on_log("正在验证主页并读取第一页作品")
            return await fetcher.analyze(request.source)


class HomepageDownloadService:
    def __init__(self, database_path: Path | None = None) -> None:
        self.database_path = database_path
        self.cancelled = False
        self._resume_event = threading.Event()
        self._resume_event.set()
        self._active_download: DouyinService | None = None

    def pause(self) -> None:
        self._resume_event.clear()

    def resume(self) -> None:
        self._resume_event.set()

    def cancel(self) -> None:
        self.cancelled = True
        self._resume_event.set()
        if self._active_download:
            self._active_download.cancel()

    def run(
        self,
        request: HomepageDownloadRequest,
        on_progress: ProgressCallback,
        on_log: LogCallback,
    ) -> HomepageResult:
        self.cancelled = False
        self._resume_event.set()
        return asyncio.run(self._run(request, on_progress, on_log))

    async def _run(
        self,
        request: HomepageDownloadRequest,
        on_progress: ProgressCallback,
        on_log: LogCallback,
    ) -> HomepageResult:
        if (
            request.download_mode == "time"
            and not request.start_time.strip()
            and not request.end_time.strip()
        ):
            raise ValueError("按时间范围下载时，请至少填写开始时间或结束时间")
        time_range = (
            TimeRange.from_text(request.start_time, request.end_time)
            if request.download_mode == "time"
            else TimeRange()
        )
        network_service = DouyinService()
        cookies = load_netscape_cookies(request.cookie_file)
        headers = network_service._headers(cookies)
        timeout = aiohttp.ClientTimeout(total=max(5, request.timeout))
        connector, request_proxy = network_service._proxy_options(request.proxy.url())
        counts = {
            "discovered": 0,
            "downloaded": 0,
            "skipped": 0,
            "time_skipped": 0,
            "failed": 0,
            "file_success": 0,
            "file_failed": 0,
        }
        output_files: list[Path] = []
        with DownloadDatabase(self.database_path) as database:
            async with aiohttp.ClientSession(
                headers=headers, timeout=timeout, connector=connector
            ) as session:
                fetcher = HomepageFetcher(
                    network_service, session, cookies, request_proxy, on_log
                )
                analysis = request.analysis or await fetcher.analyze(request.source)
                author_name = analysis.author_name.strip()
                author_dir_name = sanitize_filename(author_name or analysis.sec_uid, 80)
                author_dir = request.output_dir / author_dir_name
                author_dir.mkdir(parents=True, exist_ok=True)
                comment_fetcher = CommentFetcher(
                    network_service, session, cookies, request_proxy, on_log
                )
                on_log(f"开始处理主页：{author_name or analysis.sec_uid}")

                cursor = 0
                stop_paging = False
                cached_page: HomepagePage | None = HomepagePage(
                    items=analysis.first_page_items,
                    has_more=analysis.first_page_has_more,
                    max_cursor=analysis.first_page_cursor,
                )
                while not stop_paging:
                    await self._control_point()
                    try:
                        if cached_page is not None:
                            page = cached_page
                            cached_page = None
                        else:
                            page = await fetcher.get_page(analysis.sec_uid, cursor, 20)
                    except Exception as exc:
                        if counts["discovered"] or counts["downloaded"] or counts["failed"]:
                            on_log(f"[部分完成] 后续主页分页失败：{exc}")
                            return HomepageResult(
                                False,
                                f"已保留完成内容；后续主页分页失败：{exc}",
                                output_files=output_files,
                                error_category="部分完成",
                                **counts,
                            )
                        raise
                    if not page.items:
                        if page.login_required:
                            raise RuntimeError("主页接口要求登录，请更新 cookies.txt")
                        if cursor == 0 and analysis.aweme_count == 0:
                            return HomepageResult(
                                True,
                                "主页没有可下载作品",
                                output_files=output_files,
                                **counts,
                            )
                        if cursor == 0:
                            raise RuntimeError("主页接口未返回作品，可能触发风控或主页不可见")
                        on_log("[部分完成] 接口声明还有下一页，但后续页面未返回作品")
                        return HomepageResult(
                            False,
                            "已保留完成内容；接口声明还有下一页，但后续页面未返回作品",
                            output_files=output_files,
                            error_category="部分完成",
                            **counts,
                        )

                    page_times = [
                        int(item.get("create_time") or 0)
                        for item in page.items
                        if item.get("create_time")
                    ]
                    page_descending = all(
                        left >= right for left, right in zip(page_times, page_times[1:])
                    )
                    for item in page.items:
                        await self._control_point()
                        aweme_id = str(item.get("aweme_id") or "").strip()
                        if not aweme_id:
                            continue
                        counts["discovered"] += 1
                        current = str(item.get("desc") or aweme_id)
                        self._emit(on_progress, counts, "发现作品", current=current)
                        create_time = _as_int(item.get("create_time")) or None
                        decision = time_range.classify(create_time)
                        media_type = "image" if _is_gallery(item) else "video"
                        if decision != "include":
                            counts["time_skipped"] += 1
                            existing = database.get(aweme_id)
                            if not (
                                existing
                                and existing.status == "downloaded"
                                and database.files_exist(existing)
                            ):
                                database.upsert(
                                    _record(
                                        item,
                                        analysis.sec_uid,
                                        author_name,
                                        analysis.resolved_url,
                                        media_type,
                                        "skipped",
                                        error_message=decision,
                                    )
                                )
                            self._emit(on_progress, counts, "时间过滤", current=current)
                            if decision == "skip_too_old" and page_descending:
                                stop_paging = True
                            continue

                        should_download, reason = database.should_download(
                            aweme_id, retry_failed=True
                        )
                        if not should_download:
                            counts["skipped"] += 1
                            self._emit(on_progress, counts, "跳过已处理", current=current)
                            continue

                        media = network_service._media_from_detail(
                            _item_url(aweme_id, item), item
                        )
                        if not media.author:
                            media.author = author_name
                        if not media.sec_uid:
                            media.sec_uid = analysis.sec_uid
                        item_request = DouyinDownloadRequest(
                            url=media.webpage_url,
                            output_dir=author_dir,
                            quality=request.quality,
                            filename_template=request.filename_template,
                            cookie_file=request.cookie_file,
                            proxy=request.proxy,
                            timeout=request.timeout,
                            download_thumbnail=request.download_thumbnail,
                            source_type="homepage",
                            media=media,
                        )
                        downloader = DouyinService()
                        self._active_download = downloader
                        try:
                            files = await downloader._download(
                                item_request,
                                lambda progress: self._asset_progress(
                                    on_progress, counts, current, progress
                                ),
                                on_log,
                            )
                            media_files = list(files)
                            counts["file_success"] += max(
                                downloader.file_success_count, len(media_files)
                            )
                            counts["file_failed"] += downloader.file_failure_count
                            comment_warning = ""
                            if request.collect_comments:
                                try:
                                    comment_path = await comment_fetcher.collect_and_save(
                                        aweme_id,
                                        resolve_douyin_output_dir(
                                            item_request, media.author, media
                                        ),
                                        include_replies=request.include_comment_replies,
                                        max_comments=request.max_comments,
                                    )
                                    files.append(comment_path)
                                    counts["file_success"] += 1
                                except ProcessCancelled:
                                    raise
                                except Exception as exc:
                                    comment_warning = f"评论采集失败：{exc}"
                                    counts["file_failed"] += 1
                                    on_log(f"[警告] {aweme_id} {comment_warning}")
                            output_files.extend(files)
                            database.upsert(
                                _record(
                                    item,
                                    analysis.sec_uid,
                                    author_name,
                                    analysis.resolved_url,
                                    media_type,
                                    "downloaded",
                                    file_path=encode_paths(media_files),
                                    error_message=comment_warning,
                                )
                            )
                            counts["downloaded"] += 1
                            self._emit(on_progress, counts, "作品完成", current=current)
                        except ProcessCancelled:
                            raise
                        except Exception as exc:
                            counts["failed"] += 1
                            counts["file_failed"] += max(
                                1, downloader.file_failure_count
                            )
                            database.upsert(
                                _record(
                                    item,
                                    analysis.sec_uid,
                                    author_name,
                                    analysis.resolved_url,
                                    media_type,
                                    "failed",
                                    error_message=str(exc),
                                )
                            )
                            on_log(f"[失败] {aweme_id}: {exc}")
                            self._emit(on_progress, counts, "作品失败", current=current)
                        finally:
                            self._active_download = None

                    if stop_paging or not page.has_more:
                        break
                    if page.max_cursor == cursor:
                        on_log("主页分页游标未推进，停止翻页以避免死循环")
                        break
                    cursor = page.max_cursor

        return HomepageResult(
            True,
            "主页批量下载完成",
            output_files=output_files,
            **counts,
        )

    async def _control_point(self) -> None:
        if self.cancelled:
            raise ProcessCancelled("任务已取消")
        if not self._resume_event.is_set():
            await asyncio.to_thread(self._resume_event.wait)
        if self.cancelled:
            raise ProcessCancelled("任务已取消")

    @staticmethod
    def _emit(
        callback: ProgressCallback,
        counts: dict[str, int],
        stage: str,
        *,
        current: str = "",
        total_percent: float | None = None,
        stage_percent: float | None = None,
        stage_indeterminate: bool = False,
        message: str = "",
    ) -> None:
        callback(
            HomepageProgress(
                stage=stage,
                current_item=current,
                total_percent=total_percent,
                stage_percent=stage_percent,
                stage_indeterminate=stage_indeterminate,
                message=message,
                **counts,
            )
        )

    def _asset_progress(
        self,
        callback: ProgressCallback,
        counts: dict[str, int],
        current: str,
        progress: TaskProgress,
    ) -> None:
        self._emit(
            callback,
            counts,
            progress.stage,
            current=current,
            total_percent=progress.total_percent,
            stage_percent=progress.stage_percent,
            stage_indeterminate=progress.stage_indeterminate,
            message=progress.current_item or progress.message,
        )


def _record(
    item: dict[str, Any],
    sec_uid: str,
    author_name: str,
    url: str,
    media_type: str,
    status: str,
    *,
    file_path: str = "",
    error_message: str = "",
) -> DownloadRecord:
    return DownloadRecord(
        aweme_id=str(item.get("aweme_id") or ""),
        sec_uid=sec_uid,
        author_name=author_name,
        desc=str(item.get("desc") or ""),
        create_time=_as_int(item.get("create_time")) or None,
        media_type=media_type,
        source_type="homepage",
        status=status,  # type: ignore[arg-type]
        file_path=file_path,
        url=url,
        error_message=error_message,
    )


def _item_url(aweme_id: str, item: dict[str, Any]) -> str:
    kind = "note" if _is_gallery(item) else "video"
    return f"https://www.douyin.com/{kind}/{aweme_id}"


def _is_gallery(item: dict[str, Any]) -> bool:
    return bool(item.get("image_post_info") or item.get("images") or item.get("image_list"))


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
