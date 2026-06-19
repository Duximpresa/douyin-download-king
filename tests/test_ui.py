from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QProgressBar, QScrollArea

from douyin_download_king.config import AppSettings
from douyin_download_king.main_window import MainWindow
from douyin_download_king.models import DouyinAsset, DouyinMediaInfo
from douyin_download_king.settings_dialog import SettingsDialog


def app() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_main_window_is_single_scrollable_download_surface(monkeypatch, tmp_path: Path) -> None:
    app()
    monkeypatch.setattr(
        "douyin_download_king.main_window.SettingsStore.load",
        lambda _self: AppSettings(save_path=str(tmp_path)),
    )
    window = MainWindow()
    assert isinstance(window.centralWidget(), QScrollArea)
    assert len(window.findChildren(QProgressBar)) == 2
    assert window.download_button.isEnabled() is False
    assert window.minimumSize().height() <= 720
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
