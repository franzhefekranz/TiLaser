"""Arbeitsfläche: Bett, Objekte (verschiebbar), Werkzeugweg-Vorschau.

Szenenkoordinaten = mm, Y nach unten (Qt). Modell: Y nach oben -> y_scene = -y_mm.
"""
from __future__ import annotations

from contextlib import contextmanager

import numpy as np
from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import (QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPainterPathStroker, QPen,
                         QTransform)
from PyQt6.QtWidgets import (QGraphicsItem, QGraphicsPathItem, QGraphicsRectItem, QGraphicsScene,
                             QGraphicsSimpleTextItem, QGraphicsTextItem, QGraphicsView, QWidget)

from ..core.model import Item, Project
from ..core.geometry import BezPath as _BezPath
from ..core.geometry import apply_matrix as g_apply
from ..core.geometry import ortho_point


def g_bez_from_points(pts, closed):
    return _BezPath.from_points(pts, closed)

from ..core.raster import preview_image


def _cosmetic(color: QColor, width: float = 1.0, style=Qt.PenStyle.SolidLine) -> QPen:
    pen = QPen(color, width)
    pen.setCosmetic(True)
    pen.setStyle(style)
    return pen


def rubber_mode(x_start, x_now):
    """Auswahlrahmen nach rechts gezogen (von links oben): nur ganz umschlossene Objekte.
    Nach links gezogen (von rechts unten): alle berührten Objekte."""
    if x_now >= x_start:
        return Qt.ItemSelectionMode.ContainsItemShape
    return Qt.ItemSelectionMode.IntersectsItemShape


class ItemGraphic(QGraphicsItem):
    """Darstellung eines Modell-Objekts. Lokale Koordinaten = (x, -y) der Modellpfade."""

    def __init__(self, item: Item, project: Project, on_moved, snap_fn=None):
        super().__init__()
        self.snap_fn = snap_fn
        self.item = item
        self.project = project
        self.on_moved = on_moved
        self._paths: list[tuple[str, QPainterPath, bool, bool]] = []
        self._qimage: QImage | None = None
        self._img_buf = None
        self._rect = QRectF()
        self._syncing = False
        self.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsMovable
                      | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
                      | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)
        self.rebuild()
        self.sync_from_model()

    def rebuild(self):
        """Pfade/Bild neu aufbauen (nach Ebenen- oder Geometrieänderung)."""
        self.prepareGeometryChange()
        it = self.item
        self._paths = []
        if it.kind == "raster":
            layer = self.project.layer(it.layer_id)
            if layer is not None and it.image is not None:
                img = preview_image(it.image, it.img_w, it.img_h, layer.interval, layer.dither,
                                    layer.threshold, layer.invert, 600, layer.brightness, layer.contrast,
                                    layer.gamma)
            else:
                img = it.image
            self._img_buf = np.ascontiguousarray(img)
            h, w = self._img_buf.shape
            self._qimage = QImage(self._img_buf.data, w, h, w, QImage.Format.Format_Grayscale8).copy()
            self._rect = QRectF(-it.img_w / 2, -it.img_h / 2, it.img_w, it.img_h)
        else:
            by_layer: dict[str, QPainterPath] = {}
            for vp in it.paths:
                pp = by_layer.setdefault(vp.layer_id, QPainterPath())
                bez = vp.poly.bez
                if bez is not None and len(bez.anchors) >= 2:
                    a0 = bez.anchors[0]
                    pp.moveTo(a0[0], -a0[1])
                    for i in range(bez.n_segments()):
                        p0, c1, c2, p1 = bez.segment(i)
                        if bez.is_line(i):
                            pp.lineTo(p1[0], -p1[1])
                        else:
                            pp.cubicTo(c1[0], -c1[1], c2[0], -c2[1], p1[0], -p1[1])
                    if bez.closed:
                        pp.closeSubpath()
                    continue
                pts = vp.poly.loop_pts()
                pp.moveTo(pts[0][0], -pts[0][1])
                for x, y in pts[1:]:
                    pp.lineTo(x, -y)
            for lid, pp in by_layer.items():
                layer = self.project.layer(lid)
                color = layer.color if layer else "#000000"
                filled = bool(layer and layer.mode in ("fill", "offset", "raster"))
                out = bool(layer and layer.output)
                pp.setFillRule(Qt.FillRule.OddEvenFill)
                self._paths.append((color, pp, filled, out))
            r = QRectF()
            for _, pp, _, _ in self._paths:
                r = r.united(pp.boundingRect())
            self._rect = r
        self.update()

    def sync_from_model(self):
        it = self.item
        self._syncing = True
        self.setTransform(QTransform.fromScale(-1, 1) if it.mirror_x else QTransform())
        self.setRotation(-it.rotation)
        self.setScale(it.scale)
        self.setPos(it.x, -it.y)
        self._syncing = False

    def boundingRect(self) -> QRectF:
        m = 1.0 / max(self.item.scale, 1e-6)
        return self._rect.adjusted(-m, -m, m, m)

    def paint(self, painter: QPainter, option, widget=None):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self.item.kind == "raster" and self._qimage is not None:
            layer = self.project.layer(self.item.layer_id)
            if layer is not None and not layer.output:
                painter.setOpacity(0.3)
            painter.drawImage(self._rect, self._qimage)
            painter.setOpacity(1.0)
            painter.setPen(_cosmetic(QColor(layer.color if layer else "#888"), 1, Qt.PenStyle.DotLine))
            painter.drawRect(self._rect)
        for color, pp, filled, out in self._paths:
            c = QColor(color)
            if not out:
                c.setAlpha(70)
            painter.setPen(_cosmetic(c, 1.2))
            if filled:
                fc = QColor(c)
                fc.setAlpha(60 if out else 20)
                painter.setBrush(QBrush(fc))
            else:
                painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(pp)
        if self.isSelected():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(_cosmetic(QColor("#1976d2"), 1, Qt.PenStyle.DashLine))
            painter.drawRect(self._rect)

    def itemChange(self, change, value):
        if (change == QGraphicsItem.GraphicsItemChange.ItemPositionChange and not self._syncing
                and self.snap_fn is not None):
            return self.snap_fn(self, value)
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged and not self._syncing:
            p = self.pos()
            self.item.x, self.item.y = p.x(), -p.y()
            self.on_moved(self.item)
        return super().itemChange(change, value)


