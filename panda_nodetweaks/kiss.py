"""Kissing: hold Z while dragging a node to connect it to the node it nears.

Z shows a glowing pip on an input (the dragged node's own while no node is near).
Bring the dragged node's output near another node's inputs, or its inputs near
another node's output (KISS_RADIUS_PX on screen): a line, the pip and an outline
show the input it will connect to. A or Shift steps to the next free input. Letting
go of Z connects it there and then, as one undo step; so does letting go of the
mouse with Z still held. A connected input is never replaced, and a node JOS has
wired itself (dropped on a wire: Insert) is left alone.

The tool only watches the drag (JOS moves the node as usual); it swallows Z, and
A or Shift during a Z drag.
"""
import math

from PySide6 import QtCore, QtGui, QtWidgets

import jos

from . import editor, log, sockets

Qt, E = QtCore.Qt, QtCore.QEvent

KISS_RADIUS_PX = 80.0   # how close an output and an input have to be, on screen, at any zoom


def kiss_target(dragged, pos, snap, radius):
    """(consumer, source, [free sockets of consumer], source output point) or None,
    for the dragged node at pos; scene coordinates."""
    def dist(a, b):
        return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
    here = sockets.moved(snap, dragged, pos)
    out_pt = sockets.output_point(*pos)
    my_all = sockets.top_row(dragged, here, pos)
    my_free = sockets.free_inputs(my_all)
    best, best_d = None, radius
    for other, s in here.items():
        if other == dragged:
            continue
        row = sockets.top_row(other, here, (s["x"], s["y"]))
        free = sockets.free_inputs(row)
        if free:                      # dragged feeds other
            d = min(dist(out_pt, r[2]) for r in row)
            if d < best_d:
                best, best_d = (other, dragged, free, out_pt), d
        if my_free:                   # other feeds dragged
            o_out = sockets.output_point(s["x"], s["y"])
            d = min(dist(o_out, r[2]) for r in my_all)
            if d < best_d:
                best, best_d = (dragged, other, my_free, o_out), d
    return best


