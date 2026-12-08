"""Start screen: pick the workspace folder, type a name, start labeling (or open Admin)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QVBoxLayout, QWidget,
)

from . import theme
from .admin_window import AdminWindow
from .label_window import LabelWindow
from .storage import BATCH_SIZE, Workspace


class StartWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("PersonLabel", "PersonLabel")
        self.ws: Workspace | None = None
        self.child = None
        self.setWindowTitle("Person Labeling Tool")
        self.setMinimumWidth(520)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(theme.SPACE_L, theme.SPACE_L, theme.SPACE_L, theme.SPACE_L)
        lay.setSpacing(theme.SPACE_M)
        title = QLabel("<h2>Person Labeling Tool</h2>")
        lay.addWidget(title)

        lay.addWidget(QLabel("Workspace folder"))
        row = QHBoxLayout()
        self.ws_edit = QLineEdit()
        self.ws_edit.setReadOnly(True)
        browse = QPushButton("Choose…")
        browse.clicked.connect(self.choose_ws)
        row.addWidget(self.ws_edit, 1)
        row.addWidget(browse)
        lay.addLayout(row)

        lay.addWidget(QLabel("Your name"))
        self.name = QComboBox()
        self.name.setEditable(True)
        self.name.lineEdit().setPlaceholderText("Type your name")
        self.name.lineEdit().returnPressed.connect(self.start)
        lay.addWidget(self.name)

        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setStyleSheet(f"color: {theme.MUTED_TEXT};")
        lay.addWidget(self.info)

        btns = QHBoxLayout()
        admin = QPushButton("Admin")
        admin.clicked.connect(self.open_admin)
        self.start_btn = QPushButton("Start labeling")
        self.start_btn.setDefault(True)
        self.start_btn.clicked.connect(self.start)
        btns.addWidget(admin)
        btns.addStretch(1)
        btns.addWidget(self.start_btn)
        lay.addLayout(btns)

        last = self.settings.value("workspace", "")
        if last and Path(last).is_dir():
            self.set_ws(last)
        else:
            self.refresh()

    def choose_ws(self):
        d = QFileDialog.getExistingDirectory(self, "Choose workspace folder",
                                             self.ws_edit.text() or str(Path.home()))
        if d:
            self.set_ws(d)

    def set_ws(self, path):
        self.ws = Workspace(path)
        self.ws_edit.setText(str(path))
        self.settings.setValue("workspace", str(path))
        self.refresh()

    def refresh(self):
        current = self.name.currentText()
        self.name.clear()
        if not self.ws:
            self.info.setText("Choose a workspace folder to begin. An admin imports images into it first.")
            self.start_btn.setEnabled(False)
            return
        self.name.addItems([a.get("name", "") for a in self.ws.labelers()])
        self.name.setCurrentText(current)
        total = len(self.ws.all_images())
        free = self.ws.unassigned_count()
        self.info.setText(f"{total} images in pool · {free} not yet given to anyone. "
                          f"Each labeler gets {BATCH_SIZE} images.")
        self.start_btn.setEnabled(True)

    def start(self):
        if not self.ws:
            return
        name = self.name.currentText().strip()
        if not name:
            QMessageBox.warning(self, "Name needed", "Type your name to start.")
            return
        images = self.ws.current_batch(name)
        if images is None:
            latest = self.ws.latest_batch(name)
            if latest:
                r = QMessageBox.question(
                    self, "Batch finished",
                    f"{name}, your last batch of {len(latest)} images is finished.\n\n"
                    f"Start a new batch of {BATCH_SIZE}? (No opens your finished batch for review.)",
                    QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
                if r == QMessageBox.Cancel:
                    return
                images = self.ws.new_batch(name) if r == QMessageBox.Yes else latest
            else:
                images = self.ws.new_batch(name)
        if not images:
            QMessageBox.information(self, "No images",
                                    "There are no unassigned images left. Ask the admin to import more.")
            return
        self.child = LabelWindow(self.ws, name, images)
        self.child.closed.connect(self._back)
        self.child.show()
        self.hide()

    def open_admin(self):
        if not self.ws:
            QMessageBox.warning(self, "Workspace needed", "Choose a workspace folder first.")
            return
        self.child = AdminWindow(self.ws)
        self.child.closed.connect(self._back)
        self.child.show()
        self.hide()

    def _back(self):
        self.child = None
        self.refresh()
        self.show()
