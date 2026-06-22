from __future__ import annotations

from PySide6.QtCore import QObject, Signal, Slot

from .comment_fetcher import collect_comments_for_request
from .douyin import DouyinService, resolve_douyin_output_dir
from .download_db import DownloadDatabase, DownloadRecord, decode_paths, encode_paths
from .errors import ProcessCancelled, categorize_error
from .homepage_download_service import HomepageAnalysisService, HomepageDownloadService
from .models import (
    DouyinDownloadRequest,
    HomepageDownloadRequest,
    HomepageResult,
    TaskProgress,
    TaskResult,
)


class AnalyzeWorker(QObject):
    log = Signal(str)
    completed = Signal(object)
    failed = Signal(str, str)
    finished = Signal()

    def __init__(self, request: DouyinDownloadRequest) -> None:
        super().__init__()
        self.request = request
        self.service = DouyinService()

    @Slot()
    def run(self) -> None:
        try:
            self.completed.emit(self.service.analyze(self.request, self.log.emit))
        except ProcessCancelled:
            self.failed.emit("已取消", "任务已取消")
        except Exception as exc:
            text = str(exc)
            self.failed.emit(categorize_error(text), text)
        finally:
            self.finished.emit()

    @Slot()
    def cancel(self) -> None:
        self.service.cancel()


class DownloadWorker(QObject):
    log = Signal(str)
    progress = Signal(object)
    completed = Signal(object)
    finished = Signal()

    def __init__(self, request: DouyinDownloadRequest) -> None:
        super().__init__()
        self.request = request
        self.service = DouyinService()
        self._last_total = 0.0

    @Slot()
    def run(self) -> None:
        try:
            if self.request.media:
                with DownloadDatabase() as database:
                    should_download, reason = database.should_download(
                        self.request.media.media_id, retry_failed=True
                    )
                    if not should_download:
                        record = database.get(self.request.media.media_id)
                        existing = decode_paths(record.file_path) if record else []
                        self.log.emit(
                            f"作品 {self.request.media.media_id} 已成功下载，SQLite 去重跳过"
                        )
                        self.completed.emit(TaskResult(True, "作品已下载，已跳过", existing))
                        return
            files = self.service.download(self.request, self._progress, self.log.emit)
            media_files = list(files)
            file_success = self.service.file_success_count
            file_failed = self.service.file_failure_count
            comment_warning = ""
            if self.request.collect_comments and self.request.media:
                try:
                    comments = collect_comments_for_request(
                        self.request,
                        resolve_douyin_output_dir(
                            self.request,
                            self.request.media.author,
                            self.request.media,
                        ),
                        self.log.emit,
                    )
                    files.append(comments)
                    file_success += 1
                except Exception as exc:
                    comment_warning = f"评论采集失败：{exc}"
                    file_failed += 1
                    self.log.emit(f"[警告] {comment_warning}")
            if self.request.media:
                with DownloadDatabase() as database:
                    database.upsert(
                        _download_record(
                            self.request,
                            "downloaded",
                            file_path=encode_paths(media_files),
                            error_message=comment_warning,
                        )
                    )
            self.completed.emit(
                TaskResult(
                    True,
                    "下载完成",
                    files,
                    work_success=1,
                    file_success=file_success,
                    file_failed=file_failed,
                )
            )
        except ProcessCancelled:
            self.completed.emit(
                TaskResult(False, "任务已取消", error_category="已取消")
            )
        except Exception as exc:
            text = str(exc)
            if self.request.media:
                with DownloadDatabase() as database:
                    database.upsert(_download_record(self.request, "failed", error_message=text))
            self.completed.emit(
                TaskResult(
                    False,
                    text,
                    error_category=categorize_error(text),
                    work_failed=1,
                    file_failed=max(1, self.service.file_failure_count),
                )
            )
        finally:
            self.finished.emit()

    def _progress(self, progress: TaskProgress) -> None:
        if progress.total_percent is not None:
            self._last_total = max(self._last_total, progress.total_percent)
            progress.total_percent = self._last_total
        self.progress.emit(progress)

    @Slot()
    def cancel(self) -> None:
        self.service.cancel()


class HomepageDownloadWorker(QObject):
    log = Signal(str)
    progress = Signal(object)
    completed = Signal(object)
    finished = Signal()

    def __init__(self, request: HomepageDownloadRequest) -> None:
        super().__init__()
        self.request = request
        self.service = HomepageDownloadService()

    @Slot()
    def run(self) -> None:
        try:
            self.completed.emit(
                self.service.run(self.request, self.progress.emit, self.log.emit)
            )
        except ProcessCancelled:
            self.completed.emit(
                HomepageResult(False, "任务已取消", error_category="已取消")
            )
        except Exception as exc:
            text = str(exc)
            self.completed.emit(
                HomepageResult(False, text, error_category=categorize_error(text))
            )
        finally:
            self.finished.emit()

    @Slot()
    def pause(self) -> None:
        self.service.pause()

    @Slot()
    def resume(self) -> None:
        self.service.resume()

    @Slot()
    def cancel(self) -> None:
        self.service.cancel()


class HomepageAnalyzeWorker(QObject):
    log = Signal(str)
    completed = Signal(object)
    failed = Signal(str, str)
    finished = Signal()

    def __init__(self, request: HomepageDownloadRequest) -> None:
        super().__init__()
        self.request = request
        self.service = HomepageAnalysisService()

    @Slot()
    def run(self) -> None:
        try:
            self.completed.emit(self.service.run(self.request, self.log.emit))
        except ProcessCancelled:
            self.failed.emit("已取消", "主页分析已取消")
        except Exception as exc:
            text = str(exc)
            self.failed.emit(categorize_error(text), text)
        finally:
            self.finished.emit()

    @Slot()
    def cancel(self) -> None:
        self.service.cancel()


def _download_record(
    request: DouyinDownloadRequest,
    status: str,
    *,
    file_path: str = "",
    error_message: str = "",
) -> DownloadRecord:
    media = request.media
    assert media is not None
    return DownloadRecord(
        aweme_id=media.media_id,
        sec_uid=media.sec_uid,
        author_name=media.author,
        desc=media.title,
        create_time=media.create_time,
        media_type="image" if media.media_type == "gallery" else "video",
        source_type=request.source_type,
        status=status,  # type: ignore[arg-type]
        file_path=file_path,
        url=media.webpage_url,
        error_message=error_message,
    )