class KissOverlay(QtWidgets.QWidget):
    """The preview, over the viewport: a glowing, pulsing pip on the chosen input, its
    label, a line from the source's output and an outline round the node it goes into."""
    COLOUR = QtGui.QColor(110, 255, 140)
    DARK = QtGui.QColor(10, 10, 10, 230)

    def __init__(self, viewport):
        super().__init__(viewport)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setGeometry(viewport.rect())
        self.pip = None       # (point, label) in viewport pixels
        self.line = None      # (from, to), or None with no node near
        self.others = []      # the other free sockets' points
        self.box = None       # (x, y, w, h) of the node it goes into
        self.phase = 0
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.pulse)
        self.timer.start(40)
        self.show()

    def clear(self):
        self.pip, self.line, self.others, self.box = None, None, [], None
        self.update()

    def pulse(self):
        self.phase = (self.phase + 1) % 25
        if self.pip is not None:
            self.update()

    def paintEvent(self, _event):
        if self.pip is None:
            return
        glow = 0.5 + 0.5 * math.sin(self.phase / 25.0 * 2 * math.pi)
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        c = self.COLOUR
        (px, py), label = self.pip
        pip = QtCore.QPointF(px, py)
        if self.box is not None:
            r = QtCore.QRectF(*self.box).adjusted(-4, -4, 4, 4)
            for width, alpha in ((10, 50), (6, 90)):
                p.setPen(QtGui.QPen(QtGui.QColor(c.red(), c.green(), c.blue(), alpha), width))
                p.drawRoundedRect(r, 8, 8)
            p.setPen(QtGui.QPen(c, 2))
            p.drawRoundedRect(r, 8, 8)
        if self.line is not None:
            a, b = (QtCore.QPointF(*q) for q in self.line)
            p.setPen(QtGui.QPen(self.DARK, 8, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(a, b)
            p.setPen(QtGui.QPen(c, 4, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(a, b)
            p.setPen(QtGui.QPen(self.DARK, 2))
            p.setBrush(c)
            p.drawEllipse(a, 6, 6)
        p.setBrush(Qt.NoBrush)
        for pt in self.others:
            p.setPen(QtGui.QPen(self.DARK, 5))
            p.drawEllipse(QtCore.QPointF(*pt), 8, 8)
            p.setPen(QtGui.QPen(c, 2))
            p.drawEllipse(QtCore.QPointF(*pt), 8, 8)
        # the chosen input: a pulsing halo, then a solid pip
        p.setPen(Qt.NoPen)
        for radius, alpha in ((26, 40), (19, 70), (14, 110)):
            p.setBrush(QtGui.QColor(c.red(), c.green(), c.blue(), int(alpha * (0.5 + glow))))
            p.drawEllipse(pip, radius + 4 * glow, radius + 4 * glow)
        p.setPen(QtGui.QPen(self.DARK, 3))
        p.setBrush(c)
        p.drawEllipse(pip, 10, 10)
        font = p.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.25)
        p.setFont(font)
        rect = p.fontMetrics().boundingRect(label).adjusted(-8, -4, 8, 4)
        rect.moveBottomLeft(QtCore.QPoint(int(px) + 16, int(py) - 14))
        p.setPen(QtGui.QPen(c, 2))
        p.setBrush(self.DARK)
        p.drawRoundedRect(QtCore.QRectF(rect), 6, 6)
        p.setPen(c)
        p.drawText(rect, Qt.AlignCenter, label)
        p.end()


class KissTool:
    def __init__(self):
        self.drag = None     # the node drag being watched
        self.z_down = False  # Z held: kissing on

    # ------------------------------------------------------------ mouse
    def mouse(self, view, viewport, ev, d_down):
        """Mouse events on the node editor's viewport; never swallows them."""
        t = ev.type()
        if t == E.MouseButtonPress:
            self.end_drag()
            if ev.button() != Qt.LeftButton or ev.modifiers() != Qt.NoModifier or d_down:
                return
            gv = editor.as_graphics_view(view)
            sp = gv.mapToScene(ev.position().toPoint())
            name, boxes = editor.node_at(gv, sp)
            if name is None:
                return
            selected = [n.name for n in jos.selected_nodes()]
            if name in selected and len(selected) > 1:
                return   # a group moves together: no kissing
            snap = sockets.snapshot()
            origin = (snap[name]["x"], snap[name]["y"])
            self.drag = {"view": gv, "viewport": viewport, "name": name, "boxes": boxes,
                         "start": (sp.x(), sp.y()), "origin": origin, "pos": origin,
                         "snap": snap, "overlay": None, "target": None, "pick": 0, "choice": None}
            if self.z_down:
                self.update()
            return
        d = self.drag
        if d is None:
            return
        if t == E.MouseMove and (ev.buttons() & Qt.LeftButton):
            sp = d["view"].mapToScene(ev.position().toPoint())
            d["pos"] = (d["origin"][0] + sp.x() - d["start"][0], d["origin"][1] + sp.y() - d["start"][1])
            self.update()
        elif t == E.MouseButtonRelease and ev.button() == Qt.LeftButton:
            choice = d["choice"] if self.z_down else None
            name, before = d["name"], sockets.wiring(d["snap"], d["name"])
            self.end_drag()
            if choice is not None:
                # After JOS has handled the release and stored the move.
                QtCore.QTimer.singleShot(0, lambda: self.connect(*choice, dragged=name, before=before))

    # ------------------------------------------------------------ keys
    def key(self, ev):
        """Z anywhere; A or Shift during a Z drag. True: swallow the event.
        Keys count wherever the focus is: a drag holds the mouse, not the focus."""
        t, key = ev.type(), ev.key()
        if t == E.ShortcutOverride:
            if self.drag is not None and key in (Qt.Key_Z, Qt.Key_A):
                ev.accept()   # keeps their shortcuts (A: Show alpha) from firing mid-drag
                return True
            return False
        if key == Qt.Key_Z and ev.modifiers() in (Qt.NoModifier, Qt.KeypadModifier):
            if not ev.isAutoRepeat():
                self.z_down = t == E.KeyPress
                if self.drag is not None:
                    if not self.z_down:
                        self.connect_now()   # letting go of Z connects
                    self.update()
            return self.drag is not None
        if self.drag is not None and self.z_down and key in (Qt.Key_A, Qt.Key_Shift):
            if t == E.KeyPress and not ev.isAutoRepeat():
                self.drag["pick"] += 1
                self.update()
            return True
        return False

    def reset(self):
        self.z_down = False

    def shutdown(self):
        self.end_drag()
        self.z_down = False

    # ------------------------------------------------------------ preview
    def update(self):
        """Recomputes the target and redraws the preview, from the drag's last position."""
        d = self.drag
        gv = d["view"]
        d["choice"] = None
        if d["overlay"] is None:
            d["overlay"] = KissOverlay(d["viewport"])
        ov = d["overlay"]
        if not self.z_down:
            ov.clear()
            return

        def to_view(pt):
            v = gv.mapFromScene(QtCore.QPointF(*pt))
            return (v.x(), v.y())

        def box_view(name):
            b = d["boxes"].get(name)
            if b is None:
                return None
            if name == d["name"]:   # it moves with the drag
                b = (b[0] + d["pos"][0] - d["origin"][0], b[1] + d["pos"][1] - d["origin"][1], b[2], b[3])
            tl, br = to_view((b[0], b[1])), to_view((b[0] + b[2], b[1] + b[3]))
            return (tl[0], tl[1], br[0] - tl[0], br[1] - tl[1])

        def labelled(text, free):
            return text + ("   A: next" if len(free) > 1 else "")

        radius = KISS_RADIUS_PX / max(gv.transform().m11(), 1e-3)
        target = kiss_target(d["name"], d["pos"], d["snap"], radius)
        if target is None:
            # No node near: the dragged node's own input that A/Shift picks
            # (its output if it has no free input).
            here = sockets.moved(d["snap"], d["name"], d["pos"])
            free = sockets.free_inputs(sockets.top_row(d["name"], here, d["pos"]))
            if d["target"] is not None:
                d["target"], d["pick"] = None, 0
            if free:
                k, label, pt, _ = free[d["pick"] % len(free)]
                ov.pip = (to_view(pt), labelled(label, free))
                ov.others = [to_view(r[2]) for r in free if r[0] != k]
            else:
                ov.pip = (to_view(sockets.output_point(*d["pos"])), "output")
                ov.others = []
            ov.line, ov.box = None, None
            ov.update()
            return
        consumer, source, free, src_pt = target
        if d["target"] != (consumer, source):
            d["target"], d["pick"] = (consumer, source), 0
        k, label, in_pt, _ = free[d["pick"] % len(free)]
        d["choice"] = (consumer, source, k)
        ov.line = (to_view(src_pt), to_view(in_pt))
        ov.pip = (to_view(in_pt), labelled(label, free))
        ov.others = [to_view(r[2]) for r in free if r[0] != k]
        ov.box = box_view(consumer if consumer != d["name"] else source)
        ov.update()

    def end_drag(self):
        if self.drag is not None and self.drag["overlay"] is not None:
            self.drag["overlay"].hide()
            self.drag["overlay"].deleteLater()
        self.drag = None

    # ------------------------------------------------------------ connecting
    def connect_now(self):
        """Z let go mid-drag: connect what the preview shows, and keep dragging."""
        d = self.drag
        choice = d["choice"]
        if choice is None:
            return
        name, before = d["name"], sockets.wiring(d["snap"], d["name"])

        def go():
            self.connect(*choice, dragged=name, before=before)
            if self.drag is d:
                d["snap"] = sockets.snapshot()   # the new wire counts from here on
                self.update()
        QtCore.QTimer.singleShot(0, go)

    def connect(self, consumer, source, k, dragged, before):
        try:
            c, s = jos.node(consumer), jos.node(source)
            if c is None or s is None:
                return
            if sockets.wiring(sockets.snapshot(), dragged) != before:
                return   # JOS wired the drop itself (dropped on a wire: Insert)
            try:
                with jos.undo_group("Kiss connect"):
                    if sockets.info(c.type).get("multi"):
                        c.add_input(s)
                    elif c.input(k) is None:
                        c.set_input(k, s)
            except RuntimeError as e:  # a cycle, an image into a 3D input...
                log("no kiss %s -> %s: %s" % (source, consumer, e))
            jos.refresh()
        except Exception:
            import traceback
            log("kiss failed\n" + traceback.format_exc())
