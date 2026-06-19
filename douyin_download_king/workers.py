from __future__ import annotations

from PySide6.QtCore import QObject, Signal, Slot

from .douyin import DouyinService
from .errors import ProcessCancelled, categorize_error
from .models import DouyinDownloadRequest, TaskProgress, TaskResult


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
            files = self.service.download(self.request, self._progress, self.log.emit)
            self.completed.emit(TaskResult(True, "下载完成", files))
        except ProcessCancelled:
            self.completed.emit(TaskResult(False, "任务已取消", error_category="已取消"))
        except Exception as exc:
            text = str(exc)
            self.completed.emit(TaskResult(False, text, error_category=categorize_error(text)))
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
