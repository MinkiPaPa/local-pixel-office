"""About 다이얼로그 / About dialog for branding and version."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices, QPixmap
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from local_pixel_office.runtime_paths import docs_dir, python_app_root
from local_pixel_office.version import (
    APP_COPYRIGHT,
    APP_NAME,
    APP_VERSION,
    BUNDLE_IDENTIFIER,
    INSTALL_DOC_NAME,
    NOTICE_DOC_NAME,
    PRIVACY_DOC_NAME,
)


def _resolve_icon_path() -> Path | None:
    """앱 아이콘 경로 / Locate bundled app icon."""
    root = python_app_root()
    for candidate in (
        root / "assets" / "AppIcon.icns",
        root / "assets" / "icon.png",
        Path(__file__).resolve().parent.parent.parent / "assets" / "icon.png",
    ):
        if candidate.is_file():
            return candidate
    return None


def _open_doc(filename: str) -> None:
    """문서 파일 열기 / Open a documentation file in the default viewer."""
    path = docs_dir() / filename
    if not path.is_file():
        return
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


class AboutDialog(QDialog):
    """앱 정보 / About Local Pixel Office."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} 정보")
        self.setMinimumWidth(420)
        root = QVBoxLayout(self)
        root.setSpacing(12)

        header = QHBoxLayout()
        icon_label = QLabel()
        icon_path = _resolve_icon_path()
        if icon_path is not None:
            pixmap = QPixmap(str(icon_path))
            if not pixmap.isNull():
                icon_label.setPixmap(
                    pixmap.scaled(
                        72,
                        72,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.FastTransformation,
                    )
                )
        header.addWidget(icon_label)
        title_col = QVBoxLayout()
        title = QLabel(APP_NAME)
        title.setObjectName("sectionTitle")
        title_col.addWidget(title)
        title_col.addWidget(QLabel(f"버전 {APP_VERSION}"))
        title_col.addWidget(QLabel(BUNDLE_IDENTIFIER))
        header.addLayout(title_col, stretch=1)
        root.addLayout(header)

        root.addWidget(QLabel(APP_COPYRIGHT))
        root.addWidget(
            QLabel(
                "로컬 Ollama LLM·MCP·Jamf Pro(읽기 전용)를 사용하는 macOS 데스크톱 앱입니다.\n"
                "A macOS desktop app for local Ollama LLM agents, MCP tools, and read-only Jamf Pro."
            )
        )

        doc_row = QHBoxLayout()
        for label, filename in (
            ("개인정보 처리방침", PRIVACY_DOC_NAME),
            ("설치 안내", INSTALL_DOC_NAME),
            ("오픈소스 고지", NOTICE_DOC_NAME),
        ):
            button = QPushButton(label)
            button.setAutoDefault(False)
            button.clicked.connect(lambda _checked=False, name=filename: _open_doc(name))
            doc_row.addWidget(button)
        doc_row.addStretch()
        root.addLayout(doc_row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok is not None:
            ok.setText("확인")
        root.addWidget(buttons)
