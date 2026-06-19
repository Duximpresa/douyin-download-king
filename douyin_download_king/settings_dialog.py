from __future__ import annotations

from PySide6.QtCore import QThread
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .config import AppSettings
from .models import ProxyConfig
from .network_test import NetworkTestWorker


class SettingsDialog(QDialog):
    def __init__(self, settings: AppSettings, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.resize(560, 390)
        self.network_thread: QThread | None = None
        self.network_worker: NetworkTestWorker | None = None

        tabs = QTabWidget()
        tabs.addTab(self._cookie_tab(settings), "抖音 Cookie")
        tabs.addTab(self._proxy_tab(settings), "代理")
        tabs.addTab(self._network_tab(settings), "网络")
        self.buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Save).setText("保存")
        self.buttons.button(QDialogButtonBox.Cancel).setText("取消")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(tabs)
        layout.addWidget(self.buttons)

    def _cookie_tab(self, settings: AppSettings) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self.cookie_file = QLineEdit(settings.cookie_file)
        browse = QPushButton("浏览...")
        browse.clicked.connect(self._browse_cookie)
        row = QHBoxLayout()
        row.addWidget(self.cookie_file, 1)
        row.addWidget(browse)
        note = QLabel("使用 Netscape 格式的 cookies.txt。留空时尝试匿名访问。")
        note.setWordWrap(True)
        form.addRow("cookies.txt", row)
        form.addRow("", note)
        return page

    def _proxy_tab(self, settings: AppSettings) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self.proxy_scheme = QComboBox()
        for label, value in (
            ("直连", "direct"),
            ("HTTP", "http"),
            ("HTTPS", "https"),
            ("SOCKS4", "socks4"),
            ("SOCKS5", "socks5"),
        ):
            self.proxy_scheme.addItem(label, value)
        self.proxy_scheme.setCurrentIndex(max(0, self.proxy_scheme.findData(settings.proxy.scheme)))
        self.proxy_host = QLineEdit(settings.proxy.host)
        self.proxy_port = QSpinBox()
        self.proxy_port.setButtonSymbols(QSpinBox.NoButtons)
        self.proxy_port.setRange(0, 65535)
        self.proxy_port.setSpecialValueText("未设置")
        self.proxy_port.setValue(settings.proxy.port or 0)
        self.proxy_username = QLineEdit(settings.proxy.username)
        self.proxy_password = QLineEdit()
        self.proxy_password.setEchoMode(QLineEdit.Password)
        self.proxy_password.setPlaceholderText("仅当前运行使用，不写入配置")
        form.addRow("代理模式", self.proxy_scheme)
        form.addRow("主机", self.proxy_host)
        form.addRow("端口", self.proxy_port)
        form.addRow("用户名", self.proxy_username)
        form.addRow("密码", self.proxy_password)
        return page

    def _network_tab(self, settings: AppSettings) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self.timeout = QSpinBox()
        self.timeout.setButtonSymbols(QSpinBox.NoButtons)
        self.timeout.setRange(5, 300)
        self.timeout.setSuffix(" 秒")
        self.timeout.setValue(settings.timeout)
        self.test_url = QLineEdit("https://www.douyin.com/")
        self.test_button = QPushButton("测试网络连通性")
        self.test_button.clicked.connect(self._start_network_test)
        self.test_progress = QProgressBar()
        self.test_progress.setTextVisible(False)
        self.test_progress.setFixedHeight(8)
        self.test_result = QLabel("使用当前弹窗中的代理设置测试，无需先保存。")
        self.test_result.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(self.test_url, 1)
        row.addWidget(self.test_button)
        form.addRow("网络超时", self.timeout)
        form.addRow("测试网址", row)
        form.addRow("", self.test_progress)
        form.addRow("测试结果", self.test_result)
        return page

    def _browse_cookie(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择抖音 cookies.txt", "", "文本文件 (*.txt);;所有文件 (*)"
        )
        if path:
            self.cookie_file.setText(path)

    def proxy_from_form(self) -> ProxyConfig:
        return ProxyConfig(
            self.proxy_scheme.currentData(),
            self.proxy_host.text().strip(),
            self.proxy_port.value() or None,
            self.proxy_username.text().strip(),
            self.proxy_password.text(),
        )

    def _start_network_test(self) -> None:
        if self.network_thread:
            return
        try:
            proxy = self.proxy_from_form()
            proxy.url()
        except ValueError as exc:
            self.test_result.setText(f"连接失败：{exc}")
            return
        self.test_button.setEnabled(False)
        self.buttons.setEnabled(False)
        self.test_progress.setRange(0, 0)
        self.test_result.setText("正在连接目标网站...")
        thread = QThread(self)
        worker = NetworkTestWorker(self.test_url.text(), proxy, self.timeout.value())
        self.network_thread = thread
        self.network_worker = worker
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.completed.connect(self._network_complete)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._network_finished)
        thread.start()

    def _network_complete(self, success: bool, message: str) -> None:
        self.test_result.setText(message)
        self.test_result.setStyleSheet("color:#16803c" if success else "color:#dc2626")

    def _network_finished(self) -> None:
        self.network_thread = None
        self.network_worker = None
        self.test_button.setEnabled(True)
        self.buttons.setEnabled(True)
        self.test_progress.setRange(0, 100)
        self.test_progress.setValue(100)

    def apply(self, settings: AppSettings) -> None:
        settings.cookie_file = self.cookie_file.text().strip()
        settings.proxy = self.proxy_from_form()
        settings.timeout = self.timeout.value()
