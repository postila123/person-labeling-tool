"""The labeling window: one image at a time from the labeler's batch of 100."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QGroupBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QMainWindow, QMessageBox, QProgressBar, QPushButton, QRadioButton, QVBoxLayout, QWidget,
)

from . import theme
from .canvas import Canvas
from .storage import (
    AGE_LABELS, AGES, GAZE_LABELS, GAZES, GENDER_LABELS, GENDERS, ImageLabel, Workspace,
)

GENDER_KEYS = {"male": "M", "female": "F", "other": "O", "cant_tell": "U"}
AGE_KEYS = {"child": "1", "teen": "2", "young_adult": "3", "adult": "4", "senior": "5",
            "cant_tell": "6"}
GAZE_KEYS = {"toward": "T", "away": "A", "cant_tell": "C"}

HELP_TEXT = (
    "<b>Draw:</b> Z body box · X face box · click a box to select it<br>"
    "<b>Edit:</b> drag inside the selected box to move · drag its edge to resize<br>"
    "<b>Gender:</b> M F O · U can't tell<br>"
    "<b>Age:</b> 1–5 · 6 can't tell<br>"
    "<b>Eyes:</b> T toward · A away · C can't tell<br>"
    "<b>People:</b> Tab next · Del delete<br>"
    "<b>Image:</b> → / D next · ← / S previous · N no person<br>"
    "<b>Zoom:</b> + / − keys · pinch on trackpad · mouse wheel · 0 fit<br>"
    "<b>Move around:</b> two-finger scroll · right-drag"
)


class AttrGroup(QGroupBox):
    """A titled set of radio buttons for one attribute."""
    picked = Signal(str, str)  # attr, value

    def __init__(self, title, attr, values, labels, keys):
        super().__init__(title)
        self.attr = attr
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QRadioButton] = {}
        lay = QVBoxLayout(self)
        lay.setSpacing(theme.SPACE_S)
        for v in values:
            b = QRadioButton(f"{labels[v]}   [{keys[v]}]")
            b.setFocusPolicy(Qt.NoFocus)
            self.group.addButton(b)
            self.buttons[v] = b
            b.clicked.connect(lambda _=False, v=v: self.picked.emit(self.attr, v))
            lay.addWidget(b)

    def show_value(self, value):
        self.group.setExclusive(False)
        for v, b in self.buttons.items():
            b.setChecked(v == value)
        self.group.setExclusive(True)


class LabelWindow(QMainWindow):
    closed = Signal()

    def __init__(self, ws: Workspace, labeler: str, images: list[str]):
        super().__init__()
        self.ws = ws
        self.labeler = labeler
        self.images = images
        self.idx = 0
        self.label: ImageLabel | None = None
        self.setWindowTitle(f"Labeling — {labeler}")
        self.resize(1400, 900)
        self._build()
        self._shortcuts()
        start = next((i for i, n in enumerate(images) if not ws.is_done(n)), 0)
        self.load(start)

    # ---------- UI ----------
    def _build(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(theme.SPACE_M, theme.SPACE_M, theme.SPACE_M, theme.SPACE_M)
        root.setSpacing(theme.SPACE_M)

        left = QVBoxLayout()
        top = QHBoxLayout()
        self.pos_label = QLabel()
        self.progress = QProgressBar()
        self.progress.setMaximum(len(self.images))
        self.progress.setFormat("%v / %m done")
        self.body_btn = QPushButton("Body box [Z]")
        self.face_btn = QPushButton("Face box [X]")
        for b in (self.body_btn, self.face_btn):
            b.setCheckable(True)
            b.setFocusPolicy(Qt.NoFocus)
        mode_group = QButtonGroup(self)
        mode_group.addButton(self.body_btn)
        mode_group.addButton(self.face_btn)
        self.body_btn.setChecked(True)
        self.body_btn.clicked.connect(lambda: self.set_mode("body"))
        self.face_btn.clicked.connect(lambda: self.set_mode("face"))
        zin_btn = QPushButton("Zoom in [+]")
        zout_btn = QPushButton("Zoom out [−]")
        for b in (zin_btn, zout_btn):
            b.setFocusPolicy(Qt.NoFocus)
        zin_btn.clicked.connect(lambda: self.canvas.zoom_in())
        zout_btn.clicked.connect(lambda: self.canvas.zoom_out())
        fit_btn = QPushButton("Fit [0]")
        fit_btn.setFocusPolicy(Qt.NoFocus)
        fit_btn.clicked.connect(lambda: self.canvas.fit())
        top.addWidget(self.pos_label)
        top.addWidget(self.progress, 1)
        top.addWidget(self.body_btn)
        top.addWidget(self.face_btn)
        top.addWidget(zin_btn)
        top.addWidget(zout_btn)
        top.addWidget(fit_btn)
        left.addLayout(top)

        self.canvas = Canvas()
        self.canvas.changed.connect(self.on_changed)
        self.canvas.selection_changed.connect(self.on_selection)
        self.canvas.mode_changed.connect(
            lambda m: (self.body_btn if m == "body" else self.face_btn).setChecked(True))
        left.addWidget(self.canvas, 1)
        self.file_label = QLabel()
        self.file_label.setStyleSheet(f"color: {theme.MUTED_TEXT};")
        left.addWidget(self.file_label)
        root.addLayout(left, 1)

        side = QWidget()
        side.setFixedWidth(theme.SIDE_PANEL_WIDTH)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(theme.SPACE_M)

        sl.addWidget(QLabel("<b>People in this image</b>"))
        self.person_list = QListWidget()
        self.person_list.setMaximumHeight(130)
        self.person_list.setFocusPolicy(Qt.NoFocus)
        self.person_list.currentRowChanged.connect(self._list_selected)
        sl.addWidget(self.person_list)

        self.no_person = QCheckBox("No person in this image   [N]")
        self.no_person.setFocusPolicy(Qt.NoFocus)
        self.no_person.clicked.connect(self.toggle_no_person)
        sl.addWidget(self.no_person)

        self.attr_box = QWidget()
        al = QVBoxLayout(self.attr_box)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(theme.SPACE_M)
        self.sel_title = QLabel()
        al.addWidget(self.sel_title)
        self.g_gender = AttrGroup("Gender", "gender", GENDERS, GENDER_LABELS, GENDER_KEYS)
        self.g_age = AttrGroup("Age group", "age", AGES, AGE_LABELS, AGE_KEYS)
        self.g_gaze = AttrGroup("Eye direction", "gaze", GAZES, GAZE_LABELS, GAZE_KEYS)
        for g in (self.g_gender, self.g_age, self.g_gaze):
            g.picked.connect(self.set_attr)
            al.addWidget(g)
        row = QHBoxLayout()
        rm_face = QPushButton("Remove face box")
        rm_face.setFocusPolicy(Qt.NoFocus)
        rm_face.clicked.connect(lambda: self.canvas.remove_face_of_selected())
        rm_person = QPushButton("Delete person [Del]")
        rm_person.setFocusPolicy(Qt.NoFocus)
        rm_person.clicked.connect(lambda: self.canvas.delete_selected())
        row.addWidget(rm_face)
        row.addWidget(rm_person)
        al.addLayout(row)
        sl.addWidget(self.attr_box)

        self.status = QLabel()
        self.status.setWordWrap(True)
        sl.addWidget(self.status)
        sl.addStretch(1)

        help_lbl = QLabel(HELP_TEXT)
        help_lbl.setWordWrap(True)
        help_lbl.setStyleSheet(f"color: {theme.MUTED_TEXT};")
        sl.addWidget(help_lbl)

        nav = QHBoxLayout()
        self.prev_btn = QPushButton("← Previous")
        self.next_btn = QPushButton("Next →")
        for b in (self.prev_btn, self.next_btn):
            b.setFocusPolicy(Qt.NoFocus)
        self.prev_btn.clicked.connect(lambda: self.go(-1))
        self.next_btn.clicked.connect(lambda: self.go(1))
        nav.addWidget(self.prev_btn)
        nav.addWidget(self.next_btn)
        sl.addLayout(nav)
        jump = QPushButton("Go to next unfinished")
        jump.setFocusPolicy(Qt.NoFocus)
        jump.clicked.connect(self.next_unfinished)
        sl.addWidget(jump)
        root.addWidget(side)

    def _shortcuts(self):
        def sc(key, fn):
            s = QShortcut(QKeySequence(key), self)
            s.setContext(Qt.WindowShortcut)
            s.activated.connect(fn)

        sc("Z", lambda: self.set_mode("body"))
        sc("X", lambda: self.set_mode("face"))
        sc("0", lambda: self.canvas.fit())
        for key in ("+", "=", "Ctrl+=", "Ctrl++"):
            sc(key, lambda: self.canvas.zoom_in())
        for key in ("-", "Ctrl+-"):
            sc(key, lambda: self.canvas.zoom_out())
        sc("N", lambda: self.toggle_no_person(not self.no_person.isChecked()))
        sc("Tab", self.next_person)
        sc("Delete", lambda: self.canvas.delete_selected())
        sc("Backspace", lambda: self.canvas.delete_selected())
        for key in ("Right", "D"):
            sc(key, lambda: self.go(1))
        for key in ("Left", "S"):
            sc(key, lambda: self.go(-1))
        for v, k in GENDER_KEYS.items():
            sc(k, lambda v=v: self.set_attr("gender", v))
        for v, k in AGE_KEYS.items():
            sc(k, lambda v=v: self.set_attr("age", v))
        for v, k in GAZE_KEYS.items():
            sc(k, lambda v=v: self.set_attr("gaze", v))

    # ---------- image loading ----------
    def load(self, idx: int):
        self.idx = max(0, min(idx, len(self.images) - 1))
        name = self.images[self.idx]
        pix = QPixmap(str(self.ws.image_path(name)))
        self.label = self.ws.load_label(name)
        self.label.width, self.label.height = pix.width(), pix.height()
        self.canvas.set_image(pix, self.label)
        self.file_label.setText(name if not pix.isNull() else f"{name} — could not open this image")
        self.refresh()

    def save(self):
        if self.label:
            self.label.labeler = self.labeler
            self.ws.save_label(self.label)

    # ---------- actions ----------
    def set_mode(self, mode):
        self.canvas.set_mode(mode)

    def set_attr(self, attr, value):
        if not self.label or not (0 <= self.canvas.selected < len(self.label.persons)):
            self.flash("Select a person first: click a box or draw a body box.")
            return
        setattr(self.label.persons[self.canvas.selected], attr, value)
        self.on_changed()
        self.canvas.redraw()

    def toggle_no_person(self, checked):
        if not self.label:
            return
        if checked and self.label.persons:
            r = QMessageBox.question(
                self, "No person",
                f"Remove the {len(self.label.persons)} box(es) on this image and mark it as having no person?")
            if r != QMessageBox.Yes:
                self.no_person.setChecked(False)
                return
            self.label.persons.clear()
            self.canvas.select(-1)
            self.canvas.redraw()
        self.label.no_person = bool(checked)
        self.on_changed()

    def next_person(self):
        if self.label and self.label.persons:
            self.canvas.select((self.canvas.selected + 1) % len(self.label.persons))

    def _list_selected(self, row):
        if row != self.canvas.selected and row >= 0:
            self.canvas.select(row)

    def go(self, step):
        self.save()
        nxt = self.idx + step
        if nxt >= len(self.images):
            self.check_finished(at_end=True)
            return
        if nxt < 0:
            return
        self.load(nxt)

    def next_unfinished(self):
        self.save()
        n = len(self.images)
        for k in range(1, n + 1):
            j = (self.idx + k) % n
            if not self.ws.is_done(self.images[j]):
                self.load(j)
                return
        self.check_finished(at_end=True)

    def check_finished(self, at_end=False):
        left = sum(1 for n in self.images if not self.ws.is_done(n))
        if left:
            if at_end:
                self.flash(f"This is the last image. {left} image(s) still need labels — "
                           "use “Go to next unfinished”.")
            return
        r = QMessageBox.question(
            self, "Batch finished",
            f"All {len(self.images)} images are labeled. Thank you!\n\nStart another batch?")
        if r == QMessageBox.Yes:
            new = self.ws.new_batch(self.labeler)
            if not new:
                QMessageBox.information(self, "No images left",
                                        "There are no unassigned images left in the pool.")
                self.close()
                return
            self.images = new
            self.progress.setMaximum(len(new))
            self.load(0)
        else:
            self.close()

    # ---------- refresh ----------
    def on_changed(self):
        self.save()
        self.refresh()

    def on_selection(self, idx):
        self.refresh()

    def flash(self, text):
        self.status.setText(f"<span style='color:{theme.WARN_TEXT}'>{text}</span>")

    def refresh(self):
        lab = self.label
        if not lab:
            return
        done = sum(1 for n in self.images if self.ws.is_done(n))
        self.progress.setValue(done)
        self.pos_label.setText(f"Image {self.idx + 1} / {len(self.images)}")
        self.prev_btn.setEnabled(self.idx > 0)

        self.person_list.blockSignals(True)
        self.person_list.clear()
        for i, p in enumerate(lab.persons):
            missing = [n for n, v in (("body box", p.body), ("gender", p.gender),
                                      ("age", p.age), ("eyes", p.gaze)) if not v]
            face = "" if p.face else " · no face box"
            text = f"Person {i + 1}: " + ("done" if not missing else "needs " + ", ".join(missing)) + face
            it = QListWidgetItem(text)
            it.setForeground(Qt.darkGreen if not missing else Qt.red)
            self.person_list.addItem(it)
        self.person_list.setCurrentRow(self.canvas.selected)
        self.person_list.blockSignals(False)

        self.no_person.setChecked(lab.no_person)
        sel = self.canvas.selected
        has_sel = 0 <= sel < len(lab.persons)
        self.attr_box.setEnabled(has_sel)
        if has_sel:
            p = lab.persons[sel]
            self.sel_title.setText(f"<b>Person {sel + 1}</b>")
            self.g_gender.show_value(p.gender)
            self.g_age.show_value(p.age)
            self.g_gaze.show_value(p.gaze)
        else:
            self.sel_title.setText("<b>No person selected</b>")
            for g in (self.g_gender, self.g_age, self.g_gaze):
                g.show_value(None)

        if lab.is_complete():
            self.status.setText(f"<span style='color:{theme.OK_TEXT}'>This image is done.</span>")
        elif not lab.persons and not lab.no_person:
            self.status.setText("Draw a body box around each person, "
                                "or mark “No person in this image”.")
        else:
            self.status.setText(f"<span style='color:{theme.WARN_TEXT}'>"
                                "Some people still need a body box, gender, age or eye direction."
                                "</span>")

    def closeEvent(self, ev):
        self.save()
        self.closed.emit()
        super().closeEvent(ev)
