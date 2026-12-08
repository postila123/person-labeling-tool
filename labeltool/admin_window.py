"""Admin: import images, watch progress per labeler, see class balance, export datasets."""
from __future__ import annotations

from collections import Counter

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import theme
from .export import export_all
from .storage import AGE_LABELS, GAZE_LABELS, GENDER_LABELS, Workspace


class AdminWindow(QWidget):
    closed = Signal()

    def __init__(self, ws: Workspace):
        super().__init__()
        self.ws = ws
        self.setWindowTitle("Admin — Person Labeling Tool")
        self.resize(900, 700)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(theme.SPACE_L, theme.SPACE_L, theme.SPACE_L, theme.SPACE_L)
        lay.setSpacing(theme.SPACE_M)

        self.summary = QLabel()
        lay.addWidget(self.summary)

        btns = QHBoxLayout()
        imp = QPushButton("Import images…")
        imp.clicked.connect(self.import_images)
        exp = QPushButton("Export dataset…")
        exp.clicked.connect(self.export)
        ref = QPushButton("Refresh")
        ref.clicked.connect(self.refresh)
        btns.addWidget(imp)
        btns.addWidget(exp)
        btns.addStretch(1)
        btns.addWidget(ref)
        lay.addLayout(btns)

        lay.addWidget(QLabel("<b>Labelers</b>"))
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Name", "Images given", "Done", "Remaining"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        lay.addWidget(self.table, 1)

        lay.addWidget(QLabel("<b>Class balance</b> (finished images only)"))
        self.balance = QTableWidget(0, 3)
        self.balance.setHorizontalHeaderLabels(["Attribute", "Value", "People"])
        self.balance.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.balance.setEditTriggers(QTableWidget.NoEditTriggers)
        self.balance.verticalHeader().setVisible(False)
        lay.addWidget(self.balance, 1)

        self.refresh()

    def refresh(self):
        ws = self.ws
        images = ws.all_images()
        done_set = {l.image for l in ws.all_labels(only_complete=True)}
        labelers = ws.labelers()
        self.table.setRowCount(len(labelers))
        for r, a in enumerate(labelers):
            imgs = [i for b in a.get("batches", []) for i in b.get("images", [])]
            done = sum(1 for i in imgs if i in done_set)
            for c, v in enumerate([a.get("name", ""), len(imgs), done, len(imgs) - done]):
                it = QTableWidgetItem(str(v))
                if c:
                    it.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(r, c, it)

        labels = ws.all_labels(only_complete=True)
        persons = [p for l in labels for p in l.persons]
        no_person = sum(1 for l in labels if l.no_person)
        with_face = sum(1 for p in persons if p.face)
        self.summary.setText(
            f"<b>{len(images)}</b> images in pool · <b>{ws.unassigned_count()}</b> not given out · "
            f"<b>{len(done_set)}</b> finished · <b>{len(persons)}</b> people labeled "
            f"({with_face} with face box) · <b>{no_person}</b> images with no person"
        )

        rows = []
        for attr, title, names in (("gender", "Gender", GENDER_LABELS),
                                   ("age", "Age group", AGE_LABELS),
                                   ("gaze", "Eye direction", GAZE_LABELS)):
            cnt = Counter(getattr(p, attr) for p in persons)
            for key, label in names.items():
                rows.append((title, label, cnt.get(key, 0)))
        self.balance.setRowCount(len(rows))
        for r, (a, v, n) in enumerate(rows):
            self.balance.setItem(r, 0, QTableWidgetItem(a))
            self.balance.setItem(r, 1, QTableWidgetItem(v))
            it = QTableWidgetItem(str(n))
            it.setTextAlignment(Qt.AlignCenter)
            self.balance.setItem(r, 2, it)

    def import_images(self):
        d = QFileDialog.getExistingDirectory(self, "Choose a folder of images to import")
        if not d:
            return
        n = self.ws.import_images(d)
        QMessageBox.information(self, "Import finished", f"Copied {n} image(s) into the pool.")
        self.refresh()

    def export(self):
        if not self.ws.all_labels(only_complete=True):
            QMessageBox.information(self, "Nothing to export", "No images have been finished yet.")
            return
        d = QFileDialog.getExistingDirectory(self, "Choose a folder to export into")
        if not d:
            return
        res = export_all(self.ws, d)
        QMessageBox.information(
            self, "Export finished",
            f"Exported {res['count']} finished images to:\n{d}\n\n"
            "• annotations_coco.json — boxes with gender, age, eye direction\n"
            "• yolo/ — person + face detection dataset (80/20 train/val)\n"
            "• crops/ — body and face crops with attributes.csv")

    def closeEvent(self, ev):
        self.closed.emit()
        super().closeEvent(ev)
