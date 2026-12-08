"""Image canvas: shows the image and lets the labeler draw, select, move and resize boxes."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QGraphicsPixmapItem, QGraphicsRectItem, QGraphicsScene, QGraphicsSimpleTextItem,
    QGraphicsView,
)

from . import theme
from .storage import ImageLabel, Person

MIN_BOX = 4  # image px


def _rect(box) -> QRectF:
    return QRectF(box[0], box[1], box[2], box[3])


def _box(r: QRectF) -> list[float]:
    r = r.normalized()
    return [round(r.x(), 1), round(r.y(), 1), round(r.width(), 1), round(r.height(), 1)]


class Canvas(QGraphicsView):
    changed = Signal()             # boxes changed
    selection_changed = Signal(int)
    mode_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.Antialiasing)
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setBackgroundBrush(QBrush(QColor("#1e1e1e")))
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

        self.label: ImageLabel | None = None
        self.selected = -1
        self.mode = "body"  # or "face"
        self._pix_item: QGraphicsPixmapItem | None = None
        self._img_rect = QRectF()
        self._user_zoomed = False  # keep fitting to the window until the labeler zooms

        self._drag = None        # ("draw"|"move"|"resize"|"pan", data)
        self._start = QPointF()
        self._temp: QGraphicsRectItem | None = None

    # ---------- public ----------
    def set_image(self, pixmap: QPixmap, label: ImageLabel):
        self.scene().clear()
        self._temp = None
        self._pix_item = self.scene().addPixmap(pixmap)
        self._img_rect = QRectF(pixmap.rect())
        self.scene().setSceneRect(self._img_rect)
        self.label = label
        self._user_zoomed = False
        self.selected = 0 if label.persons else -1
        self.redraw()
        self.fit()
        self.selection_changed.emit(self.selected)

    def fit(self):
        self._user_zoomed = False
        if self._pix_item:
            self.fitInView(self._img_rect, Qt.KeepAspectRatio)

    def set_mode(self, mode: str):
        self.mode = mode
        self.mode_changed.emit(mode)
        self.viewport().setCursor(Qt.CrossCursor)

    def select(self, idx: int):
        if not self.label:
            return
        self.selected = idx if 0 <= idx < len(self.label.persons) else -1
        self.redraw()
        self.selection_changed.emit(self.selected)

    def delete_selected(self):
        if self.label and 0 <= self.selected < len(self.label.persons):
            del self.label.persons[self.selected]
            self.selected = min(self.selected, len(self.label.persons) - 1)
            self.redraw()
            self.changed.emit()
            self.selection_changed.emit(self.selected)

    def remove_face_of_selected(self):
        if self.label and 0 <= self.selected < len(self.label.persons):
            self.label.persons[self.selected].face = None
            self.redraw()
            self.changed.emit()

    # ---------- drawing ----------
    def redraw(self):
        sc = self.scene()
        for it in list(sc.items()):
            if it is not self._pix_item and it is not self._temp:
                sc.removeItem(it)
        if not self.label:
            return
        for i, p in enumerate(self.label.persons):
            sel = i == self.selected
            for kind, box in (("body", p.body), ("face", p.face)):
                if not box:
                    continue
                color = theme.BODY_COLOR if kind == "body" else theme.FACE_COLOR
                if sel:
                    color = theme.SELECTED_COLOR
                pen = QPen(color, theme.BOX_WIDTH + (1 if sel else 0))
                pen.setCosmetic(True)
                if kind == "face":
                    pen.setStyle(Qt.DashLine)
                item = sc.addRect(_rect(box), pen)
                if sel:
                    fill = QColor(color)
                    fill.setAlpha(40)
                    item.setBrush(QBrush(fill))
            anchor = p.body or p.face
            if anchor:
                tag_color = theme.SELECTED_COLOR if sel else (
                    theme.BODY_COLOR if p.is_complete() else theme.INCOMPLETE_COLOR)
                t = QGraphicsSimpleTextItem(f" {i + 1}{'' if p.is_complete() else ' !'} ")
                t.setBrush(QBrush(QColor("white")))
                t.setFlag(QGraphicsSimpleTextItem.ItemIgnoresTransformations)
                t.setPos(anchor[0], anchor[1])
                bg = QGraphicsRectItem(t.boundingRect())
                bg.setBrush(QBrush(tag_color))
                bg.setPen(QPen(Qt.NoPen))
                bg.setFlag(QGraphicsRectItem.ItemIgnoresTransformations)
                bg.setPos(anchor[0], anchor[1])
                sc.addItem(bg)
                sc.addItem(t)

    # ---------- hit testing ----------
    def _tol(self) -> float:
        s = self.transform().m11() or 1.0
        return theme.HANDLE_PX / s

    def _edges_hit(self, r: QRectF, pt: QPointF) -> tuple[bool, bool, bool, bool] | None:
        t = self._tol()
        if not r.adjusted(-t, -t, t, t).contains(pt):
            return None
        left = abs(pt.x() - r.left()) <= t
        right = abs(pt.x() - r.right()) <= t
        top = abs(pt.y() - r.top()) <= t
        bottom = abs(pt.y() - r.bottom()) <= t
        if left or right or top or bottom:
            return (left, top, right, bottom)
        return None

    def _hit_box(self, pt: QPointF):
        """Smallest box under pt -> (person_idx, kind)."""
        if not self.label:
            return None
        best, best_area = None, None
        for i, p in enumerate(self.label.persons):
            for kind, box in (("body", p.body), ("face", p.face)):
                if box and _rect(box).contains(pt):
                    a = box[2] * box[3]
                    if best_area is None or a < best_area:
                        best, best_area = (i, kind), a
        return best

    def _selected_box(self):
        """The selected person's box of the current kind (body/face), or None."""
        if not self.label or not (0 <= self.selected < len(self.label.persons)):
            return None
        return getattr(self.label.persons[self.selected], self.mode)

    def _resize_hit(self, pt: QPointF):
        """Edge of the selected person's current-kind box under pt -> (kind, edges)."""
        box = self._selected_box()
        if box:
            e = self._edges_hit(_rect(box), pt)
            if e:
                return self.mode, e
        return None

    def _move_hit(self, pt: QPointF) -> bool:
        box = self._selected_box()
        return bool(box) and _rect(box).contains(pt)

    # ---------- mouse ----------
    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if not self._user_zoomed:
            self.fit()

    MIN_ZOOM, MAX_ZOOM = 0.05, 20.0

    def zoom_by(self, factor: float, anchor_under_mouse: bool = True):
        """Zoom by `factor`, kept between MIN_ZOOM and MAX_ZOOM."""
        if not self._pix_item:
            return
        cur = self.transform().m11() or 1.0
        factor = max(self.MIN_ZOOM / cur, min(self.MAX_ZOOM / cur, factor))
        self._user_zoomed = True
        old = self.transformationAnchor()
        if not anchor_under_mouse:
            self.setTransformationAnchor(QGraphicsView.AnchorViewCenter)
        self.scale(factor, factor)
        self.setTransformationAnchor(old)

    def zoom_in(self):
        self.zoom_by(1.25, anchor_under_mouse=False)

    def zoom_out(self):
        self.zoom_by(1 / 1.25, anchor_under_mouse=False)

    def wheelEvent(self, ev):
        trackpad = not ev.pixelDelta().isNull()
        zoom_mod = ev.modifiers() & (Qt.ControlModifier | Qt.MetaModifier)
        if trackpad and not zoom_mod:
            # two-finger scroll on a trackpad moves around the image
            super().wheelEvent(ev)
            return
        dy = ev.angleDelta().y() or ev.pixelDelta().y()
        if dy == 0:
            return
        # mouse wheel, or Cmd/Ctrl + scroll: zoom smoothly in proportion to the scroll
        self.zoom_by(1.0015 ** dy)

    def viewportEvent(self, ev):
        # trackpad pinch (macOS native zoom gesture)
        if ev.type() == QEvent.NativeGesture and ev.gestureType() == Qt.ZoomNativeGesture:
            self.zoom_by(1.0 + ev.value())
            return True
        return super().viewportEvent(ev)

    def mousePressEvent(self, ev):
        if not self.label:
            return
        if ev.button() in (Qt.RightButton, Qt.MiddleButton):
            self._drag = ("pan", ev.position())
            self.viewport().setCursor(Qt.ClosedHandCursor)
            return
        if ev.button() != Qt.LeftButton:
            return
        pt = self._clamp(self.mapToScene(ev.position().toPoint()))
        self._start = pt
        rh = self._resize_hit(pt)
        if rh:
            kind, edges = rh
            self._drag = ("resize", (self.selected, kind, edges))
            return
        if self._move_hit(pt) and not (ev.modifiers() & Qt.ShiftModifier):
            box = getattr(self.label.persons[self.selected], self.mode)
            self._drag = ("move", (self.selected, self.mode, list(box)))
            return
        # Otherwise start drawing a new box. A click without dragging selects the
        # person under the pointer instead (see mouseReleaseEvent).
        self._drag = ("draw", self._hit_box(pt))
        color = theme.BODY_COLOR if self.mode == "body" else theme.FACE_COLOR
        pen = QPen(color, theme.BOX_WIDTH)
        pen.setCosmetic(True)
        pen.setStyle(Qt.DashLine)
        self._temp = self.scene().addRect(QRectF(pt, pt), pen)

    def mouseMoveEvent(self, ev):
        if not self._drag:
            self._update_cursor(self.mapToScene(ev.position().toPoint()))
            return
        kind, data = self._drag
        if kind == "pan":
            d = ev.position() - data
            self._drag = ("pan", ev.position())
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(d.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(d.y()))
            return
        pt = self._clamp(self.mapToScene(ev.position().toPoint()))
        if kind == "draw" and self._temp:
            self._temp.setRect(QRectF(self._start, pt).normalized())
        elif kind == "move":
            i, bkind, orig = data
            dx, dy = pt.x() - self._start.x(), pt.y() - self._start.y()
            r = QRectF(orig[0] + dx, orig[1] + dy, orig[2], orig[3])
            r.moveLeft(min(max(r.left(), 0), self._img_rect.width() - r.width()))
            r.moveTop(min(max(r.top(), 0), self._img_rect.height() - r.height()))
            setattr(self.label.persons[i], bkind, _box(r))
            self.redraw()
        elif kind == "resize":
            i, bkind, (l, t, rgt, b) = data
            r = _rect(getattr(self.label.persons[i], bkind))
            if l:
                r.setLeft(pt.x())
            if rgt:
                r.setRight(pt.x())
            if t:
                r.setTop(pt.y())
            if b:
                r.setBottom(pt.y())
            setattr(self.label.persons[i], bkind, _box(r))
            self.redraw()

    def mouseReleaseEvent(self, ev):
        if not self._drag:
            return
        kind, data = self._drag
        self._drag = None
        self.viewport().setCursor(Qt.CrossCursor)
        if kind == "draw" and self._temp:
            r = self._temp.rect().normalized()
            self.scene().removeItem(self._temp)
            self._temp = None
            if r.width() >= MIN_BOX and r.height() >= MIN_BOX:
                self._add_box(_box(r))
            elif data is not None:
                self.select(data[0])
        elif kind in ("move", "resize"):
            self.changed.emit()

    def _add_box(self, box: list[float]):
        persons = self.label.persons
        sel = persons[self.selected] if 0 <= self.selected < len(persons) else None
        target = None
        if self.mode == "body":
            if sel and not sel.body:
                target = self.selected
            else:
                persons.append(Person(body=box))
                target = len(persons) - 1
            persons[target].body = box
        else:
            if sel and not sel.face:
                target = self.selected
            else:
                # attach to a body (without a face) that contains the face centre
                c = _rect(box).center()
                for i, p in enumerate(persons):
                    if p.body and not p.face and _rect(p.body).contains(c):
                        target = i
                        break
                if target is None:
                    persons.append(Person())
                    target = len(persons) - 1
            persons[target].face = box
            self.set_mode("body")  # faces are added one at a time; go back to body boxes
        self.label.no_person = False
        self.selected = target
        self.redraw()
        self.changed.emit()
        self.selection_changed.emit(self.selected)

    def _clamp(self, pt: QPointF) -> QPointF:
        return QPointF(min(max(pt.x(), 0), self._img_rect.width()),
                       min(max(pt.y(), 0), self._img_rect.height()))

    def _update_cursor(self, pt: QPointF):
        rh = self._resize_hit(pt)
        if rh:
            l, t, r, b = rh[1]
            if (l and t) or (r and b):
                cur = Qt.SizeFDiagCursor
            elif (r and t) or (l and b):
                cur = Qt.SizeBDiagCursor
            elif l or r:
                cur = Qt.SizeHorCursor
            else:
                cur = Qt.SizeVerCursor
        elif self._move_hit(pt):
            cur = Qt.SizeAllCursor
        elif self._hit_box(pt):
            cur = Qt.PointingHandCursor
        else:
            cur = Qt.CrossCursor
        self.viewport().setCursor(cur)
