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
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .config import SettingsStore
from .models import (
    DouyinDownloadRequest,
    DouyinMediaInfo,
    HomepageAnalysisResult,
    HomepageDownloadRequest,
    HomepageProgress,
    HomepageResult,
    TaskProgress,
    TaskResult,
)
from .settings_dialog import SettingsDialog
from .time_filter import TimeRange
from .utils import render_filename_template
from .workers import (
    AnalyzeWorker,
    DownloadWorker,
    HomepageAnalyzeWorker,
    HomepageDownloadWorker,
)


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
        self.current_task = ""
        self.homepage_paused = False
        self.homepage_analysis: HomepageAnalysisResult | None = None
        self.network = QNetworkAccessManager(self)
        self.setWindowTitle(f"Douyin Download King {__version__}")
        self.resize(1120, 790)
        self.setMinimumSize(920, 650)
        self._build_menu()
        self._build_ui()
        self._apply_settings()

    def _build_menu(self) -> None:
        settings_action = QAction("设置", self)
        settings_action.triggered.connect(self._open_settings)
        self.menuBar().addMenu("工具").addAction(settings_action)

    def _build_ui(self) -> None:
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_single_tab(), "单作品下载")
        self.tabs.addTab(self._build_homepage_tab(), "主页批量下载")
        self.setCentralWidget(self.tabs)

    def _build_single_tab(self) -> QWidget:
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
        self.quality_combo = self._quality_combo()
        self.path_edit = QLineEdit()
        browse = QPushButton("选择...")
        browse.clicked.connect(lambda: self._browse_output(self.path_edit))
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
        self.thumbnail.setStyleSheet(
            "background:#20242b;border-radius:6px;color:#9aa4b2"
        )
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
        self.collect_comments = QCheckBox("采集评论")
        self.include_comment_replies = QCheckBox("采集二级回复")
        self.max_comments = self._comment_limit_spin()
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
        download_layout.addWidget(self.download_thumbnail, 2, 1)
        download_layout.addWidget(self.collect_comments, 2, 2)
        download_layout.addWidget(self.include_comment_replies, 2, 3)
        download_layout.addWidget(QLabel("最多一级评论"), 2, 4)
        download_layout.addWidget(self.max_comments, 2, 5)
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
        open_folder.clicked.connect(lambda: self._open_output(self.path_edit))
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
        return scroll

    def _build_homepage_tab(self) -> QWidget:
        content = QWidget()
        root = QVBoxLayout(content)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(8)

        source_row = QGridLayout()
        self.homepage_source = QLineEdit()
        self.homepage_source.setPlaceholderText(
            "输入用户主页链接、包含主页链接的分享文本或 sec_uid"
        )
        self.homepage_source.textChanged.connect(self._invalidate_homepage_analysis)
        self.homepage_analyze_button = QPushButton("分析主页")
        self.homepage_analyze_button.clicked.connect(self._analyze_homepage)
        self.homepage_stop_analysis_button = QPushButton("停止分析")
        self.homepage_stop_analysis_button.setProperty("danger", True)
        self.homepage_stop_analysis_button.setVisible(False)
        self.homepage_stop_analysis_button.clicked.connect(self.cancel)
        source_row.addWidget(QLabel("用户主页"), 0, 0)
        source_row.addWidget(self.homepage_source, 0, 1)
        source_row.addWidget(self.homepage_analyze_button, 0, 2)
        source_row.addWidget(self.homepage_stop_analysis_button, 0, 3)
        source_row.setColumnStretch(1, 1)
        root.addLayout(source_row)

        analysis_group = QGroupBox("主页信息")
        analysis_layout = QGridLayout(analysis_group)
        self.homepage_author_label = QLabel("尚未分析")
        self.homepage_identity_label = QLabel("-")
        self.homepage_count_label = QLabel("-")
        self.homepage_first_page_label = QLabel("-")
        analysis_layout.addWidget(QLabel("作者"), 0, 0)
        analysis_layout.addWidget(self.homepage_author_label, 0, 1)
        analysis_layout.addWidget(QLabel("sec_uid"), 0, 2)
        analysis_layout.addWidget(self.homepage_identity_label, 0, 3)
        analysis_layout.addWidget(QLabel("主页作品数"), 1, 0)
        analysis_layout.addWidget(self.homepage_count_label, 1, 1)
        analysis_layout.addWidget(QLabel("第一页发现"), 1, 2)
        analysis_layout.addWidget(self.homepage_first_page_label, 1, 3)
        analysis_layout.setColumnStretch(3, 1)
        root.addWidget(analysis_group)

        basic_group = QGroupBox("下载设置")
        basic = QGridLayout(basic_group)
        self.homepage_quality = self._quality_combo()
        self.homepage_path_edit = QLineEdit()
        homepage_browse = QPushButton("选择...")
        homepage_browse.clicked.connect(
            lambda: self._browse_output(self.homepage_path_edit)
        )
        self.homepage_thumbnail = QCheckBox("同时下载封面")
        self.homepage_collect_comments = QCheckBox("采集评论")
        self.homepage_include_replies = QCheckBox("采集二级回复")
        self.homepage_max_comments = self._comment_limit_spin()
        basic.addWidget(QLabel("画质"), 0, 0)
        basic.addWidget(self.homepage_quality, 0, 1)
        basic.addWidget(QLabel("保存到"), 0, 2)
        basic.addWidget(self.homepage_path_edit, 0, 3)
        basic.addWidget(homepage_browse, 0, 4)
        basic.addWidget(self.homepage_thumbnail, 1, 1)
        basic.addWidget(self.homepage_collect_comments, 1, 2)
        basic.addWidget(self.homepage_include_replies, 1, 3)
        basic.addWidget(QLabel("最多一级评论"), 1, 4)
        basic.addWidget(self.homepage_max_comments, 1, 5)
        basic.setColumnStretch(3, 1)
        root.addWidget(basic_group)

        filter_group = QGroupBox("下载范围")
        filters = QGridLayout(filter_group)
        self.homepage_download_mode = QComboBox()
        self.homepage_download_mode.addItem("下载全部作品", "all")
        self.homepage_download_mode.addItem("按时间范围下载", "time")
        self.homepage_download_mode.currentIndexChanged.connect(
            self._update_homepage_range_controls
        )
        self.homepage_start_time = QLineEdit()
        self.homepage_start_time.setPlaceholderText("YYYY-MM-DD 或 YYYY-MM-DD HH:mm:ss")
        self.homepage_end_time = QLineEdit()
        self.homepage_end_time.setPlaceholderText("YYYY-MM-DD 或 YYYY-MM-DD HH:mm:ss")
        filters.addWidget(QLabel("模式"), 0, 0)
        filters.addWidget(self.homepage_download_mode, 0, 1)
        filters.addWidget(QLabel("开始时间"), 1, 0)
        filters.addWidget(self.homepage_start_time, 1, 1)
        filters.addWidget(QLabel("结束时间"), 1, 2)
        filters.addWidget(self.homepage_end_time, 1, 3)
        root.addWidget(filter_group)

        stats_group = QGroupBox("任务进度")
        stats = QGridLayout(stats_group)
        self.homepage_stats = {
            "discovered": QLabel("0"),
            "downloaded": QLabel("0"),
            "skipped": QLabel("0"),
            "time_skipped": QLabel("0"),
            "failed": QLabel("0"),
            "file_success": QLabel("0"),
            "file_failed": QLabel("0"),
        }
        labels = (
            ("已发现", "discovered"),
            ("已下载", "downloaded"),
            ("已跳过", "skipped"),
            ("时间过滤", "time_skipped"),
            ("失败", "failed"),
            ("成功文件", "file_success"),
            ("失败文件", "file_failed"),
        )
        for column, (label, key) in enumerate(labels):
            stats.addWidget(QLabel(label), 0, column * 2)
            stats.addWidget(self.homepage_stats[key], 0, column * 2 + 1)
        self.homepage_total_progress = QProgressBar()
        self.homepage_total_progress.setFormat("当前作品 %p%")
        self.homepage_stage_progress = QProgressBar()
        self.homepage_stage_progress.setFormat("当前资源 %p%")
        stats.addWidget(self.homepage_total_progress, 1, 0, 1, 7)
        stats.addWidget(self.homepage_stage_progress, 1, 7, 1, 7)
        root.addWidget(stats_group)

        controls = QHBoxLayout()
        self.homepage_start_button = QPushButton("开始批量下载")
        self.homepage_start_button.setEnabled(False)
        self.homepage_start_button.clicked.connect(self._start_homepage)
        self.homepage_pause_button = QPushButton("暂停")
        self.homepage_pause_button.setEnabled(False)
        self.homepage_pause_button.clicked.connect(self._toggle_homepage_pause)
        self.homepage_cancel_button = QPushButton("取消")
        self.homepage_cancel_button.setProperty("danger", True)
        self.homepage_cancel_button.setEnabled(False)
        self.homepage_cancel_button.clicked.connect(self.cancel)
        homepage_open = QPushButton("打开保存目录")
        homepage_open.setProperty("secondary", True)
        homepage_open.clicked.connect(lambda: self._open_output(self.homepage_path_edit))
        controls.addWidget(self.homepage_start_button)
        controls.addWidget(self.homepage_pause_button)
        controls.addWidget(self.homepage_cancel_button)
        controls.addWidget(homepage_open)
        controls.addStretch()
        root.addLayout(controls)
        self.homepage_progress_label = QLabel("就绪")
        root.addWidget(self.homepage_progress_label)
        self.homepage_log = QPlainTextEdit()
        self.homepage_log.setReadOnly(True)
        self.homepage_log.setMaximumBlockCount(3000)
        self.homepage_log.setPlaceholderText("主页分页、过滤、去重和下载日志会显示在这里")
        root.addWidget(self.homepage_log, 1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        return scroll

    @staticmethod
    def _quality_combo() -> QComboBox:
        combo = QComboBox()
        for label, value in (
            ("最高画质", "highest"),
            ("1080p", "1080p"),
            ("720p", "720p"),
            ("540p", "540p"),
            ("最低画质", "lowest"),
        ):
            combo.addItem(label, value)
        return combo

    @staticmethod
    def _comment_limit_spin() -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(0, 100000)
        spin.setSpecialValueText("不限")
        return spin

    def _apply_settings(self) -> None:
        output = str(self.settings.resolved_save_path)
        self.path_edit.setText(output)
        self.homepage_path_edit.setText(output)
        self.classify_author.setChecked(self.settings.classify_by_author)
        self.filename_template.setText(self.settings.filename_template)
        self.download_thumbnail.setChecked(self.settings.download_thumbnail)
        self.homepage_thumbnail.setChecked(self.settings.download_thumbnail)
        for combo in (self.quality_combo, self.homepage_quality):
            combo.setCurrentIndex(max(0, combo.findData(self.settings.quality)))
        self.collect_comments.setChecked(self.settings.collect_comments)
        self.homepage_collect_comments.setChecked(self.settings.collect_comments)
        self.include_comment_replies.setChecked(self.settings.include_comment_replies)
        self.homepage_include_replies.setChecked(self.settings.include_comment_replies)
        self.max_comments.setValue(self.settings.max_comments)
        self.homepage_max_comments.setValue(self.settings.max_comments)
        self.homepage_download_mode.setCurrentIndex(
            max(
                0,
                self.homepage_download_mode.findData(
                    self.settings.homepage_download_mode
                ),
            )
        )
        self.homepage_start_time.setText(self.settings.start_time)
        self.homepage_end_time.setText(self.settings.end_time)
        self._update_homepage_range_controls()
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
            collect_comments=self.collect_comments.isChecked(),
            include_comment_replies=self.include_comment_replies.isChecked(),
            max_comments=self.max_comments.value(),
            media=self.media,
        )

    def _homepage_request(self, *, for_analysis: bool = False) -> HomepageDownloadRequest:
        source = self.homepage_source.text().strip()
        if not source:
            raise ValueError("请输入用户主页链接、分享文本或 sec_uid")
        output = self.homepage_path_edit.text().strip()
        if not output:
            raise ValueError("请选择保存目录")
        mode = self.homepage_download_mode.currentData()
        if not for_analysis and mode == "time":
            if (
                not self.homepage_start_time.text().strip()
                and not self.homepage_end_time.text().strip()
            ):
                raise ValueError("按时间范围下载时，请至少填写开始时间或结束时间")
            TimeRange.from_text(
                self.homepage_start_time.text(), self.homepage_end_time.text()
            )
        return HomepageDownloadRequest(
            source=source,
            output_dir=Path(output).expanduser(),
            quality=self.homepage_quality.currentData(),
            filename_template=self.filename_template.text().strip() or "{title} [{id}]",
            cookie_file=self.settings.cookie_file,
            proxy=self.settings.proxy,
            timeout=self.settings.timeout,
            download_thumbnail=self.homepage_thumbnail.isChecked(),
            download_mode=mode,
            start_time=self.homepage_start_time.text().strip(),
            end_time=self.homepage_end_time.text().strip(),
            collect_comments=self.homepage_collect_comments.isChecked(),
            include_comment_replies=self.homepage_include_replies.isChecked(),
            max_comments=self.homepage_max_comments.value(),
            analysis=self.homepage_analysis,
        )

    def _analyze_homepage(self) -> None:
        if self.thread:
            return
        try:
            request = self._homepage_request(for_analysis=True)
        except ValueError as exc:
            QMessageBox.warning(self, "无法分析主页", str(exc))
            return
        self._invalidate_homepage_analysis()
        self.current_task = "homepage_analysis"
        self._set_homepage_analysis_busy(True, "正在分析用户主页...")
        worker = HomepageAnalyzeWorker(request)
        worker.completed.connect(self._homepage_analysis_complete)
        worker.failed.connect(self._homepage_analysis_failed)
        self._start_worker(worker, self._append_homepage_log)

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
        self.current_task = "single"
        self.download_button.setEnabled(False)
        self._set_single_busy(True, "正在分析抖音作品...")
        self.total_progress.setRange(0, 0)
        self.stage_progress.setRange(0, 0)
        worker = AnalyzeWorker(request)
        worker.completed.connect(self._analysis_complete)
        worker.failed.connect(self._analysis_failed)
        self._start_worker(worker, self._append_log)

    def _download(self) -> None:
        if self.thread:
            return
        try:
            request = self._request()
        except ValueError as exc:
            QMessageBox.warning(self, "无法下载", str(exc))
            return
        self.analysis_running = False
        self.current_task = "single"
        self._save_settings()
        self._set_single_busy(True, "正在启动下载...")
        worker = DownloadWorker(request)
        worker.progress.connect(self._update_progress)
        worker.completed.connect(self._download_complete)
        self._start_worker(worker, self._append_log)

    def _start_homepage(self) -> None:
        if self.thread:
            return
        if self.homepage_analysis is None:
            QMessageBox.warning(self, "请先分析", "请先点击“分析主页”并确认主页可用")
            return
        try:
            request = self._homepage_request()
        except ValueError as exc:
            QMessageBox.warning(self, "无法开始", str(exc))
            return
        self._save_settings()
        self.current_task = "homepage"
        self.homepage_paused = False
        self.homepage_pause_button.setText("暂停")
        self._reset_homepage_progress()
        self._set_homepage_busy(True, "正在解析用户主页...")
        worker = HomepageDownloadWorker(request)
        worker.progress.connect(self._update_homepage_progress)
        worker.completed.connect(self._homepage_complete)
        self._start_worker(worker, self._append_homepage_log)

    def _start_worker(self, worker, log_handler) -> None:
        thread = QThread(self)
        self.thread = thread
        self.worker = worker
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        self.cancel_requested.connect(worker.cancel, Qt.DirectConnection)
        worker.log.connect(log_handler)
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
        media_type = "图集" if media.media_type == "gallery" else "视频"
        self.meta_label.setText(
            f"作者：{media.author or '未知'}    类型：{media_type}"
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

    def _homepage_analysis_complete(self, analysis: HomepageAnalysisResult) -> None:
        self.homepage_analysis = analysis
        self.homepage_author_label.setText(analysis.author_name or "未知作者")
        self.homepage_identity_label.setText(analysis.sec_uid)
        self.homepage_count_label.setText(
            str(analysis.aweme_count) if analysis.aweme_count is not None else "接口未提供"
        )
        self.homepage_first_page_label.setText(str(len(analysis.first_page_items)))
        self.homepage_start_button.setEnabled(True)
        self.homepage_progress_label.setText("主页分析完成，可以开始下载")

    def _homepage_analysis_failed(self, category: str, message: str) -> None:
        self._invalidate_homepage_analysis()
        self.homepage_progress_label.setText(f"{category}：{message}")
        self._append_homepage_log(f"[{category}] {message}")
        if category != "已取消":
            QMessageBox.critical(self, f"主页分析失败：{category}", message)

    def _download_complete(self, result: TaskResult) -> None:
        if result.success:
            self.total_progress.setValue(100)
            self.stage_progress.setValue(100)
            listing = "\n".join(str(path) for path in result.output_files)
            self.progress_label.setText(f"完成：共保存 {len(result.output_files)} 个文件")
            self._append_log(f"输出文件：\n{listing}")
            QMessageBox.information(
                self,
                "下载完成",
                f"作品成功：{result.work_success}\n"
                f"作品失败：{result.work_failed}\n"
                f"文件成功：{result.file_success}\n"
                f"文件失败：{result.file_failed}\n\n{listing}",
            )
        elif result.error_category == "已取消":
            self.progress_label.setText("任务已取消")
        else:
            self.progress_label.setText(f"{result.error_category}：{result.message}")
            QMessageBox.critical(self, f"下载失败：{result.error_category}", result.message)

    def _homepage_complete(self, result: HomepageResult) -> None:
        self._set_homepage_counts(result)
        if result.success:
            self.homepage_total_progress.setValue(100)
            self.homepage_stage_progress.setValue(100)
            self.homepage_progress_label.setText(
                f"完成：作品成功 {result.downloaded}，失败 {result.failed}；"
                f"文件成功 {result.file_success}，失败 {result.file_failed}"
            )
            QMessageBox.information(
                self,
                "主页批量下载完成",
                f"发现 {result.discovered} 个作品\n"
                f"下载 {result.downloaded}，跳过 {result.skipped}，"
                f"时间过滤 {result.time_skipped}，失败 {result.failed}\n"
                f"文件成功 {result.file_success}，文件失败 {result.file_failed}",
            )
        elif result.error_category == "已取消":
            self.homepage_progress_label.setText("任务已取消")
        elif result.error_category == "部分完成":
            self.homepage_progress_label.setText(
                f"部分完成：作品成功 {result.downloaded}，失败 {result.failed}；"
                f"文件成功 {result.file_success}，失败 {result.file_failed}"
            )
            QMessageBox.warning(
                self,
                "主页任务部分完成",
                f"{result.message}\n\n作品成功：{result.downloaded}\n"
                f"作品失败：{result.failed}\n跳过：{result.skipped}\n"
                f"文件成功：{result.file_success}\n文件失败：{result.file_failed}",
            )
        else:
            self.homepage_progress_label.setText(
                f"{result.error_category}：{result.message}"
            )
            QMessageBox.critical(
                self, f"主页任务失败：{result.error_category}", result.message
            )

    def _update_progress(self, progress: TaskProgress) -> None:
        if progress.total_percent is not None:
            self.total_progress.setValue(int(max(0, min(100, progress.total_percent))))
        if progress.stage_indeterminate:
            self.stage_progress.setRange(0, 0)
        else:
            if self.stage_progress.maximum() == 0:
                self.stage_progress.setRange(0, 100)
            if progress.stage_percent is not None:
                self.stage_progress.setValue(
                    int(max(0, min(100, progress.stage_percent)))
                )
        self.progress_label.setText(
            f"{progress.stage} {progress.current_item or progress.message}".strip()
        )

    def _update_homepage_progress(self, progress: HomepageProgress) -> None:
        self._set_homepage_counts(progress)
        if progress.total_percent is not None:
            self.homepage_total_progress.setValue(
                int(max(0, min(100, progress.total_percent)))
            )
        if progress.stage_indeterminate:
            self.homepage_stage_progress.setRange(0, 0)
        else:
            if self.homepage_stage_progress.maximum() == 0:
                self.homepage_stage_progress.setRange(0, 100)
            if progress.stage_percent is not None:
                self.homepage_stage_progress.setValue(
                    int(max(0, min(100, progress.stage_percent)))
                )
        detail = progress.message or progress.current_item
        self.homepage_progress_label.setText(f"{progress.stage} {detail}".strip())

    def _set_homepage_counts(self, value: HomepageProgress | HomepageResult) -> None:
        for key in self.homepage_stats:
            self.homepage_stats[key].setText(str(getattr(value, key)))

    def _toggle_homepage_pause(self) -> None:
        if self.current_task != "homepage" or not self.worker:
            return
        if self.homepage_paused:
            self.worker.resume()
            self.homepage_paused = False
            self.homepage_pause_button.setText("暂停")
            self.homepage_progress_label.setText("正在恢复任务...")
        else:
            self.worker.pause()
            self.homepage_paused = True
            self.homepage_pause_button.setText("继续")
            self.homepage_progress_label.setText("将在当前作品安全边界暂停")

    def _thumbnail_ready(self, reply: QNetworkReply) -> None:
        data: QByteArray = reply.readAll()
        pixmap = QPixmap()
        if pixmap.loadFromData(data):
            self.thumbnail.setPixmap(
                pixmap.scaled(
                    self.thumbnail.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
                )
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
            self._invalidate_homepage_analysis()

    def _browse_output(self, target: QLineEdit) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择保存目录", target.text())
        if path:
            target.setText(path)

    def _open_output(self, target: QLineEdit) -> None:
        path = Path(target.text()).expanduser()
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _save_settings(self) -> None:
        active_path = (
            self.homepage_path_edit.text().strip()
            if self.tabs.currentIndex() == 1
            else self.path_edit.text().strip()
        )
        self.settings.save_path = active_path
        self.settings.classify_by_author = self.classify_author.isChecked()
        self.settings.quality = (
            self.homepage_quality.currentData()
            if self.tabs.currentIndex() == 1
            else self.quality_combo.currentData()
        )
        self.settings.filename_template = (
            self.filename_template.text().strip() or "{title} [{id}]"
        )
        self.settings.download_thumbnail = (
            self.homepage_thumbnail.isChecked()
            if self.tabs.currentIndex() == 1
            else self.download_thumbnail.isChecked()
        )
        self.settings.collect_comments = (
            self.homepage_collect_comments.isChecked()
            if self.tabs.currentIndex() == 1
            else self.collect_comments.isChecked()
        )
        self.settings.include_comment_replies = (
            self.homepage_include_replies.isChecked()
            if self.tabs.currentIndex() == 1
            else self.include_comment_replies.isChecked()
        )
        self.settings.max_comments = (
            self.homepage_max_comments.value()
            if self.tabs.currentIndex() == 1
            else self.max_comments.value()
        )
        self.settings.homepage_download_mode = self.homepage_download_mode.currentData()
        self.settings.start_time = self.homepage_start_time.text().strip()
        self.settings.end_time = self.homepage_end_time.text().strip()
        self.store.save(self.settings)

    def _append_log(self, text: str) -> None:
        if text:
            self.log.appendPlainText(text)

    def _append_homepage_log(self, text: str) -> None:
        if text:
            self.homepage_log.appendPlainText(text)

    def _set_single_busy(self, busy: bool, message: str) -> None:
        self.analyze_button.setEnabled(not busy)
        self.download_button.setEnabled(not busy and self.media is not None)
        self.cancel_button.setEnabled(busy)
        self.stop_analysis_button.setVisible(busy and self.analysis_running)
        self.progress_label.setText(message)

    def _set_busy(self, busy: bool, message: str) -> None:
        """Backward-compatible alias for the original single-item UI tests."""
        self._set_single_busy(busy, message)

    def _set_homepage_busy(self, busy: bool, message: str) -> None:
        self.homepage_source.setEnabled(not busy)
        self.homepage_analyze_button.setEnabled(not busy)
        self.homepage_start_button.setEnabled(
            not busy and self.homepage_analysis is not None
        )
        self.homepage_pause_button.setEnabled(busy)
        self.homepage_cancel_button.setEnabled(busy)
        self.homepage_progress_label.setText(message)

    def _set_homepage_analysis_busy(self, busy: bool, message: str) -> None:
        self.homepage_source.setEnabled(not busy)
        self.homepage_analyze_button.setEnabled(not busy)
        self.homepage_stop_analysis_button.setVisible(busy)
        self.homepage_start_button.setEnabled(
            not busy and self.homepage_analysis is not None
        )
        self.homepage_progress_label.setText(message)

    def _invalidate_homepage_analysis(self) -> None:
        if self.current_task == "homepage_analysis" and self.thread:
            return
        self.homepage_analysis = None
        self.homepage_author_label.setText("尚未分析")
        self.homepage_identity_label.setText("-")
        self.homepage_count_label.setText("-")
        self.homepage_first_page_label.setText("-")
        self.homepage_start_button.setEnabled(False)

    def _update_homepage_range_controls(self) -> None:
        enabled = self.homepage_download_mode.currentData() == "time"
        self.homepage_start_time.setEnabled(enabled)
        self.homepage_end_time.setEnabled(enabled)

    def _reset_progress(self) -> None:
        self.total_progress.setRange(0, 100)
        self.total_progress.setValue(0)
        self.stage_progress.setRange(0, 100)
        self.stage_progress.setValue(0)

    def _reset_homepage_progress(self) -> None:
        for label in self.homepage_stats.values():
            label.setText("0")
        self.homepage_total_progress.setRange(0, 100)
        self.homepage_total_progress.setValue(0)
        self.homepage_stage_progress.setRange(0, 100)
        self.homepage_stage_progress.setValue(0)

    def _thread_finished(self) -> None:
        finished_task = self.current_task
        self.thread = None
        self.worker = None
        self.analysis_running = False
        self.current_task = ""
        if finished_task == "homepage":
            self.homepage_paused = False
            self.homepage_pause_button.setText("暂停")
            self._set_homepage_busy(False, self.homepage_progress_label.text())
        elif finished_task == "homepage_analysis":
            self.homepage_stop_analysis_button.setVisible(False)
            self._set_homepage_analysis_busy(
                False, self.homepage_progress_label.text()
            )
        else:
            self._set_single_busy(False, self.progress_label.text())

    def cancel(self) -> None:
        if not self.worker:
            return
        if self.current_task == "homepage":
            self.homepage_pause_button.setEnabled(False)
            self.homepage_cancel_button.setEnabled(False)
            self.homepage_progress_label.setText("正在取消...")
        elif self.current_task == "homepage_analysis":
            self.homepage_stop_analysis_button.setEnabled(False)
            self.homepage_progress_label.setText("正在取消主页分析...")
        else:
            self.cancel_button.setEnabled(False)
            self.stop_analysis_button.setEnabled(False)
            self.progress_label.setText("正在取消...")
        self.cancel_requested.emit()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.thread:
            answer = QMessageBox.question(
                self, "任务正在运行", "是否取消任务并退出？"
            )
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            self.cancel_requested.emit()
            self.thread.quit()
            self.thread.wait(3000)
        self._save_settings()
        super().closeEvent(event)
