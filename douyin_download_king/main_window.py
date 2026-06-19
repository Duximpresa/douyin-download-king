from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, QThread, Qt, QUrl, Signal
from PySide6.QtGui import QAction, QCloseEvent, QDesktopServices, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .config import AppSettings, SettingsStore
from .models import DouyinDownloadRequest, DouyinMediaInfo, TaskProgress, TaskResult
from .settings_dialog import SettingsDialog
from .utils import render_filename_template
from .workers import AnalyzeWorker, DownloadWorker


class MainWindow(QMainWindow):
    cancel_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.store = SettingsStore()
        self.settings = self.store.load()
        self.media: DouyinMediaInfo | None = None
        self.thread: QThread | None = None
        self.worker = None
        self.analysis_running = False
        self.network = QNetworkAccessManager(self)
        self.setWindowTitle(f"Douyin Download King {__version__}")
        self.resize(1100, 760)
        self.setMinimumSize(900, 640)
        self._build_menu()
        self._build_ui()
        self._apply_settings()

    def _build_menu(self) -> None:
        settings_action = QAction("设置", self)
        settings_action.triggered.connect(self._open_settings)
        self.menuBar().addMenu("工具").addAction(settings_action)

    def _build_ui(self) -> None:
        content = QWidget()
        root = QVBoxLayout(content)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(7)

        url_row = QGridLayout()
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("粘贴抖音视频、图集链接或包含链接的分享文本")
        self.analyze_button = QPushButton("分析作品")
        self.analyze_button.clicked.connect(self._analyze)
        self.stop_analysis_button = QPushButton("停止分析")
        self.stop_analysis_button.setProperty("danger", True)
        self.stop_analysis_button.setVisible(False)
        self.stop_analysis_button.clicked.connect(self.cancel)
        url_row.addWidget(QLabel("作品链接"), 0, 0)
        url_row.addWidget(self.url_edit, 0, 1)
        url_row.addWidget(self.analyze_button, 0, 2)
        url_row.addWidget(self.stop_analysis_button, 0, 3)
        url_row.setColumnStretch(1, 1)
        root.addLayout(url_row)

        options = QGridLayout()
        self.quality_combo = QComboBox()
        for label, value in (
            ("最高画质", "highest"),
            ("1080p", "1080p"),
            ("720p", "720p"),
            ("540p", "540p"),
            ("最低画质", "lowest"),
        ):
            self.quality_combo.addItem(label, value)
        self.path_edit = QLineEdit()
        browse = QPushButton("选择...")
        browse.clicked.connect(self._browse_output)
        self.classify_author = QCheckBox("按作者昵称分类")
        options.addWidget(QLabel("画质"), 0, 0)
        options.addWidget(self.quality_combo, 0, 1)
        options.addWidget(QLabel("保存到"), 0, 2)
        options.addWidget(self.path_edit, 0, 3)
        options.addWidget(browse, 0, 4)
        options.addWidget(self.classify_author, 0, 5)
        options.setColumnStretch(3, 1)
        root.addLayout(options)

        info_group = QGroupBox("作品信息")
        info_layout = QHBoxLayout(info_group)
        self.thumbnail = QLabel("等待分析")
        self.thumbnail.setFixedSize(170, 170)
        self.thumbnail.setAlignment(Qt.AlignCenter)
        self.thumbnail.setStyleSheet("background:#20242b;border-radius:6px;color:#9aa4b2")
        details = QVBoxLayout()
        self.title_label = QLabel("尚未分析作品")
        self.title_label.setWordWrap(True)
        self.meta_label = QLabel("自研引擎将直接解析抖音作品，并优先选择无水印完整音视频流。")
        self.meta_label.setWordWrap(True)
        details.addWidget(self.title_label)
        details.addWidget(self.meta_label)
        details.addStretch()
        info_layout.addWidget(self.thumbnail)
        info_layout.addLayout(details, 1)
        root.addWidget(info_group)

        download_group = QGroupBox("下载选项")
        download_layout = QGridLayout(download_group)
        self.filename_template = QLineEdit("{title} [{id}]")
        self.filename_template.textChanged.connect(self._update_preview)
        self.download_thumbnail = QCheckBox("同时下载封面")
        self.preview_label = QLabel()
        self.preview_label.setWordWrap(True)
        download_layout.addWidget(QLabel("命名模板"), 0, 0)
        download_layout.addWidget(self.filename_template, 0, 1, 1, 8)
        fields = (
            ("标题", "{title}"),
            ("ID", "{id}"),
            ("作者", "{author}"),
            ("发布日期", "{upload_date}"),
            ("下载日期", "{download_date}"),
            ("类型", "{type}"),
            ("序号", "{index}"),
            ("资源", "{asset}"),
        )
        for index, (label, token) in enumerate(fields):
            button = QPushButton(label)
            button.setProperty("secondary", True)
            button.clicked.connect(
                lambda _checked=False, value=token: self.filename_template.insert(value)
            )
            download_layout.addWidget(button, 1, index + 1)
        download_layout.addWidget(self.download_thumbnail, 2, 1, 1, 8)
        download_layout.addWidget(QLabel("文件预览"), 3, 0)
        download_layout.addWidget(self.preview_label, 3, 1, 1, 8)
        root.addWidget(download_group)

        controls = QGridLayout()
        self.download_button = QPushButton("开始下载")
        self.download_button.setEnabled(False)
        self.download_button.clicked.connect(self._download)
        self.cancel_button = QPushButton("取消任务")
        self.cancel_button.setProperty("danger", True)
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self.cancel)
        open_folder = QPushButton("打开保存目录")
        open_folder.setProperty("secondary", True)
        open_folder.clicked.connect(self._open_output)
        self.total_progress = QProgressBar()
        self.total_progress.setFormat("总进度 %p%")
        self.stage_progress = QProgressBar()
        self.stage_progress.setFormat("当前资源 %p%")
        controls.addWidget(self.download_button, 0, 0)
        controls.addWidget(self.cancel_button, 0, 1)
        controls.addWidget(open_folder, 0, 2)
        controls.addWidget(self.total_progress, 0, 3)
        controls.addWidget(self.stage_progress, 0, 4)
        controls.setColumnStretch(3, 1)
        controls.setColumnStretch(4, 1)
        root.addLayout(controls)
        self.progress_label = QLabel("就绪")
        root.addWidget(self.progress_label)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(2000)
        self.log.setPlaceholderText("分析、重试与下载日志会显示在这里")
        root.addWidget(self.log, 1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        self.setCentralWidget(scroll)

    def _apply_settings(self) -> None:
        self.path_edit.setText(str(self.settings.resolved_save_path))
        self.classify_author.setChecked(self.settings.classify_by_author)
        self.filename_template.setText(self.settings.filename_template)
        self.download_thumbnail.setChecked(self.settings.download_thumbnail)
        index = self.quality_combo.findData(self.settings.quality)
        self.quality_combo.setCurrentIndex(max(0, index))
        self._update_preview()

    def _request(self) -> DouyinDownloadRequest:
        url = self.url_edit.text().strip()
        if not url:
            raise ValueError("请先粘贴抖音作品链接或分享文本")
        output = self.path_edit.text().strip()
        if not output:
            raise ValueError("请选择保存目录")
        template = self.filename_template.text().strip() or "{title} [{id}]"
        render_filename_template(template, self._template_values(1, "视频"))
        return DouyinDownloadRequest(
            url=url,
            output_dir=Path(output).expanduser(),
            quality=self.quality_combo.currentData(),
            filename_template=template,
            classify_by_author=self.classify_author.isChecked(),
            cookie_file=self.settings.cookie_file,
            proxy=self.settings.proxy,
            timeout=self.settings.timeout,
            download_thumbnail=self.download_thumbnail.isChecked(),
            media=self.media,
        )

    def _analyze(self) -> None:
        if self.thread:
            return
        try:
            request = self._request()
        except ValueError as exc:
            QMessageBox.warning(self, "无法分析", str(exc))
            return
        self.media = None
        self.analysis_running = True
        self.download_button.setEnabled(False)
        self._set_busy(True, "正在分析抖音作品...")
        self.total_progress.setRange(0, 0)
        self.stage_progress.setRange(0, 0)
        worker = AnalyzeWorker(request)
        worker.completed.connect(self._analysis_complete)
        worker.failed.connect(self._analysis_failed)
        self._start_worker(worker)

    def _download(self) -> None:
        if self.thread:
            return
        try:
            request = self._request()
        except ValueError as exc:
            QMessageBox.warning(self, "无法下载", str(exc))
            return
        self.analysis_running = False
        self._save_settings()
        self._set_busy(True, "正在启动下载...")
        worker = DownloadWorker(request)
        worker.progress.connect(self._update_progress)
        worker.completed.connect(self._download_complete)
        self._start_worker(worker)

    def _start_worker(self, worker) -> None:
        thread = QThread(self)
        self.thread = thread
        self.worker = worker
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        self.cancel_requested.connect(worker.cancel, Qt.DirectConnection)
        worker.log.connect(self._append_log)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._thread_finished)
        thread.start()

    def _analysis_complete(self, media: DouyinMediaInfo) -> None:
        self._reset_progress()
        self.media = media
        self.title_label.setText(media.title)
        duration = int(media.duration or 0)
        if media.media_type == "gallery":
            images = sum(item.kind == "image" for item in media.gallery_assets)
            live = sum(item.kind == "live_photo" for item in media.gallery_assets)
            detail = f"图集：{images} 张图片"
            if live:
                detail += f"，{live} 个实况片段"
            self.quality_combo.setEnabled(False)
        else:
            detail = f"视频：发现 {len(media.video_assets)} 个候选资源"
            self.quality_combo.setEnabled(True)
        self.meta_label.setText(
            f"作者：{media.author or '未知'}    类型：{'图集' if media.media_type == 'gallery' else '视频'}"
            f"    时长：{duration // 60:02d}:{duration % 60:02d}    ID：{media.media_id}\n{detail}"
        )
        self.download_button.setEnabled(True)
        self.progress_label.setText("分析完成")
        self._update_preview()
        if media.thumbnail:
            reply = self.network.get(QNetworkRequest(QUrl(media.thumbnail)))
            reply.finished.connect(lambda: self._thumbnail_ready(reply))

    def _analysis_failed(self, category: str, message: str) -> None:
        self._reset_progress()
        self.progress_label.setText(f"{category}：{message}")
        self._append_log(f"[{category}] {message}")
        if category != "已取消":
            QMessageBox.critical(self, f"分析失败：{category}", message)

    def _download_complete(self, result: TaskResult) -> None:
        if result.success:
            self.total_progress.setValue(100)
            self.stage_progress.setValue(100)
            listing = "\n".join(str(path) for path in result.output_files)
            self.progress_label.setText(f"完成：共保存 {len(result.output_files)} 个文件")
            self._append_log(f"输出文件：\n{listing}")
            QMessageBox.information(self, "下载完成", listing)
        elif result.error_category == "已取消":
            self.progress_label.setText("任务已取消")
        else:
            self.progress_label.setText(f"{result.error_category}：{result.message}")
            QMessageBox.critical(self, f"下载失败：{result.error_category}", result.message)

    def _update_progress(self, progress: TaskProgress) -> None:
        if progress.total_percent is not None:
            self.total_progress.setValue(int(max(0, min(100, progress.total_percent))))
        if progress.stage_indeterminate:
            self.stage_progress.setRange(0, 0)
        else:
            if self.stage_progress.maximum() == 0:
                self.stage_progress.setRange(0, 100)
            if progress.stage_percent is not None:
                self.stage_progress.setValue(int(max(0, min(100, progress.stage_percent))))
        self.progress_label.setText(
            f"{progress.stage} {progress.current_item or progress.message}".strip()
        )

    def _thumbnail_ready(self, reply: QNetworkReply) -> None:
        data: QByteArray = reply.readAll()
        pixmap = QPixmap()
        if pixmap.loadFromData(data):
            self.thumbnail.setPixmap(
                pixmap.scaled(self.thumbnail.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )
        reply.deleteLater()

    def _template_values(self, index: int, asset: str) -> dict[str, str]:
        author = self.media.author if self.media else "作者"
        return {
            "title": self.media.title if self.media else "抖音作品",
            "id": self.media.media_id if self.media else "作品ID",
            "channel": author,
            "author": author,
            "platform": "Douyin",
            "upload_date": self.media.upload_date if self.media else "20260101",
            "type": "图集" if self.media and self.media.media_type == "gallery" else "视频",
            "index": f"{index:02d}",
            "asset": asset,
        }

    def _update_preview(self) -> None:
        try:
            template = self.filename_template.text().strip() or "{title} [{id}]"
            gallery = bool(self.media and self.media.media_type == "gallery")
            stem = render_filename_template(
                template, self._template_values(1, "图片" if gallery else "视频")
            )
            suffix = ("" if "{index}" in template else "_01") + ".jpg" if gallery else ".mp4"
            self.preview_label.setText(f"{stem}{suffix}")
            self.preview_label.setStyleSheet("color:#475569")
        except ValueError as exc:
            self.preview_label.setText(str(exc))
            self.preview_label.setStyleSheet("color:#dc2626")

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self.settings, self)
        if dialog.exec():
            dialog.apply(self.settings)
            self.store.save(self.settings)

    def _browse_output(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择保存目录", self.path_edit.text())
        if path:
            self.path_edit.setText(path)

    def _open_output(self) -> None:
        path = Path(self.path_edit.text()).expanduser()
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _save_settings(self) -> None:
        self.settings.save_path = self.path_edit.text().strip()
        self.settings.classify_by_author = self.classify_author.isChecked()
        self.settings.quality = self.quality_combo.currentData()
        self.settings.filename_template = self.filename_template.text().strip() or "{title} [{id}]"
        self.settings.download_thumbnail = self.download_thumbnail.isChecked()
        self.store.save(self.settings)

    def _append_log(self, text: str) -> None:
        if text:
            self.log.appendPlainText(text)

    def _set_busy(self, busy: bool, message: str) -> None:
        self.analyze_button.setEnabled(not busy)
        self.download_button.setEnabled(not busy and self.media is not None)
        self.cancel_button.setEnabled(busy)
        self.stop_analysis_button.setVisible(busy and self.analysis_running)
        self.progress_label.setText(message)

    def _reset_progress(self) -> None:
        self.total_progress.setRange(0, 100)
        self.total_progress.setValue(0)
        self.stage_progress.setRange(0, 100)
        self.stage_progress.setValue(0)

    def _thread_finished(self) -> None:
        self.thread = None
        self.worker = None
        self.analysis_running = False
        self._set_busy(False, self.progress_label.text())

    def cancel(self) -> None:
        if self.worker:
            self.cancel_button.setEnabled(False)
            self.stop_analysis_button.setEnabled(False)
            self.progress_label.setText("正在取消...")
            self.cancel_requested.emit()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.thread:
            answer = QMessageBox.question(self, "任务正在运行", "是否取消任务并退出？")
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            self.cancel_requested.emit()
            self.thread.quit()
            self.thread.wait(3000)
        self._save_settings()
        super().closeEvent(event)
