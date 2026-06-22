from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QProgressBar, QScrollArea, QTabWidget

from douyin_download_king.config import AppSettings
from douyin_download_king.main_window import MainWindow
from douyin_download_king.models import (
    DouyinAsset,
    DouyinMediaInfo,
    HomepageAnalysisResult,
)
from douyin_download_king.settings_dialog import SettingsDialog


def app() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_main_window_has_separate_single_and_homepage_tabs(monkeypatch, tmp_path: Path) -> None:
    app()
    monkeypatch.setattr(
        "douyin_download_king.main_window.SettingsStore.load",
        lambda _self: AppSettings(save_path=str(tmp_path)),
    )
    window = MainWindow()
    assert isinstance(window.centralWidget(), QTabWidget)
    assert window.tabs.count() == 2
    assert window.tabs.tabText(0) == "单作品下载"
    assert window.tabs.tabText(1) == "主页批量下载"
    assert all(isinstance(window.tabs.widget(index), QScrollArea) for index in range(2))
    assert len(window.findChildren(QProgressBar)) == 4
    assert window.download_button.isEnabled() is False
    assert window.minimumSize().height() <= 720
    window.close()


def test_homepage_controls_and_settings_are_initialized(monkeypatch, tmp_path: Path) -> None:
    app()
    monkeypatch.setattr(
        "douyin_download_king.main_window.SettingsStore.load",
        lambda _self: AppSettings(
            save_path=str(tmp_path),
            homepage_download_mode="time",
            collect_comments=True,
            max_comments=123,
        ),
    )
    window = MainWindow()
    assert window.homepage_download_mode.currentData() == "time"
    assert window.homepage_start_time.isEnabled()
    assert window.homepage_collect_comments.isChecked()
    assert window.homepage_max_comments.value() == 123
    assert not window.homepage_pause_button.isEnabled()
    assert not window.homepage_start_button.isEnabled()
    window.close()


def test_homepage_analysis_enables_download_and_source_change_invalidates(
    monkeypatch, tmp_path: Path
) -> None:
    app()
    monkeypatch.setattr(
        "douyin_download_king.main_window.SettingsStore.load",
        lambda _self: AppSettings(save_path=str(tmp_path)),
    )
    window = MainWindow()
    analysis = HomepageAnalysisResult(
        source="sec",
        resolved_url="https://www.douyin.com/user/sec",
        sec_uid="sec",
        author_name="作者",
        aweme_count=88,
        first_page_items=[{"aweme_id": "1"}],
    )
    window._homepage_analysis_complete(analysis)
    assert window.homepage_start_button.isEnabled()
    assert window.homepage_author_label.text() == "作者"
    assert window.homepage_count_label.text() == "88"
    window.homepage_source.setText("changed")
    assert not window.homepage_start_button.isEnabled()
    assert window.homepage_analysis is None
    window.close()


def test_settings_dialog_only_exposes_douyin_network_options() -> None:
    app()
    dialog = SettingsDialog(AppSettings())
    assert dialog.cookie_file.placeholderText() == ""
    assert dialog.test_url.text() == "https://www.douyin.com/"
    assert dialog.proxy_scheme.count() == 5
    dialog.close()


def test_gallery_disables_quality_and_updates_preview(monkeypatch, tmp_path: Path) -> None:
    app()
    monkeypatch.setattr(
        "douyin_download_king.main_window.SettingsStore.load",
        lambda _self: AppSettings(save_path=str(tmp_path)),
    )
    window = MainWindow()
    window._analysis_complete(
        DouyinMediaInfo(
            "https://www.douyin.com/note/1",
            "1",
            "图集",
            author="作者",
            media_type="gallery",
            gallery_assets=[DouyinAsset("image", ("https://example.com/1.jpg",), index=1)],
        )
    )
    assert not window.quality_combo.isEnabled()
    assert window.download_button.isEnabled()
    assert window.preview_label.text().endswith(".jpg")
    window.close()


def test_analysis_cancel_button_emits_signal(monkeypatch, tmp_path: Path) -> None:
    app()
    monkeypatch.setattr(
        "douyin_download_king.main_window.SettingsStore.load",
        lambda _self: AppSettings(save_path=str(tmp_path)),
    )
    window = MainWindow()
    cancelled: list[bool] = []
    window.cancel_requested.connect(lambda: cancelled.append(True))
    window.worker = object()
    window.analysis_running = True
    window._set_busy(True, "分析中")
    window.stop_analysis_button.click()
    assert cancelled == [True]
    window.worker = None
    window.thread = None
    window.close()


def test_ui_settings_are_persisted(monkeypatch, tmp_path: Path) -> None:
    app()
    saved: list[AppSettings] = []
    monkeypatch.setattr(
        "douyin_download_king.main_window.SettingsStore.load",
        lambda _self: AppSettings(save_path=str(tmp_path)),
    )
    monkeypatch.setattr(
        "douyin_download_king.main_window.SettingsStore.save",
        lambda _self, settings: saved.append(settings),
    )
    window = MainWindow()
    window.classify_author.setChecked(True)
    window.filename_template.setText("{author}-{id}")
    window._save_settings()
    assert saved[-1].classify_by_author
    assert saved[-1].filename_template == "{author}-{id}"
    window.close()
