from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from .main_window import MainWindow


STYLE = """
QMainWindow, QWidget { background: #f5f7fa; color: #1f2937; font-size: 12px; }
QGroupBox {
    font-weight: 600; border: 1px solid #d8dee8; border-radius: 6px;
    margin-top: 7px; padding-top: 7px;
}
QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 3px; }
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {
    background: white; border: 1px solid #cfd6e1; border-radius: 4px;
}
QLineEdit, QComboBox, QSpinBox { min-height: 22px; padding: 1px 5px; }
QCheckBox { spacing: 6px; min-height: 20px; }
QCheckBox::indicator {
    width: 14px; height: 14px; border: 1px solid #64748b;
    border-radius: 3px; background: white;
}
QCheckBox::indicator:checked {
    background: #2563eb; border-color: #1d4ed8; image: url("__CHECK_ICON__");
}
QPushButton {
    background: #2563eb; color: white; border: 0; border-radius: 4px;
    min-height: 22px; padding: 3px 10px;
}
QPushButton:hover { background: #1d4ed8; }
QPushButton:disabled { background: #aab4c3; }
QPushButton[secondary="true"] { background: #64748b; }
QPushButton[secondary="true"]:hover { background: #475569; }
QPushButton[danger="true"] { background: #dc2626; }
QPushButton[danger="true"]:hover { background: #b91c1c; }
QProgressBar {
    border: 1px solid #cfd6e1; border-radius: 4px; text-align: center;
    background: white; min-height: 18px; max-height: 20px;
}
QProgressBar::chunk { background: #22c55e; border-radius: 3px; }
"""


def run() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Douyin Download King")
    app.setOrganizationName("Douyin Download King")
    assets = Path(__file__).resolve().parent / "assets"
    app.setWindowIcon(QIcon(str(assets / "logo-512.png")))
    app.setStyleSheet(STYLE.replace("__CHECK_ICON__", (assets / "check.svg").as_posix()))
    window = MainWindow()
    window.setWindowIcon(app.windowIcon())
    window.show()
    return app.exec()
