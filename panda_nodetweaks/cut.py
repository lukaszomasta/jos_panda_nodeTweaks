"""Shift + left drag from empty space or a wire cuts every wire the stroke crosses.

The stroke is drawn as a red dashed line; on release the wires it crosses are
disconnected as one undo step. Shift+click on a node is left to JOS (it adds the
node to the selection).
"""
from PySide6 import QtCore, QtGui, QtWidgets

import jos

from . import editor, log

Qt, E = QtCore.Qt, QtCore.QEvent


def segments_cross(p1, p2, q1, q2):
    def orient(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    d1, d2 = orient(q1, q2, p1), orient(q1, q2, p2)
    d3, d4 = orient(p1, p2, q1), orient(p1, p2, q2)
    return (d1 > 0) != (d2 > 0) and (d3 > 0) != (d4 > 0)


def polylines_cross(a, b):
    for i in range(len(a) - 1):
        for j in range(len(b) - 1):
            if segments_cross(a[i], a[i + 1], b[j], b[j + 1]):
                return True
    return False


def wires_crossed(view, stroke):
    """[(node, input index)] for the wires a scene-space stroke crosses."""
    boxes = editor.node_boxes(view)
    if not boxes:
        return []
    lo_x = min(p[0] for p in stroke); hi_x = max(p[0] for p in stroke)
    lo_y = min(p[1] for p in stroke); hi_y = max(p[1] for p in stroke)
    cuts = set()
    for start, far, outline in editor.wire_outlines(view):
        if (max(p[0] for p in outline) < lo_x or min(p[0] for p in outline) > hi_x or
                max(p[1] for p in outline) < lo_y or min(p[1] for p in outline) > hi_y):
            continue
        if not polylines_cross(stroke, outline):
            continue
        # The wire runs from the node nearest its start to an input of one near its far end.
        source = min(boxes, key=lambda k: editor.box_distance(start[0], start[1], boxes[k]))
        for name in sorted(boxes, key=lambda k: editor.box_distance(far[0], far[1], boxes[k]))[:3]:
            node = jos.node(name)
            found = False
            for k in range(64):
                feeder = node.input(k)
                if feeder is not None and feeder.name == source:
                    cuts.add((name, k))
                    found = True
            if found:
                break
    return sorted(cuts)


class CutOverlay(QtWidgets.QWidget):
    """The cut stroke, drawn over the viewport; clicks go through it."""

    def __init__(self, viewport):
        super().__init__(viewport)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setGeometry(viewport.rect())
        self.points = []
        self.show()

    def paintEvent(self, _event):
        if len(self.points) < 2:
            return
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setPen(QtGui.QPen(QtGui.QColor(255, 80, 60), 2, Qt.DashLine))
        p.drawPolyline(QtGui.QPolygonF([QtCore.QPointF(*pt) for pt in self.points]))
        p.end()


class CutTool:
    def __init__(self):
        self.cut = None   # (view, overlay) while a cut is going on

    @property
    def active(self):
        return self.cut is not None

    def mouse(self, view, viewport, ev, d_down):
        """Mouse events on the node editor's viewport. True: swallow the event."""
        t = ev.type()
        pos = ev.position()
        if self.cut is None:
            if (t == E.MouseButtonPress and ev.button() == Qt.LeftButton
                    and ev.modifiers() == Qt.ShiftModifier and not d_down):
                gv = editor.as_graphics_view(view)
                if editor.point_on_node(gv, gv.mapToScene(pos.toPoint())):
                    return False  # Shift+click on a node: JOS's own (add to selection)
                overlay = CutOverlay(viewport)
                overlay.points.append((pos.x(), pos.y()))
                self.cut = (gv, overlay)
                return True
            return False
        gv, overlay = self.cut
        if t == E.MouseMove:
            overlay.points.append((pos.x(), pos.y()))
            overlay.update()
            return True
        if t == E.MouseButtonRelease and ev.button() == Qt.LeftButton:
            overlay.points.append((pos.x(), pos.y()))
            points = list(overlay.points)
            self.shutdown()
            self.apply(gv, points)
        return True  # other buttons, double clicks: swallowed during a cut

    def shutdown(self):
        if self.cut is not None:
            self.cut[1].hide()
            self.cut[1].deleteLater()
        self.cut = None

    def apply(self, gv, points):
        try:
            if len(points) < 2:
                return
            stroke = []
            for x, y in points:
                s = gv.mapToScene(QtCore.QPoint(int(x), int(y)))
                stroke.append((s.x(), s.y()))
            cuts = wires_crossed(gv, stroke)
            if not cuts:
                return
            with jos.undo_group("Cut %d wire%s" % (len(cuts), "" if len(cuts) == 1 else "s")):
                # Highest input first: a Scene's multi-input shifts later inputs up.
                for name, k in sorted(cuts, key=lambda c: (c[0], -c[1])):
                    jos.node(name).set_input(k, None)
            jos.refresh()
        except Exception:
            import traceback
            log("cut failed\n" + traceback.format_exc())