class SelectionOverlay(QGraphicsItem):
    """Auswahlrahmen mit Anfassern: Ecken = proportional skalieren, Kreis oben = drehen."""
    HANDLE_PX = 7
    ROT_PX = 22

    def __init__(self, view):
        super().__init__()
        self.view = view
        self.bb = None          # Welt-Box (x0, y0, x1, y1)
        self.setZValue(50)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)

    def set_bbox(self, bb):
        self.prepareGeometryChange()
        self.bb = bb
        self.setVisible(bb is not None)
        self.update()

    def _px(self):
        return 1.0 / max(self.view.transform().m11(), 1e-6)

    def scene_rect(self):
        x0, y0, x1, y1 = self.bb
        return QRectF(x0, -y1, x1 - x0, y1 - y0)

    def handles(self):
        """{'name': (Szenenpunkt QPointF, Ankerpunkt in Weltkoordinaten)}"""
        x0, y0, x1, y1 = self.bb
        h = {"bl": (QPointF(x0, -y0), (x1, y1)), "br": (QPointF(x1, -y0), (x0, y1)),
             "tl": (QPointF(x0, -y1), (x1, y0)), "tr": (QPointF(x1, -y1), (x0, y0))}
        h["rot"] = (QPointF((x0 + x1) / 2, -y1 - self.ROT_PX * self._px()), ((x0 + x1) / 2, (y0 + y1) / 2))
        return h

    def hit(self, scene_pt):
        if self.bb is None or not self.isVisible():
            return None
        tol = (self.HANDLE_PX + 3) * self._px()
        for name, (pt, anchor) in self.handles().items():
            if abs(pt.x() - scene_pt.x()) <= tol and abs(pt.y() - scene_pt.y()) <= tol:
                return name, anchor
        return None

    def boundingRect(self):
        if self.bb is None:
            return QRectF()
        m = (self.ROT_PX + self.HANDLE_PX * 2) * self._px()
        return self.scene_rect().adjusted(-m, -m, m, m)

    def paint(self, painter, option, widget=None):
        if self.bb is None:
            return
        px = self._px()
        r = self.scene_rect()
        painter.setPen(_cosmetic(QColor("#1976d2"), 1, Qt.PenStyle.DashLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(r)
        hs = self.HANDLE_PX * px
        painter.setPen(_cosmetic(QColor("#1976d2"), 1))
        painter.setBrush(QColor("white"))
        hd = self.handles()
        for name, (pt, _) in hd.items():
            if name == "rot":
                painter.drawLine(QPointF(pt.x(), r.top()), pt)
                painter.drawEllipse(pt, hs * 0.8, hs * 0.8)
            else:
                painter.drawRect(QRectF(pt.x() - hs / 2, pt.y() - hs / 2, hs, hs))


class Ruler(QWidget):
    """Lineal am oberen (orient "h", misst x) bzw. linken Rand (orient "v", misst y) der Zeichenfläche.
    Aus dem Lineal herausziehen = neue Hilfslinie (oben: waagrecht, links: senkrecht)."""
    SIZE = 20

    def __init__(self, view, orient: str):
        super().__init__(view)
        self.view, self.orient = view, orient
        self.setCursor(Qt.CursorShape.SplitVCursor if orient == "h" else Qt.CursorShape.SplitHCursor)
        self.setToolTip("Lineal – mit gedrückter Maustaste auf die Zeichenfläche ziehen = neue Hilfslinie")

    def _world0(self):
        sp = self.view.mapToScene(QPoint(0, 0))
        return sp.x() if self.orient == "h" else -sp.y()

    def paintEvent(self, e):
        from ..core.guides import ruler_steps
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#f4f5f7"))
        s = max(self.view.transform().m11(), 1e-9)                       # Pixel je mm
        w0 = self._world0()
        horiz = self.orient == "h"
        length = self.width() if horiz else self.height()
        major, minor = ruler_steps(s)
        sign = 1 if horiz else -1
        w1 = w0 + sign * length / s
        lo, hi = min(w0, w1), max(w0, w1)
        p.setPen(QColor("#7b8594"))
        f = QFont(p.font())
        f.setPointSizeF(7)
        p.setFont(f)
        k = int(np.floor(lo / minor))
        R = self.SIZE
        while k * minor <= hi + 1e-9:
            w = k * minor
            pos = int(round((w - w0) * s * sign))
            is_major = abs(w / major - round(w / major)) < 1e-6
            half = abs((w / major) * 2 - round((w / major) * 2)) < 1e-6
            t = R if is_major else (R * 0.45 if half else R * 0.25)
            if horiz:
                p.drawLine(pos, R, pos, int(R - t))
            else:
                p.drawLine(R, pos, int(R - t), pos)
            if is_major:
                txt = f"{round(w, 3) + 0.0:g}"
                if horiz:
                    p.drawText(pos + 2, 9, txt)
                else:
                    p.save()
                    p.translate(9, pos - 2)
                    p.rotate(-90)
                    p.drawText(0, 0, txt)
                    p.restore()
            k += 1
        m = self.view._mouse_vp
        if m is not None:
            p.setPen(QColor("#d32f2f"))
            if horiz:
                p.drawLine(int(m.x()), 0, int(m.x()), R)
            else:
                p.drawLine(0, int(m.y()), R, int(m.y()))
        p.setPen(QColor("#c5cad3"))
        if horiz:
            p.drawLine(0, R - 1, self.width(), R - 1)
        else:
            p.drawLine(R - 1, 0, R - 1, self.height())
        p.end()

    def _vp_pos(self, e):
        return self.view.viewport().mapFromGlobal(e.globalPosition().toPoint())

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.view._guide_begin(None, "h" if self.orient == "h" else "v", self._vp_pos(e))

    def mouseMoveEvent(self, e):
        if self.view._guide_drag is not None:
            self.view._guide_move(self._vp_pos(e))

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.view._guide_drag is not None:
            self.view._guide_end(self._vp_pos(e))


class LaserCanvas(QGraphicsView):
    selectionChanged = pyqtSignal(list)         # Liste der Item-IDs
    itemMoved = pyqtSignal(str)
    mouseMoved = pyqtSignal(float, float)
    filesDropped = pyqtSignal(list)
    deleteRequested = pyqtSignal()
    contextMenuRequested = pyqtSignal(object)   # globale Position (QPoint)
    aboutToModify = pyqtSignal(str)             # vor einer Änderung (für Rückgängig)
    shapeDrawn = pyqtSignal(str, object)        # Art, Daten (Box bzw. Punktliste)
    nodesEdited = pyqtSignal(str)               # Item-ID nach Knotenbearbeitung
    toolChanged = pyqtSignal(str)
    itemsTransformed = pyqtSignal(list)         # Anfasser: Skalierung/Drehung geändert
    edgesPicked = pyqtSignal(object, object, object)   # Kanten aneinanderlegen: bewegte Kante, Zielkante, Tasten
    edgeStep = pyqtSignal(int)                  # 0 = erste Kante wählen, 1 = Zielkante wählen
    guidesChanged = pyqtSignal()                # Hilfslinie angelegt, verschoben oder gelöscht
    guideEditRequested = pyqtSignal(int)        # Doppelklick auf Hilfslinie (Index)
    statusHint = pyqtSignal(str)                # kurzer Hinweis für die Statuszeile
    measured = pyqtSignal(object)               # Messergebnis (dict, siehe core.guides.measure)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.scene_ = QGraphicsScene(self)
        self.setScene(self.scene_)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setBackgroundBrush(QColor("#e9ecef"))
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.project: Project | None = None
        self.graphics: dict[str, ItemGraphic] = {}
        self._batch = 0                                   # > 0: Sammeländerung, Auswahl-Signal erst am Ende
        self.bed_items = []
        self.toolpath_items = []
        self._pan_start = None
        self.bed_w, self.bed_h = 400.0, 400.0
        self.snap_enabled = False
        self.nudge_steps = (0.1, 1.0, 10.0)   # Pfeiltasten: Strg / ohne / Shift (mm)
        self._burn_count: dict = {}                  # gelaserte Abschnitte -> wie oft
        self._burn_levels: list[list] = [[] for _ in self.BURN_COLORS]
        self._burn_cur = None
        self.burn_visible = True
        self.node_snap = True          # beim Ziehen gegriffenen Knoten an Knoten anderer Teile fangen
        self._grab = None              # laufendes Ziehen mit Knotenfang
        self.snap_step = 1.0
        self._drag = None              # laufende Anfasser-Aktion
        self.overlay = SelectionOverlay(self)
        self.scene_.addItem(self.overlay)
        self.overlay.set_bbox(None)
        self.sim_items = []
        self.tool = "select"
        self._draw = None              # laufende Zeichnung
        self._draw_item = QGraphicsPathItem()
        self._draw_item.setPen(_cosmetic(QColor("#1976d2"), 1.5, Qt.PenStyle.DashLine))
        self._draw_item.setZValue(60)
        self.scene_.addItem(self._draw_item)
        self._node = None              # Knotenbearbeitung: {'gi', 'drag': (pi, vi), 'sel': (pi, vi)}
        self._edge = None              # Kanten aneinanderlegen: {'first': Edge, 'hover': Edge}
        self._edge_hover_item = QGraphicsPathItem()
        self._edge_hover_item.setPen(_cosmetic(QColor("#ff8f00"), 4))
        self._edge_hover_item.setZValue(62)
        self.scene_.addItem(self._edge_hover_item)
        self._edge_first_item = QGraphicsPathItem()
        self._edge_first_item.setPen(_cosmetic(QColor("#1976d2"), 4))
        self._edge_first_item.setZValue(62)
        self.scene_.addItem(self._edge_first_item)
        self._snap_mark = QGraphicsRectItem(-5, -5, 10, 10)          # Markierung des gefangenen Knotens
        self._snap_mark.setPen(_cosmetic(QColor("#ff8f00"), 2))
        self._snap_mark.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
        self._snap_mark.setZValue(63)
        self._snap_mark.setVisible(False)
        self.scene_.addItem(self._snap_mark)
        self._node_item = QGraphicsPathItem()
        self._node_item.setPen(_cosmetic(QColor("#1976d2"), 1))
        self._node_item.setBrush(QColor("white"))
        self._node_item.setZValue(61)
        self.scene_.addItem(self._node_item)
        self._node_sel_item = QGraphicsPathItem()
        self._node_sel_item.setPen(_cosmetic(QColor("#d32f2f"), 1))
        self._node_sel_item.setBrush(QColor("#d32f2f"))
        self._node_sel_item.setZValue(62)
        self.scene_.addItem(self._node_sel_item)
        self.background = None
        self.scene_.selectionChanged.connect(self._on_selection)
        # Lineale, Hilfslinien, Messen
        self._mouse_vp = None
        self.guides_visible = True
        self.guide_snap = True
        self._guide_drag = None        # {"idx": Index oder None (neu), "orient", "pos"}
        self._guide_hover = None
        self.rulers = [Ruler(self, "h"), Ruler(self, "v")]
        self.rulers_visible = True
        self.set_rulers_visible(True)
        self._measure = None           # {"a": (x, y), "b": (x, y), "active": bool}
        self._measure_nodes = None
        self._measure_line = QGraphicsPathItem()
        self._measure_line.setPen(_cosmetic(QColor("#e65100"), 1.5))
        self._measure_line.setZValue(64)
        self.scene_.addItem(self._measure_line)
        self._measure_text = QGraphicsTextItem()
        self._measure_text.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
        self._measure_text.setZValue(65)
        self._measure_text.setVisible(False)
        self.scene_.addItem(self._measure_text)

    # ------------------------------------------------------------ Lineale und Hilfslinien
    def set_rulers_visible(self, on: bool):
        self.rulers_visible = on
        r = Ruler.SIZE if on else 0
        self.setViewportMargins(r, r, 0, 0)
        for ru in self.rulers:
            ru.setVisible(on)
        self._place_rulers()

    def _place_rulers(self):
        vp = self.viewport().geometry()
        r = Ruler.SIZE
        self.rulers[0].setGeometry(QRect(vp.x(), vp.y() - r, vp.width(), r))
        self.rulers[1].setGeometry(QRect(vp.x() - r, vp.y(), r, vp.height()))

    def _update_rulers(self):
        if self.rulers_visible:
            for ru in self.rulers:
                ru.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_rulers()

    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        self._update_rulers()

    @property
    def guides(self) -> list:
        return self.project.guides if self.project is not None else []

    def _guide_tol(self, px: float = 8.0) -> float:
        return px / max(self.transform().m11(), 1e-6)

    def _guide_at(self, vp_pos):
        """Index der Hilfslinie unter dem Mauszeiger (Viewport-Koordinaten) oder None."""
        if not self.guides_visible or not self.guides:
            return None
        sp = self.mapToScene(vp_pos)
        x, y, tol = sp.x(), -sp.y(), self._guide_tol(4)
        best, bd = None, tol
        for i, (o, p) in enumerate(self.guides):
            d = abs((x if o == "v" else y) - p)
            if d <= bd:
                best, bd = i, d
        return best

    def _guide_world(self, orient, vp_pos):
        sp = self.mapToScene(vp_pos)
        v = sp.x() if orient == "v" else -sp.y()
        if self.snap_enabled:
            v = round(v / self.snap_step) * self.snap_step
        return float(v)

    def _guide_begin(self, idx, orient, vp_pos):
        self._guide_drag = {"idx": idx, "orient": orient, "pos": self._guide_world(orient, vp_pos),
                            "start": QPoint(vp_pos)}
        if not self.guides_visible:
            self.guides_visible = True
        self._guide_move(vp_pos)

    def _guide_move(self, vp_pos):
        d = self._guide_drag
        d["pos"] = self._guide_world(d["orient"], vp_pos)
        d["outside"] = not self.viewport().rect().contains(vp_pos)
        self._mouse_vp = QPointF(vp_pos)
        if d["outside"] and d["idx"] is None:
            self.statusHint.emit("Neue Hilfslinie: auf die Zeichenfläche ziehen")
        elif d["outside"]:
            self.statusHint.emit("Hilfslinie: loslassen = entfernen")
        elif d["orient"] == "v":
            self.statusHint.emit(f"Senkrechte Hilfslinie bei X = {d['pos']:.2f} mm")
        else:
            self.statusHint.emit(f"Waagrechte Hilfslinie bei Y = {d['pos']:.2f} mm")
        self._update_rulers()
        self.viewport().update()

    def _guide_end(self, vp_pos):
        d = self._guide_drag
        self._guide_drag = None
        if self.project is None:
            return
        outside = not self.viewport().rect().contains(vp_pos)
        if d["idx"] is not None and (vp_pos - d["start"]).manhattanLength() < 3:
            self.viewport().update()                      # nur angeklickt: nicht verschieben
            return
        if d["idx"] is not None:
            if outside:
                del self.project.guides[d["idx"]]
            else:
                self.project.guides[d["idx"]] = (d["orient"], d["pos"])
        elif not outside:
            self.project.guides.append((d["orient"], d["pos"]))
        self.viewport().update()
        self.guidesChanged.emit()

    def set_guides_visible(self, on: bool):
        self.guides_visible = on
        self.viewport().update()

    def drawForeground(self, painter, rect):
        super().drawForeground(painter, rect)
        if not self.guides_visible:
            return
        lines = list(enumerate(self.guides))
        d = self._guide_drag
        if d is not None:
            lines = [(i, g_) for i, g_ in lines if i != d["idx"]]
            if not d.get("outside"):
                lines.append((-1, (d["orient"], d["pos"])))
        for i, (o, p) in lines:
            col = QColor("#d81b60") if i == -1 else QColor("#00acc1")
            painter.setPen(_cosmetic(col, 1, Qt.PenStyle.DashLine))
            if o == "v":
                painter.drawLine(QPointF(p, rect.top()), QPointF(p, rect.bottom()))
            else:
                painter.drawLine(QPointF(rect.left(), -p), QPointF(rect.right(), -p))

    def _guide_snap_pt(self, x, y):
        """Punkt an Hilfslinien fangen; je Achse, die keine Hilfslinie trifft, am Raster (falls an)."""
        from ..core.guides import snap_point
        gx = gy = None
        if self.guide_snap and self.guides_visible and self.guides:
            gx, gy = snap_point(x, y, self.guides, self._guide_tol())
        if self.snap_enabled:
            st = self.snap_step
            x, y = round(x / st) * st, round(y / st) * st
        return (gx if gx is not None else x), (gy if gy is not None else y)

    # ------------------------------------------------------------ Messen
    def _measure_snap(self, x, y):
        """Messpunkt: an Knoten der Teile, sonst an Hilfslinien/Raster fangen."""
        from ..core.edgealign import nearest_node, path_nodes
        if self._measure_nodes is None:
            self._measure_nodes = path_nodes([p for gi in self.graphics.values()
                                              if gi.isVisible() and gi.item.kind == "vector"
                                              for p in gi.item.world_paths()])
        n = nearest_node(self._measure_nodes, x, y, self._guide_tol(10))
        if n is not None:
            self._snap_mark.setPos(float(n[0]), -float(n[1]))
            self._snap_mark.setVisible(True)
            return float(n[0]), float(n[1])
        self._snap_mark.setVisible(False)
        return self._guide_snap_pt(x, y)

    def clear_measure(self):
        self._measure = None
        self._measure_nodes = None
        self._measure_line.setPath(QPainterPath())
        self._measure_text.setVisible(False)
        self._snap_mark.setVisible(False)

    def _measure_show(self):
        from ..core.guides import measure
        m = self._measure
        (ax, ay), (bx, by) = m["a"], m["b"]
        pp = QPainterPath()
        pp.moveTo(ax, -ay)
        pp.lineTo(bx, -by)
        r = 3 * self._guide_tol(1)
        for px, py in ((ax, ay), (bx, by)):               # kleine Querstriche an den Enden
            pp.moveTo(px - r, -py)
            pp.lineTo(px + r, -py)
            pp.moveTo(px, -py - r)
            pp.lineTo(px, -py + r)
        self._measure_line.setPath(pp)
        res = measure(m["a"], m["b"])
        from ..core.i18n import tr
        txt = tr("{0} mm  ·  ΔX {1}  ΔY {2}  ·  {3}°").format(
            f"{res['dist']:.2f}", f"{res['dx']:.2f}", f"{res['dy']:.2f}", f"{res['angle']:.1f}")
        self._measure_text.setHtml(f'<div style="background-color:#fff3e0; color:#bf360c; '
                                   f'font-weight:bold;">&nbsp;{txt}&nbsp;</div>')
        self._measure_text.setPos((ax + bx) / 2, -(ay + by) / 2)
        self._measure_text.setVisible(True)
        return res

    # ------------------------------------------------------------ Bett
    def set_bed(self, w: float, h: float):
        self.bed_w, self.bed_h = w, h
        for it in self.bed_items:
            self.scene_.removeItem(it)
        self.bed_items = []
        bed = QGraphicsRectItem(0, -h, w, h)
        bed.setBrush(QColor("white"))
        bed.setPen(_cosmetic(QColor("#555"), 1))
        bed.setZValue(-10)
        self.scene_.addItem(bed)
        self.bed_items.append(bed)
        grid = QPainterPath()
        major = QPainterPath()
        step = 10
        for x in range(step, int(w), step):
            (major if x % 50 == 0 else grid).moveTo(x, 0)
            (major if x % 50 == 0 else grid).lineTo(x, -h)
        for y in range(step, int(h), step):
            (major if y % 50 == 0 else grid).moveTo(0, -y)
            (major if y % 50 == 0 else grid).lineTo(w, -y)
        for pp, col in ((grid, "#eef1f4"), (major, "#d5dbe1")):
            gi = QGraphicsPathItem(pp)
            gi.setPen(_cosmetic(QColor(col), 1))
            gi.setZValue(-9)
            self.scene_.addItem(gi)
            self.bed_items.append(gi)
        for x in range(0, int(w) + 1, 50):
            t = QGraphicsSimpleTextItem(str(x))
            t.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
            t.setBrush(QColor("#6c757d"))
            t.setPos(x, 1)
            self.scene_.addItem(t)
            self.bed_items.append(t)
        for y in range(50, int(h) + 1, 50):
            t = QGraphicsSimpleTextItem(str(y))
            t.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
            t.setBrush(QColor("#6c757d"))
            t.setPos(-12, -y)
            self.scene_.addItem(t)
            self.bed_items.append(t)
        origin = QGraphicsPathItem()
        op = QPainterPath()
        op.moveTo(0, 0)
        op.lineTo(15, 0)
        op.moveTo(0, 0)
        op.lineTo(0, -15)
        origin.setPath(op)
        origin.setPen(_cosmetic(QColor("#d32f2f"), 2))
        origin.setZValue(-8)
        self.scene_.addItem(origin)
        self.bed_items.append(origin)
        self.update_scene_rect()

    def update_scene_rect(self):
        """Scrollbereich: Arbeitsfläche plus alle Objekte, mit großzügigem Rand, damit man auch
        nach dem Zoomen in alle Richtungen über die Kanten hinaus scrollen kann."""
        r = QRectF(0, -self.bed_h, self.bed_w, self.bed_h)
        for gi in self.graphics.values():
            try:
                r = r.united(gi.sceneBoundingRect())
            except RuntimeError:
                pass
        m = max(self.bed_w, self.bed_h) * 0.5 + 50
        self.scene_.setSceneRect(r.adjusted(-m, -m, m, m))

    def zoom_fit(self):
        bb = self.project.bbox(only_output=False) if self.project and self.project.items else None
        if bb:
            r = QRectF(min(0, bb[0]), -max(self.bed_h, bb[3]), max(self.bed_w, bb[2]) - min(0, bb[0]),
                       max(self.bed_h, bb[3]) - min(0, bb[1]))
        else:
            r = QRectF(0, -self.bed_h, self.bed_w, self.bed_h)
        self.fitInView(r.adjusted(-15, -15, 15, 15), Qt.AspectRatioMode.KeepAspectRatio)
        self._update_rulers()

    # ------------------------------------------------------------ Objekte
    def set_project(self, project: Project):
        self.project = project
        self._guide_drag = None
        self.clear_measure()
        self.rebuild_all()
        self.viewport().update()

    def rebuild_all(self):
        """Alle Objekte neu aufbauen (z. B. nach Rückgängig oder Projekt laden).

        Beim Entfernen ausgewählter Grafiken meldet die Szene sofort „Auswahl geändert“ – zu diesem Zeitpunkt
        passen Grafiken und Projekt nicht zusammen (Objekte, die es im neuen Projekt nicht gibt). Die Signale
        werden deshalb während des Umbaus gesperrt und danach einmal mit der gültigen Auswahl gesendet."""
        selected = set(self.selected_ids())
        old, self.graphics = self.graphics, {}
        self.scene_.blockSignals(True)
        try:
            for gi in old.values():
                self.scene_.removeItem(gi)
            for it in self.project.items:
                self.add_item(it, select=it.id in selected)
        finally:
            self.scene_.blockSignals(False)
        self.update_overlay()
        self.update_scene_rect()
        self._on_selection()

    def add_item(self, item: Item, select=False):
        gi = ItemGraphic(item, self.project, self._on_graphic_moved, self._snap)
        self.scene_.addItem(gi)
        self.graphics[item.id] = gi
        gi.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, self.tool == "select")
        gi.setSelected(select)
        return gi

    @contextmanager
    def batch(self):
        """Viele Objekte auf einmal hinzufügen/entfernen/auswählen: Die Szene meldet sonst jede einzelne
        Auswahländerung, und jede Meldung baut Auswahlrahmen und Bedienfelder neu auf (bei hunderten Teilen
        quadratischer Aufwand). Am Ende wird einmal aktualisiert."""
        self._batch += 1
        self.scene_.blockSignals(True)
        try:
            yield
        finally:
            self._batch -= 1
            if self._batch == 0:
                self.scene_.blockSignals(False)
                self.update_scene_rect()
                self._on_selection()

    def remove_item(self, item_id: str):
        gi = self.graphics.pop(item_id, None)
        if gi and self._batch:
            self.scene_.removeItem(gi)
            return
        if gi:
            was_selected = gi.isSelected()
            self.scene_.blockSignals(True)               # Auswahl-Signal erst, wenn alles konsistent ist
            try:
                self.scene_.removeItem(gi)
            finally:
                self.scene_.blockSignals(False)
            if was_selected:
                self._on_selection()
        self.update_overlay()

    def refresh_item(self, item_id: str, geometry=False):
        gi = self.graphics.get(item_id)
        if gi:
            if geometry:
                gi.rebuild()
            gi.sync_from_model()
        self.update_overlay()

    def refresh_styles(self):
        for gi in self.graphics.values():
            gi.rebuild()

    def selected_ids(self) -> list[str]:
        return [gi.item.id for gi in self.graphics.values() if gi.isSelected()]

    def select_only(self, ids):
        with self.batch():
            self.scene_.clearSelection()
            for i in ids:
                if i in self.graphics:
                    self.graphics[i].setSelected(True)

    def _on_selection(self):
        try:
            self.update_overlay()
            self.selectionChanged.emit(self.selected_ids())
        except RuntimeError:
            pass

    def _on_graphic_moved(self, item):
        self.update_overlay()
        self.update_scene_rect()
        self.itemMoved.emit(item.id)

    def update_overlay(self):
        items = [gi.item for gi in self.graphics.values() if gi.isSelected()]
        if self._node is not None:
            if self._node.get("gi") is not None:
                self._node["gi"] = self.graphics.get(self._node["gi"].item.id)   # nach Neuaufbau ersetzen
            self._update_nodes()
        if not items:
            self.overlay.set_bbox(None)
            return
        bbs = [it.world_bbox() for it in items]
        self.overlay.set_bbox((min(b[0] for b in bbs), min(b[1] for b in bbs),
                               max(b[2] for b in bbs), max(b[3] for b in bbs)))
        if self.tool != "select":
            self.overlay.setVisible(False)

    def _grab_start(self, gi, x, y):
        """Beim Drücken auf ein Teil: den Knoten nahe am Mauszeiger merken – an ihm wird beim Ziehen gefangen."""
        from ..core.edgealign import nearest_node, path_nodes
        self._grab = None
        if not self.node_snap or gi is None or gi.item.kind != "vector":
            return
        px = 1.0 / max(self.transform().m11(), 1e-6)
        ref = nearest_node(path_nodes(gi.item.world_paths()), x, y, 12 * px)
        if ref is not None:
            self._grab = {"ref": ref, "pos0": {}, "targets": None, "tol": 10 * px}

    def _grab_end(self):
        self._grab = None
        self._snap_mark.setVisible(False)

    def _node_snap(self, gi, value):
        """Knotenfang beim Ziehen. Alle ausgewählten Teile bekommen dieselbe Korrektur, da sie sich aus der
        Mausbewegung (Verschiebung gegenüber der Startlage) und nicht aus der Lage des einzelnen Teils ergibt."""
        from PyQt6.QtWidgets import QApplication

        from ..core.edgealign import node_snap_delta, path_nodes
        g_ = self._grab
        if QApplication.keyboardModifiers() & Qt.KeyboardModifier.AltModifier:     # Alt: ohne Fangen
            self._snap_mark.setVisible(False)
            return None
        p0 = g_["pos0"].setdefault(gi.item.id, (gi.pos().x(), gi.pos().y()))
        if g_["targets"] is None:
            moving = {i for i, gr in self.graphics.items() if gr.isSelected()} | {gi.item.id}
            others = [p for i, gr in self.graphics.items() if i not in moving and gr.isVisible()
                      and gr.item.kind == "vector" for p in gr.item.world_paths()]
            g_["targets"] = path_nodes(others)
        delta = (value.x() - p0[0], -(value.y() - p0[1]))              # Welt: y nach oben
        hit = node_snap_delta(g_["ref"], delta, g_["targets"], g_["tol"])
        if hit is None:
            self._snap_mark.setVisible(False)
            return None
        (dx, dy), t = hit
        self._snap_mark.setPos(t[0], -t[1])
        self._snap_mark.setVisible(True)
        return QPointF(p0[0] + dx, p0[1] - dy)

    def _snap(self, gi, value):
        """Fangen: gegriffenen Knoten an Knoten anderer Teile, sonst linke untere Ecke des Objekts auf das Raster."""
        if self._drag is not None:
            return value
        if self._grab is not None:
            v = self._node_snap(gi, value)
            if v is not None:
                return v
        use_guides = self.guide_snap and self.guides_visible and bool(self.guides)
        if not self.snap_enabled and not use_guides:
            return value
        it = gi.item
        bb = it.world_bbox()
        offx, offy = bb[0] - it.x, bb[1] - it.y
        cx, cy = value.x(), -value.y()
        nx, ny = cx, cy
        if self.snap_enabled:
            st = self.snap_step
            nx = round((cx + offx) / st) * st - offx
            ny = round((cy + offy) / st) * st - offy
        if use_guides:
            from ..core.guides import snap_bbox
            moved = (bb[0] - it.x + cx, bb[1] - it.y + cy, bb[2] - it.x + cx, bb[3] - it.y + cy)
            dx, dy = snap_bbox(moved, self.guides, self._guide_tol())
            if dx is not None:                   # Hilfslinie hat Vorrang vor dem Raster
                nx = cx + dx
            if dy is not None:
                ny = cy + dy
        return QPointF(nx, -ny)

    # ------------------------------------------------------------ Gelaserte Bereiche
    from ..core.burnmark import BURN_COLORS, BURN_WIDTH_PX

    def _burn_pen(self, lvl: int) -> QPen:
        """Transparenter Streifen über der Zeichnung (fest in Bildschirmpixeln, runde Enden und Ecken)."""
        pen = _cosmetic(QColor(*self.BURN_COLORS[lvl]), self.BURN_WIDTH_PX)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        return pen

    def add_burned(self, segs):
        """Fertig gelaserte Abschnitte (k, 4) eintragen. Jede Stelle wird gezählt; die Farbe zeigt, zum
        wievielten Mal sie gelasert wurde (1., 2., 3., ab 4.)."""
        from ..core.burnmark import seg_key
        touched = set()
        for x0, y0, x1, y1 in segs:
            k = seg_key(x0, y0, x1, y1)
            n = self._burn_count.get(k, 0) + 1
            self._burn_count[k] = n
            lvl = min(n, len(self.BURN_COLORS)) - 1
            chunks = self._burn_levels[lvl]
            if not chunks or chunks[-1][2] >= 2000:            # große Pfade in Stücke teilen (schneller)
                pp = QPainterPath()
                it = QGraphicsPathItem()
                it.setPen(self._burn_pen(lvl))
                it.setZValue(15 + lvl * 0.1)
                it.setVisible(self.burn_visible)
                self.scene_.addItem(it)
                chunks.append([it, pp, 0])
            ch = chunks[-1]
            ch[1].moveTo(x0, -y0)
            ch[1].lineTo(x1, -y1)
            ch[2] += 1
            touched.add(id(ch))
        for chunks in self._burn_levels:
            for ch in chunks:
                if id(ch) in touched:
                    ch[0].setPath(ch[1])

    def set_burn_current(self, seg):
        """Gerade gelaserter Abschnitt (x0, y0, x1, y1) bis zur Kopfposition, oder None."""
        if seg is None:
            if self._burn_cur is not None:
                self._burn_cur.setVisible(False)
            return
        if self._burn_cur is None:
            self._burn_cur = QGraphicsPathItem()
            self._burn_cur.setPen(self._burn_pen(0))
            self._burn_cur.setZValue(15.5)
            self.scene_.addItem(self._burn_cur)
        pp = QPainterPath()
        pp.moveTo(seg[0], -seg[1])
        pp.lineTo(seg[2], -seg[3])
        self._burn_cur.setPath(pp)
        self._burn_cur.setVisible(self.burn_visible)

    def clear_burned(self):
        for chunks in self._burn_levels:
            for it, _, _ in chunks:
                self.scene_.removeItem(it)
        self._burn_levels = [[] for _ in self.BURN_COLORS]
        self._burn_count = {}
        self.set_burn_current(None)

    def set_burn_visible(self, on: bool):
        self.burn_visible = on
        for chunks in self._burn_levels:
            for it, _, _ in chunks:
                it.setVisible(on)
        if self._burn_cur is not None and not on:
            self._burn_cur.setVisible(False)

    def burned_count(self) -> int:
        return len(self._burn_count)

    # ------------------------------------------------------------ Werkzeugweg
    def clear_toolpath(self):
        for it in self.toolpath_items:
            self.scene_.removeItem(it)
        self.toolpath_items = []

    def show_toolpath(self, result, show_travel=True):
        self.clear_toolpath()

        def segs_path(arr):
            pp = QPainterPath()
            last = None
            for (x0, y0), (x1, y1) in arr:
                if last is None or abs(last[0] - x0) > 1e-6 or abs(last[1] - y0) > 1e-6:
                    pp.moveTo(x0, -y0)
                pp.lineTo(x1, -y1)
                last = (x1, y1)
            return pp

        if show_travel and len(result.travel):
            ti = QGraphicsPathItem(segs_path(result.travel))
            ti.setPen(_cosmetic(QColor(120, 120, 120, 150), 1, Qt.PenStyle.DashLine))
            ti.setZValue(20)
            self.scene_.addItem(ti)
            self.toolpath_items.append(ti)
        for color, arr in result.burn:
            bi = QGraphicsPathItem(segs_path(arr))
            c = QColor(color)
            if c.lightness() > 200:
                c = c.darker(150)
            bi.setPen(_cosmetic(c, 1.5))
            bi.setZValue(21)
            self.scene_.addItem(bi)
            self.toolpath_items.append(bi)

    # ------------------------------------------------------------ Kamera-Hintergrund
    def set_background(self, img, bed_w, bed_h, opacity=0.75):
        """Entzerrtes Kamerabild (uint8, H×W oder H×W×3, oben = Y max) unter die Objekte legen."""
        from PyQt6.QtGui import QPixmap
        from PyQt6.QtWidgets import QGraphicsPixmapItem
        self.clear_background()
        a = np.ascontiguousarray(img)
        h, w = a.shape[:2]
        if a.ndim == 2:
            qi = QImage(a.data, w, h, w, QImage.Format.Format_Grayscale8).copy()
        else:
            qi = QImage(a.data, w, h, w * 3, QImage.Format.Format_RGB888).copy()
        item = QGraphicsPixmapItem(QPixmap.fromImage(qi))
        item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        item.setScale(bed_w / w)
        item.setPos(0, -bed_h)
        item.setZValue(-9.5)
        item.setOpacity(opacity)
        self.scene_.addItem(item)
        self.background = item

    def clear_background(self):
        if self.background is not None:
            self.scene_.removeItem(self.background)
            self.background = None

    def _outline_item(self, pts, dash=True):
        path = QPainterPath(QPointF(pts[0][0], -pts[0][1]))
        for x, y in pts[1:]:
            path.lineTo(QPointF(x, -y))
        path.closeSubpath()
        pen = QPen(QColor(230, 81, 0), 0)
        pen.setStyle(Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        pen.setWidthF(1.5)
        item = QGraphicsPathItem(path)
        item.setPen(pen)
        item.setZValue(50)
        item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)     # reine Anzeige, nicht anklickbar
        self.scene_.addItem(item)
        return item

    def set_order_labels(self, labels):
        """Nummern der Schnittreihenfolge (x, y, n) anzeigen; leere Liste = ausblenden. Nur Anzeige."""
        for it in self.__dict__.get("_order_items", []):
            if it.scene() is not None:
                self.scene_.removeItem(it)
        self._order_items = []
        f = QFont()
        f.setBold(True)
        f.setPointSizeF(9)
        for x, y, n in labels:
            t = QGraphicsSimpleTextItem(str(n))
            t.setFont(f)
            t.setBrush(QBrush(QColor(255, 255, 255)))
            t.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
            br = t.boundingRect()
            bg = QGraphicsRectItem(br.adjusted(-4, -1, 4, 1))
            bg.setBrush(QBrush(QColor(30, 100, 200, 220)))
            bg.setPen(QPen(Qt.PenStyle.NoPen))
            bg.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
            bg.setPos(x, -y)
            bg.setZValue(60)
            bg.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            t.setParentItem(bg)
            bg.setTransform(bg.transform().translate(-br.width() / 2, -br.height() / 2))
            self.scene_.addItem(bg)
            self._order_items.append(bg)

    def set_rubber_outline(self, pts):
        """Gummiband-Linie dauerhaft anzeigen (None = ausblenden). Nur Anzeige – kein Projektobjekt."""
        old = self.__dict__.get("_rubber_item")
        if old is not None and old.scene() is not None:
            self.scene_.removeItem(old)
        self._rubber_item = self._outline_item(pts) if pts is not None and len(pts) >= 3 else None

    def show_frame_outline(self, pts, seconds: float = 8.0):
        """Abgefahrenen Gummiband-Rahmen kurz gestrichelt anzeigen."""
        from PyQt6.QtCore import QTimer
        old = self.__dict__.get("_frame_item")
        if old is not None and old.scene() is not None:
            self.scene_.removeItem(old)
        item = self._outline_item(pts)
        self._frame_item = item

        def remove():
            if item.scene() is not None:
                self.scene_.removeItem(item)
        QTimer.singleShot(int(seconds * 1000), remove)

    # ------------------------------------------------------------ Werkzeuge
    def set_tool(self, tool: str):
        self._cancel_draw()
        if tool != "measure":
            self.clear_measure()
        self._measure_nodes = None
        self.tool = tool
        drag = QGraphicsView.DragMode.RubberBandDrag if tool == "select" else QGraphicsView.DragMode.NoDrag
        self.setDragMode(drag)
        self.setCursor(Qt.CursorShape.CrossCursor if tool not in ("select", "node") else Qt.CursorShape.ArrowCursor)
        for gi in self.graphics.values():
            gi.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, tool == "select")
        self.overlay.setVisible(tool == "select" and self.overlay.bb is not None)
        self._edge = {"first": None, "hover": None} if tool == "edge" else None
        self._edge_hover_item.setPath(QPainterPath())
        self._edge_first_item.setPath(QPainterPath())
        if tool == "edge":
            self.edgeStep.emit(0)
        if tool == "node":
            sel = [gi for gi in self.graphics.values() if gi.isSelected() and gi.item.kind == "vector"]
            self._node = {"gi": sel[0] if len(sel) == 1 else None, "drag": None, "sel": None}
        else:
            self._node = None
        self._update_nodes()
        self.toolChanged.emit(tool)

    # ------------------------------------------------------------ Kanten aneinanderlegen
    def _edge_find(self, x, y):
        from ..core.edgealign import nearest_edge
        first = self._edge["first"] if self._edge else None
        cands = [(gi.item.id, gi.item.world_paths()) for gi in self.graphics.values()
                 if gi.item.kind == "vector" and gi.isVisible() and (first is None or gi.item.id != first.item_id)]
        px = 1.0 / max(self.transform().m11(), 1e-6)
        return nearest_edge(cands, x, y, 10 * px)

    @staticmethod
    def _edge_path(edge):
        pp = QPainterPath()
        if edge is not None:
            pp.moveTo(edge.a[0], -edge.a[1])
            pp.lineTo(edge.b[0], -edge.b[1])
        return pp

    def _edge_hover(self, x, y):
        if self._edge is None:
            return
        e = self._edge_find(x, y)
        self._edge["hover"] = e
        self._edge_hover_item.setPath(self._edge_path(e))

    def _edge_click(self, x, y, mods):
        if self._edge is None:
            return
        e = self._edge_find(x, y)
        if e is None:
            return
        if self._edge["first"] is None:
            self._edge["first"] = e
            self._edge_first_item.setPath(self._edge_path(e))
            self._edge_hover_item.setPath(QPainterPath())
            self.edgeStep.emit(1)
            return
        first = self._edge["first"]
        self._edge = {"first": None, "hover": None}
        self._edge_first_item.setPath(QPainterPath())
        self._edge_hover_item.setPath(QPainterPath())
        self.edgesPicked.emit(first, e, mods)

    def _snap_pt(self, x, y):
        return self._guide_snap_pt(x, y)

    def _cancel_draw(self):
        self._draw = None
        self._draw_item.setPath(QPainterPath())

    def _draw_preview(self):
        d = self._draw
        pp = QPainterPath()
        if d is None:
            self._draw_item.setPath(pp)
            return
        if d["kind"] == "line":
            pts = d["pts"] + ([d["cur"]] if d.get("cur") else [])
            if pts:
                pp.moveTo(pts[0][0], -pts[0][1])
                for x, y in pts[1:]:
                    pp.lineTo(x, -y)
        else:
            from ..core import shapes
            (x0, y0), (x1, y1) = d["p0"], d["p1"]
            w, h = x1 - x0, y1 - y0
            if abs(w) < 1e-6 or abs(h) < 1e-6:
                self._draw_item.setPath(pp)
                return
            if d["kind"] == "rect":
                poly = shapes.rectangle(w, h, d.get("radius", 0.0))
            elif d["kind"] == "ellipse":
                poly = shapes.ellipse(w, h)
            else:
                poly = shapes.polygon(d.get("sides", 6), w, h, d.get("star", 0.0))
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            pts = poly.pts + [cx, cy]
            pp.moveTo(pts[0][0], -pts[0][1])
            for x, y in pts[1:]:
                pp.lineTo(x, -y)
            pp.closeSubpath()
        self._draw_item.setPath(pp)

    def _box_from(self, p0, p, mods):
        x0, y0 = p0
        x1, y1 = p
        if mods & Qt.KeyboardModifier.ShiftModifier:          # Quadrat / Kreis
            s_ = max(abs(x1 - x0), abs(y1 - y0))
            x1 = x0 + s_ * (1 if x1 >= x0 else -1)
            y1 = y0 + s_ * (1 if y1 >= y0 else -1)
        if mods & Qt.KeyboardModifier.ControlModifier:        # vom Mittelpunkt aus
            x0, y0 = 2 * x0 - x1, 2 * y0 - y1
        return (x0, y0), (x1, y1)

    def _finish_line(self, closed=False):
        d = self._draw
        if d and len(d["pts"]) >= 2:
            self.shapeDrawn.emit("line", {"pts": list(d["pts"]), "closed": closed})
        self._cancel_draw()

    # ------------------------------------------------------------ Knotenbearbeitung
    # Jede Kontur wird als BezPath bearbeitet (Polylinien werden bei Bedarf umgewandelt).
    # Auswahl: (Pfad, Knoten); Anfasser des ausgewählten Knotens sind ebenfalls ziehbar.
    def _px(self):
        return 1.0 / max(self.transform().m11(), 1e-6)

    def _node_bez_world(self):
        """[(BezPath in Weltkoordinaten), ...] des bearbeiteten Objekts."""
        n = self._node
        if not n or n["gi"] is None:
            return []
        it = n["gi"].item
        m = it.matrix()
        out = []
        for vp in it.paths:
            bez = vp.poly.bez if vp.poly.bez is not None else g_bez_from_points(vp.poly.pts, vp.poly.closed)
            out.append(bez.transformed(m))
        return out

    def _update_nodes(self):
        pp, sp = QPainterPath(), QPainterPath()
        n = self._node
        if n and n["gi"] is not None:
            hs = 3.5 * self._px()
            world = self._node_bez_world()
            if sum(len(b.anchors) for b in world) <= 5000:
                for pi, b in enumerate(world):
                    for vi, (x, y) in enumerate(b.anchors):
                        target = sp if n["sel"] == (pi, vi) else pp
                        target.addRect(QRectF(x - hs, -y - hs, 2 * hs, 2 * hs))
                if n["sel"] is not None and n["sel"][0] < len(world):
                    pi, vi = n["sel"]
                    b = world[pi]
                    if vi < len(b.anchors):
                        ax, ay = b.anchors[vi]
                        for hx, hy in (b.hin[vi], b.hout[vi]):
                            if abs(hx - ax) > 1e-9 or abs(hy - ay) > 1e-9:
                                sp.moveTo(ax, -ay)
                                sp.lineTo(hx, -hy)
                                sp.addEllipse(QPointF(hx, -hy), hs, hs)
        self._node_item.setPath(pp)
        self._node_sel_item.setPath(sp)

    def _node_hit(self, x, y):
        """('in'|'out'|'anchor', Pfad, Knoten) oder None."""
        tol = 6 * self._px()
        world = self._node_bez_world()
        n = self._node
        if n["sel"] is not None and n["sel"][0] < len(world):
            pi, vi = n["sel"]
            b = world[pi]
            if vi < len(b.anchors):
                for kind, h in (("in", b.hin[vi]), ("out", b.hout[vi])):
                    if not np.allclose(h, b.anchors[vi]) and np.hypot(h[0] - x, h[1] - y) <= tol:
                        return kind, pi, vi
        best, bd = None, tol
        for pi, b in enumerate(world):
            if not len(b.anchors):
                continue
            d = np.hypot(b.anchors[:, 0] - x, b.anchors[:, 1] - y)
            vi = int(np.argmin(d))
            if d[vi] <= bd:
                best, bd = ("anchor", pi, vi), d[vi]
        return best

    def _segment_hit(self, x, y):
        """(Pfad, Segment, t) der nächstgelegenen Kurve oder None."""
        tol = 6 * self._px()
        best, bd = None, tol
        for pi, b in enumerate(self._node_bez_world()):
            i, t, d = b.nearest((x, y), 40)
            if i is not None and d < bd:
                best, bd = (pi, i, t), d
        return best

    def _node_detach(self, pi):
        """Kontur als eigene BezPath-Kopie (Rückgängig-Schnappschüsse teilen die Geometrie)."""
        from ..core.geometry import BezPath, Polyline
        vp = self._node["gi"].item.paths[pi]
        bez = vp.poly.bez.copy() if vp.poly.bez is not None else BezPath.from_points(vp.poly.pts, vp.poly.closed)
        vp.poly = Polyline.from_bez(bez)
        return vp

    def _node_commit(self, pi):
        from ..core.geometry import Polyline
        vp = self._node["gi"].item.paths[pi]
        vp.poly = Polyline.from_bez(vp.poly.bez)
        self._node["gi"].rebuild()
        self._update_nodes()

    def _to_local(self, x, y):
        it = self._node["gi"].item
        inv = np.linalg.inv(it.matrix())
        return g_apply(inv, np.array([[x, y]]))[0]

    def _node_drag_to(self, x, y, mods):
        n = self._node
        d = n["drag"]
        bez = n["gi"].item.paths[d["pi"]].poly.bez
        vi = d["vi"]
        lp = self._to_local(*self._snap_pt(x, y))
        if d["kind"] == "anchor":
            delta = lp - d["orig"][0]
            bez.anchors[vi] = d["orig"][0] + delta
            bez.hin[vi] = d["orig"][1] + delta
            bez.hout[vi] = d["orig"][2] + delta
        else:
            a = bez.anchors[vi]
            mine, other = (bez.hin, bez.hout) if d["kind"] == "in" else (bez.hout, bez.hin)
            mine[vi] = lp
            if d["smooth"] and not (mods & Qt.KeyboardModifier.AltModifier):
                v = lp - a
                L = float(np.hypot(*v))
                ol = float(np.hypot(*(other[vi] - a)))
                if L > 1e-9 and ol > 1e-9:
                    other[vi] = a - v / L * ol
        self._node_commit(d["pi"])

    def node_command(self, cmd: str) -> bool:
        """Tastaturbefehle: 'curve' (C), 'line' (L), 'smooth' (S), 'delete' (Entf), 'break' (B)."""
        n = self._node
        if not n or n["gi"] is None or n["sel"] is None:
            return False
        pi, vi = n["sel"]
        it = n["gi"].item
        if pi >= len(it.paths):
            return False
        names = {"curve": "In Kurve umwandeln", "line": "In Linie umwandeln", "smooth": "Knoten glätten",
                 "delete": "Knoten löschen", "break": "Pfad auftrennen", "start": "Startpunkt setzen"}
        self.aboutToModify.emit(names[cmd])
        vp = self._node_detach(pi)
        bez = vp.poly.bez
        N = len(bez.anchors)
        if cmd == "delete":
            if N <= (3 if bez.closed else 2):
                del it.paths[pi]
                n["sel"] = None
                n["gi"].rebuild()
                self._update_nodes()
                self.nodesEdited.emit(it.id)
                return True
            bez.anchors = np.delete(bez.anchors, vi, axis=0)
            bez.hin = np.delete(bez.hin, vi, axis=0)
            bez.hout = np.delete(bez.hout, vi, axis=0)
            n["sel"] = None
        elif cmd in ("curve", "line"):
            if not bez.closed and vi >= N - 1:
                vi = N - 2                                   # letzter Knoten: vorheriges Segment
            j = (vi + 1) % N
            a, b = bez.anchors[vi], bez.anchors[j]
            if cmd == "curve":
                bez.hout[vi] = a + (b - a) / 3
                bez.hin[j] = b - (b - a) / 3
            else:
                bez.hout[vi] = a
                bez.hin[j] = b
        elif cmd == "smooth":
            a = bez.anchors[vi]
            prev = bez.anchors[(vi - 1) % N] if (bez.closed or vi > 0) else a
            nxt = bez.anchors[(vi + 1) % N] if (bez.closed or vi < N - 1) else a
            direction = nxt - prev
            L = float(np.hypot(*direction))
            if L > 1e-9:
                direction = direction / L
                lin = float(np.hypot(*(bez.hin[vi] - a))) or float(np.hypot(*(a - prev))) / 3
                lout = float(np.hypot(*(bez.hout[vi] - a))) or float(np.hypot(*(nxt - a))) / 3
                bez.hin[vi] = a - direction * lin
                bez.hout[vi] = a + direction * lout
        elif cmd == "start":
            from ..core.geometry import BezPath, Polyline
            if bez.closed:                                   # Knoten wird erster Knoten, Richtung bleibt
                order = [(vi + k) % N for k in range(N)]
                vp.poly = Polyline.from_bez(BezPath(bez.anchors[order], bez.hin[order], bez.hout[order], True))
            elif vi == N - 1:                                # offen: am Ende beginnen = umdrehen
                r = list(range(N - 1, -1, -1))
                vp.poly = Polyline.from_bez(BezPath(bez.anchors[r], bez.hout[r], bez.hin[r], False))
            elif vi != 0:
                n["gi"].rebuild()
                self._update_nodes()
                return False                                 # offene Pfade starten nur an einem Ende
            vp.start_fixed = True
            n["sel"] = (pi, 0)
            n["gi"].rebuild()
            self._update_nodes()
            self.nodesEdited.emit(it.id)
            return True
        elif cmd == "break":
            from ..core.geometry import BezPath, Polyline
            from ..core.model import VectorPath
            if bez.closed:                                   # an diesem Knoten öffnen
                order = [(vi + k) % N for k in range(N + 1)]
                nb = BezPath(bez.anchors[order], bez.hin[order], bez.hout[order], False)
                vp.poly = Polyline.from_bez(nb)
            elif 0 < vi < N - 1:                             # offenen Pfad teilen
                b1 = BezPath(bez.anchors[:vi + 1], bez.hin[:vi + 1], bez.hout[:vi + 1], False)
                b2 = BezPath(bez.anchors[vi:], bez.hin[vi:], bez.hout[vi:], False)
                vp.poly = Polyline.from_bez(b1)
                it.paths.insert(pi + 1, VectorPath(Polyline.from_bez(b2), vp.layer_id))
            n["gi"].rebuild()
            self._update_nodes()
            self.nodesEdited.emit(it.id)
            return True
        self._node_commit(pi)
        self.nodesEdited.emit(it.id)
        return True

    def delete_node(self):
        return self.node_command("delete")

    # ------------------------------------------------------------ Simulation
    def clear_simulation(self):
        for it in self.sim_items:
            self.scene_.removeItem(it)
        self.sim_items = []
        self._sim = None

    def start_simulation(self, result):
        """Bereitet die Simulation vor: Werkzeugweg blass, Fortschritt kräftig."""
        self.clear_simulation()
        self.clear_toolpath()
        mv = result.moves if result.moves is not None else np.zeros((0, 6))
        faint = QGraphicsPathItem(self._moves_path(mv[mv[:, 4] >= 0]))
        faint.setPen(_cosmetic(QColor(0, 0, 0, 40), 1))
        faint.setZValue(19)
        self.scene_.addItem(faint)
        travel = QGraphicsPathItem()
        travel.setPen(_cosmetic(QColor(120, 120, 120, 160), 1, Qt.PenStyle.DashLine))
        travel.setZValue(20)
        self.scene_.addItem(travel)
        burns = []
        for c in result.colors:
            bi = QGraphicsPathItem()
            col = QColor(c)
            if col.lightness() > 200:
                col = col.darker(150)
            bi.setPen(_cosmetic(col, 2))
            bi.setZValue(21)
            self.scene_.addItem(bi)
            burns.append(bi)
        head = QGraphicsPathItem()
        hp = QPainterPath()
        hp.addEllipse(QPointF(0, 0), 4, 4)
        hp.moveTo(-8, 0)
        hp.lineTo(8, 0)
        hp.moveTo(0, -8)
        hp.lineTo(0, 8)
        head.setPath(hp)
        head.setPen(_cosmetic(QColor("#d32f2f"), 2))
        head.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
        head.setZValue(30)
        self.scene_.addItem(head)
        self.sim_items = [faint, travel, head] + burns
        self._sim = {"mv": mv, "k": 0, "travel": travel, "burns": burns, "head": head,
                     "paths": [QPainterPath() for _ in burns], "tpath": QPainterPath(),
                     "total": float(mv[-1, 5]) if len(mv) else 0.0}
        self.set_simulation_time(0.0)

    @staticmethod
    def _moves_path(mv, pp=None):
        if pp is None:
            pp = QPainterPath()
        last = None
        for x0, y0, x1, y1 in mv[:, :4]:
            if last is None or abs(last[0] - x0) > 1e-6 or abs(last[1] - y0) > 1e-6:
                pp.moveTo(x0, -y0)
            pp.lineTo(x1, -y1)
            last = (x1, y1)
        return pp

    def set_simulation_time(self, t: float):
        sim = getattr(self, "_sim", None)
        if not sim:
            return
        mv = sim["mv"]
        k = int(np.searchsorted(mv[:, 5], t, side="right")) if len(mv) else 0
        if k < sim["k"]:                                  # rückwärts: neu aufbauen
            sim["paths"] = [QPainterPath() for _ in sim["burns"]]
            sim["tpath"] = QPainterPath()
            sim["k"] = 0
        new = mv[sim["k"]:k]
        if len(new):
            for ci in range(len(sim["burns"])):
                sel = new[new[:, 4] == ci]
                if len(sel):
                    sim["paths"][ci] = self._moves_path(sel, sim["paths"][ci])
            sel = new[new[:, 4] < 0]
            if len(sel):
                sim["tpath"] = self._moves_path(sel, sim["tpath"])
        sim["k"] = k
        for bi, pp in zip(sim["burns"], sim["paths"]):
            bi.setPath(pp)
        sim["travel"].setPath(sim["tpath"])
        # Kopfposition (innerhalb der aktuellen Bewegung interpoliert)
        if len(mv) == 0:
            return
        if k >= len(mv):
            x, y = mv[-1, 2], mv[-1, 3]
        else:
            t0 = mv[k - 1, 5] if k > 0 else 0.0
            t1 = mv[k, 5]
            f = 0.0 if t1 <= t0 else (t - t0) / (t1 - t0)
            x = mv[k, 0] + (mv[k, 2] - mv[k, 0]) * f
            y = mv[k, 1] + (mv[k, 3] - mv[k, 1]) * f
        sim["head"].setPos(x, -y)

    # ------------------------------------------------------------ Maus / Tastatur
    def wheelEvent(self, e):
        """Mausrad: zoomen. Shift+Mausrad bzw. Touchpad seitwärts: seitlich scrollen.
        Strg+Mausrad: hoch/runter scrollen."""
        mods = e.modifiers()
        dx, dy = e.angleDelta().x(), e.angleDelta().y()
        pdx, pdy = e.pixelDelta().x(), e.pixelDelta().y()
        hs, vs = self.horizontalScrollBar(), self.verticalScrollBar()
        if mods & Qt.KeyboardModifier.ShiftModifier:
            d = pdy or pdx or (dy or dx) / 2      # manche Systeme liefern Shift+Rad als x-Wert
            hs.setValue(int(hs.value() - d))
            return
        if mods & Qt.KeyboardModifier.ControlModifier:
            vs.setValue(int(vs.value() - (pdy or dy / 2)))
            hs.setValue(int(hs.value() - (pdx or dx / 2)))
            return
        if dx and abs(dx) > abs(dy):              # Touchpad: seitlich wischen
            hs.setValue(int(hs.value() - (pdx or dx / 2)))
            return
        if not dy:
            return
        f = 1.15 ** (dy / 120)
        cur = self.transform().m11()
        if 0.05 < cur * f < 200:
            self.scale(f, f)
            self.overlay.set_bbox(self.overlay.bb)
            self._update_nodes()
            self._update_rulers()
            if self._measure is not None:
                self._measure_show()

    def mousePressEvent(self, e):
        # Mitte: verschieben. Rechts: verschieben beim Ziehen, Kontextmenü beim Klicken.
        if e.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.RightButton):
            self._pan_start = e.position()
            self._pan_origin = e.position()
            self._pan_button = e.button()
            self._panned = False
            return
        if e.button() == Qt.MouseButton.LeftButton and self.tool not in ("select",):
            sp = self.mapToScene(e.position().toPoint())
            x, y = sp.x(), -sp.y()
            if self.tool == "edge":
                self._edge_click(x, y, e.modifiers())
                return
            if self.tool == "measure":
                self._measure_nodes = None
                a = self._measure_snap(x, y)
                self._measure = {"a": a, "b": a, "active": True}
                self._measure_show()
                return
            if self.tool == "node":
                n = self._node
                if n["gi"] is not None:
                    hit = self._node_hit(x, y)
                    if hit is not None:
                        kind, pi, vi = hit
                        self.aboutToModify.emit("Knoten verschieben" if kind == "anchor" else "Kurve ändern")
                        bez = self._node_detach(pi).poly.bez
                        a = bez.anchors[vi]
                        v_in, v_out = bez.hin[vi] - a, bez.hout[vi] - a
                        li, lo = float(np.hypot(*v_in)), float(np.hypot(*v_out))
                        smooth = (li > 1e-9 and lo > 1e-9 and
                                  float(np.dot(v_in, v_out)) / (li * lo) < -0.998)      # gegenüberliegend
                        n["drag"] = {"kind": kind, "pi": pi, "vi": vi, "smooth": smooth,
                                     "orig": (a.copy(), bez.hin[vi].copy(), bez.hout[vi].copy())}
                        n["sel"] = (pi, vi)
                        self._update_nodes()
                        return
                gi = self._graphic_at(e.position().toPoint())
                if gi is not None and gi.item.kind == "vector":
                    self.scene_.clearSelection()
                    gi.setSelected(True)
                    n["gi"], n["sel"] = gi, None
                    self.overlay.setVisible(False)
                    self._update_nodes()
                return
            x, y = self._snap_pt(x, y)
            if self.tool == "line":
                d = self._draw or {"kind": "line", "pts": []}
                if len(d["pts"]) >= 2:
                    fx, fy = d["pts"][0]
                    px = 1.0 / max(self.transform().m11(), 1e-6)
                    if np.hypot(fx - x, fy - y) < 8 * px:            # Klick auf Startpunkt = schließen
                        self._draw = d
                        self._finish_line(closed=True)
                        return
                if d["pts"] and e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                    x, y = ortho_point(d["pts"][-1], (x, y))           # Shift: nur waagrecht/senkrecht
                d["pts"].append((x, y))
                self._draw = d
                self._draw_preview()
                return
            self._draw = {"kind": self.tool, "p0": (x, y), "p1": (x, y), "start": (x, y),
                          "sides": getattr(self, "poly_sides", 6), "star": getattr(self, "poly_star", 0.0),
                          "radius": getattr(self, "rect_radius", 0.0)}
            return
        if e.button() == Qt.MouseButton.LeftButton:
            self._rb_origin = e.position()                # Auswahlrahmen: Richtung bestimmt den Modus
            add = e.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
            self._rb_keep = {gi for gi in self.graphics.values() if gi.isSelected()} if add else set()
            sp = self.mapToScene(e.position().toPoint())
            hit = self.overlay.hit(sp)
            if hit is not None:
                name, anchor = hit
                items = [gi.item for gi in self.graphics.values() if gi.isSelected()]
                self.aboutToModify.emit("Drehen" if name == "rot" else "Skalieren")
                self._drag = {"mode": name, "anchor": anchor, "start": (sp.x(), -sp.y()), "items": items,
                              "orig": [(it.x, it.y, it.scale, it.rotation) for it in items]}
                return
            gi = self._graphic_at(e.position().toPoint())
            if gi is None:
                gidx = self._guide_at(e.position().toPoint())
                if gidx is not None:
                    self._guide_begin(gidx, self.guides[gidx][0], e.position().toPoint())
                    return
            if gi is not None:
                self.aboutToModify.emit("Verschieben")
            self._grab_start(gi, sp.x(), -sp.y())
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        self._mouse_vp = e.position()
        self._update_rulers()
        if self._guide_drag is not None:
            self._guide_move(e.position().toPoint())
            return
        if self.tool != "select" and self._pan_start is None:
            sp = self.mapToScene(e.position().toPoint())
            x, y = sp.x(), -sp.y()
            self.mouseMoved.emit(x, y)
            if self.tool == "measure":
                b = self._measure_snap(x, y)
                m = self._measure
                if m is not None and m.get("active"):
                    if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                        from ..core.guides import constrain_angle
                        b = constrain_angle(m["a"], (x, y))
                        self._snap_mark.setVisible(False)
                    m["b"] = b
                    res = self._measure_show()
                    self.measured.emit(res)
                return
            if self.tool == "edge":
                self._edge_hover(x, y)
                return
            if self.tool == "node":
                n = self._node
                if n and n["drag"] is not None:
                    self._node_drag_to(x, y, e.modifiers())
                return
            if self._draw is not None:
                x, y = self._snap_pt(x, y)
                if self._draw["kind"] == "line":
                    self._draw["raw"] = (x, y)
                    pts = self._draw["pts"]
                    if pts and e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                        x, y = ortho_point(pts[-1], (x, y))
                    self._draw["cur"] = (x, y)
                else:
                    self._draw["p0"], self._draw["p1"] = self._box_from(self._draw["start"], (x, y), e.modifiers())
                self._draw_preview()
            return
        if self._drag is not None:
            sp = self.mapToScene(e.position().toPoint())
            self._drag_update(sp.x(), -sp.y(), e.modifiers())
            return
        if self._pan_start is not None:
            if not self._panned and (e.position() - self._pan_origin).manhattanLength() < 4:
                return
            if not self._panned:
                self._panned = True
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
            d = e.position() - self._pan_start
            self._pan_start = e.position()
            self.horizontalScrollBar().setValue(int(self.horizontalScrollBar().value() - d.x()))
            self.verticalScrollBar().setValue(int(self.verticalScrollBar().value() - d.y()))
            return
        p = self.mapToScene(e.position().toPoint())
        self.mouseMoved.emit(p.x(), -p.y())
        if not e.buttons() and self.tool == "select":
            gh = self._guide_at(e.position().toPoint())
            if gh is not None and self._graphic_at(e.position().toPoint()) is not None:
                gh = None
            if (gh is not None) != (self._guide_hover is not None):
                if gh is not None:
                    self.viewport().setCursor(Qt.CursorShape.SplitHCursor if self.guides[gh][0] == "v"
                                              else Qt.CursorShape.SplitVCursor)
                else:
                    self.viewport().unsetCursor()
            self._guide_hover = gh
        o = getattr(self, "_rb_origin", None)
        rubber = o is not None and bool(e.buttons() & Qt.MouseButton.LeftButton)
        if rubber:
            self.setRubberBandSelectionMode(rubber_mode(o.x(), e.position().x()))
        super().mouseMoveEvent(e)
        if rubber:
            self._rubber_select(o.x() <= e.position().x())

    def _rubber_select(self, window):
        """Auswahl im Rahmen genau nach der Geometrie: nach rechts gezogen nur ganz umschlossene
        Objekte, nach links gezogen alle, deren Linien (oder gefüllte Flächen) den Rahmen berühren."""
        vr = self.rubberBandRect()
        if vr.isNull() or vr.width() < 2 and vr.height() < 2:
            return
        rect = self.mapToScene(vr).boundingRect()
        keep = getattr(self, "_rb_keep", set())
        for gi in self.graphics.values():
            if not gi.isVisible():
                continue
            hit = self._item_in_rect(gi, rect, window)
            want = hit or gi in keep
            if gi.isSelected() != want:
                gi.setSelected(want)

    def _item_in_rect(self, gi, rect, window):
        if window:
            return rect.contains(gi.mapRectToScene(gi._rect))
        if not rect.intersects(gi.mapRectToScene(gi._rect)):
            return False
        local = QPainterPath()
        local.addPolygon(gi.mapFromScene(rect))           # Rahmen im Objekt-Koordinatensystem (auch gedreht)
        if gi.item.kind != "vector" or not gi._paths:
            return True                                   # Bilder/Text: Rechteck zählt
        stroker = QPainterPathStroker()
        stroker.setWidth(1.0 / max(self.transform().m11() * gi.item.scale, 1e-6))
        for _, pp, filled, _ in gi._paths:
            if (pp if filled else stroker.createStroke(pp)).intersects(local):
                return True
        return False

    def mouseReleaseEvent(self, e):
        if self._guide_drag is not None and e.button() == Qt.MouseButton.LeftButton:
            self._rb_origin = None
            self._guide_end(e.position().toPoint())
            return
        if self.tool != "select" and e.button() == Qt.MouseButton.LeftButton:
            if self.tool == "measure":
                m = self._measure
                if m is not None and m.get("active"):
                    m["active"] = False
                    self.measured.emit(self._measure_show())
                return
            if self.tool == "node":
                n = self._node
                if n and n["drag"] is not None:
                    n["drag"] = None
                    self.nodesEdited.emit(n["gi"].item.id)
                return
            d = self._draw
            if d is not None and d["kind"] != "line":
                (x0, y0), (x1, y1) = d["p0"], d["p1"]
                if abs(x1 - x0) > 0.2 and abs(y1 - y0) > 0.2:
                    self.shapeDrawn.emit(d["kind"], dict(d))
                self._cancel_draw()
            return
        if e.button() == Qt.MouseButton.LeftButton:
            self._rb_origin = None
            self._grab_end()
        if self._drag is not None and e.button() == Qt.MouseButton.LeftButton:
            self._drag = None
            self.update_overlay()
            return
        if self._pan_start is not None and e.button() == getattr(self, "_pan_button", None):
            self._pan_start = None
            self.unsetCursor()
            if e.button() == Qt.MouseButton.RightButton and not self._panned:
                gi = self._graphic_at(e.position().toPoint())
                if gi is not None and not gi.isSelected():
                    self.scene_.clearSelection()
                    gi.setSelected(True)
                elif gi is None:
                    self.scene_.clearSelection()
                sp = self.mapToScene(e.position().toPoint())
                self.last_context_pos = (sp.x(), -sp.y())            # Weltkoordinaten des Rechtsklicks
                self.contextMenuRequested.emit(e.globalPosition().toPoint())
            return
        super().mouseReleaseEvent(e)

    def leaveEvent(self, e):
        self._mouse_vp = None
        self._update_rulers()
        super().leaveEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.tool == "line" and self._draw:
            self._finish_line(False)
            return
        if e.button() == Qt.MouseButton.LeftButton and self.tool == "node" and self._node and self._node["gi"]:
            sp = self.mapToScene(e.position().toPoint())
            hit = self._segment_hit(sp.x(), -sp.y())
            if hit is not None:
                pi, seg, t = hit
                self.aboutToModify.emit("Knoten einfügen")
                vp = self._node_detach(pi)
                vp.poly.bez.split(seg, t)
                self._node["sel"] = (pi, seg + 1)
                self._node_commit(pi)
                self.nodesEdited.emit(self._node["gi"].item.id)
            return
        if self.tool == "select":
            if e.button() == Qt.MouseButton.LeftButton and self._graphic_at(e.position().toPoint()) is None:
                gidx = self._guide_at(e.position().toPoint())
                if gidx is not None:
                    self.guideEditRequested.emit(gidx)
                    return
            super().mouseDoubleClickEvent(e)

    def _drag_update(self, x, y, mods):
        import math
        from ..core.editing import transform_items
        d = self._drag
        ax, ay = d["anchor"]
        sx, sy = d["start"]
        if d["mode"] == "rot":
            a = math.degrees(math.atan2(y - ay, x - ax) - math.atan2(sy - ay, sx - ax))
            if mods & Qt.KeyboardModifier.ShiftModifier:
                a = round(a / 15) * 15
            transform_items(d["items"], d["orig"], 1.0, a, (ax, ay))
            self.mouseMoved.emit(x, y)
        else:
            v0 = (sx - ax, sy - ay)
            L2 = v0[0] ** 2 + v0[1] ** 2
            if L2 < 1e-12:
                return
            f = ((x - ax) * v0[0] + (y - ay) * v0[1]) / L2       # Projektion auf die Diagonale
            f = max(0.01, f)
            transform_items(d["items"], d["orig"], f, 0.0, (ax, ay))
        for it in d["items"]:
            gi = self.graphics.get(it.id)
            if gi:
                gi.sync_from_model()
        self.update_overlay()
        self.itemsTransformed.emit([it.id for it in d["items"]])

    def _graphic_at(self, pos):
        for it in self.items(pos):
            if isinstance(it, ItemGraphic):
                return it
        return None

    def event(self, e):
        # Im Knotenmodus haben C/L/S/B/Entf Vorrang vor den Werkzeug-Kürzeln des Fensters
        from PyQt6.QtCore import QEvent
        if (e.type() == QEvent.Type.ShortcutOverride and self.tool == "node"
                and e.key() in (Qt.Key.Key_C, Qt.Key.Key_L, Qt.Key.Key_S, Qt.Key.Key_B, Qt.Key.Key_Delete)
                and not (e.modifiers() & Qt.KeyboardModifier.ControlModifier)):
            e.accept()
            return True
        return super().event(e)

    def _line_shift_preview(self, shift):
        """Shift gedrückt/losgelassen: Vorschau der Polylinie sofort waagrecht/senkrecht bzw. frei."""
        d = self._draw
        if not d or d.get("kind") != "line" or not d["pts"] or "raw" not in d:
            return
        d["cur"] = ortho_point(d["pts"][-1], d["raw"]) if shift else d["raw"]
        self._draw_preview()

    def keyReleaseEvent(self, e):
        if self.tool == "line" and e.key() == Qt.Key.Key_Shift:
            self._line_shift_preview(False)
        super().keyReleaseEvent(e)

    def keyPressEvent(self, e):
        if self.tool == "line" and self._draw and e.key() == Qt.Key.Key_Shift:
            self._line_shift_preview(True)
            return
        if self.tool == "line" and self._draw:
            if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._finish_line(False)
                return
            if e.key() == Qt.Key.Key_Escape:
                self._cancel_draw()
                return
        if self.tool != "select" and e.key() == Qt.Key.Key_Escape:
            self.set_tool("select")
            return
        if self.tool == "node":
            keys = {Qt.Key.Key_Delete: "delete", Qt.Key.Key_Backspace: "delete", Qt.Key.Key_C: "curve",
                    Qt.Key.Key_L: "line", Qt.Key.Key_S: "smooth", Qt.Key.Key_B: "break", Qt.Key.Key_A: "start"}
            if e.key() in keys and not (e.modifiers() & Qt.KeyboardModifier.ControlModifier):
                self.node_command(keys[e.key()])
                return
        mods = e.modifiers()
        small, step, large = self.nudge_steps          # Pfeiltasten: ohne / Shift / Strg, einstellbar
        if mods & Qt.KeyboardModifier.ControlModifier:  # (Strg+Shift+Pfeil ist „Ausrichten“)
            step = small
        elif mods & Qt.KeyboardModifier.ShiftModifier:
            step = large
        moves = {Qt.Key.Key_Left: (-step, 0), Qt.Key.Key_Right: (step, 0),
                 Qt.Key.Key_Up: (0, step), Qt.Key.Key_Down: (0, -step)}
        if e.key() in moves and self.selected_ids():
            self.aboutToModify.emit("Verschieben (Tastatur)")
            dx, dy = moves[e.key()]
            for i in self.selected_ids():
                gi = self.graphics[i]
                gi.item.x += dx
                gi.item.y += dy
                gi.sync_from_model()
                self.itemMoved.emit(i)
            self.update_overlay()
            return
        if e.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.deleteRequested.emit()
            return
        super().keyPressEvent(e)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if files:
            self.filesDropped.emit(files)
            e.acceptProposedAction()
