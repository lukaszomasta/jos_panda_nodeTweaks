"""jos_panda_nodeTweaks: node editor tweaks for JOS Compositor.

  D + left click on a node   deletes it (JOS's own Delete: wires healed, one undo step).
  D alone                    still toggles Disable, on key release instead of press.
  Shift + left drag          from empty space or a wire: cuts every wire the stroke
                             crosses (one undo step). Shift+click on a node still
                             adds it to the selection.
  Z held while dragging      kissing: Z shows a glowing pip on an input (the dragged
  a node                     node's own while no node is near). Bring the dragged
                             node's output near another node's inputs, or its inputs
                             near another's output (80 screen px): a line, the pip
                             and an outline show the input it will connect to. A (or
                             Shift) steps to the next free input. Letting go of Z
                             connects it there and then (one undo step); so does
                             letting go of the mouse with Z still held. Nothing
                             connected is ever replaced.

How the editor's scene is read (checked on JOS 2026-12): node items have z 1 or more
(a selected node is raised to 1.5), their box's centre x at node.x + 60 and the
point (x + 60, y + 15) inside it; wire items have z 0 and a shape that is the
wire's closed outline, starting and ending at the source node's output, its far end
at the input it feeds. Sockets: output at (x + 60, y + 40); the inputs on the top
edge (y) 26 apart, in the order 1, 2, 0, 3, 4... of the inputs shown, input 0 at
x + 60. A wired input other than 0 whose source lies beyond the box's side moves to
that side and drops out of the row (and JOS also reorders the top row by where
wired inputs come from, which isn't modelled: the pip's label names the input); repeating inputs (Merge's A2, A3...) show one free slot once all are used.

One application-level event filter watches the node editor (jos::ui::NodeGraphView)
and its viewport. Nothing here keeps a QGraphicsItem between events: the editor
rebuilds its items when the graph changes, and a stale item crashes JOS.

Install: put this folder in JOS's user plugin folder (or a folder on JOS_PLUGIN_PATH)
and restart JOS. See README.md.
"""
import json
import os
import sys
import traceback

import jos

VIEW_CLASS = "jos::ui::NodeGraphView"
PLUGIN_NAME = "jos_panda_nodeTweaks"


def _plugin_dir():
    """This plugin's folder: from __file__ when JOS loads it, else (run from the
    Script Editor) looked up in the user plugin folder and on JOS_PLUGIN_PATH."""
    if "__file__" in globals():
        return os.path.dirname(os.path.realpath(__file__))
    from PySide6 import QtCore
    roots = [os.path.join(QtCore.QStandardPaths.writableLocation(
        QtCore.QStandardPaths.AppDataLocation), "plugins")]
    roots += [r for r in os.environ.get("JOS_PLUGIN_PATH", "").split(os.pathsep) if r]
    for root in roots:
        here = os.path.join(root, PLUGIN_NAME)
        if os.path.isfile(os.path.join(here, "node_inputs.json")):
            return here
    raise RuntimeError("can't find the %s folder (with node_inputs.json)" % PLUGIN_NAME)


def _install():
    from PySide6 import QtCore, QtGui, QtWidgets

    Qt, E = QtCore.Qt, QtCore.QEvent
    KEY_EVENTS = (E.KeyPress, E.KeyRelease)
    MOUSE_EVENTS = (E.MouseButtonPress, E.MouseButtonRelease, E.MouseMove, E.MouseButtonDblClick)

    def node_view(obj):
        """The NodeGraphView obj is, or whose viewport it is; else None."""
        if not isinstance(obj, QtWidgets.QWidget):
            return None
        if obj.metaObject().className() == VIEW_CLASS:
            return obj
        parent = obj.parentWidget()
        if parent is not None and parent.metaObject().className() == VIEW_CLASS:
            return parent
        return None

    def as_graphics_view(view):
        if isinstance(view, QtWidgets.QGraphicsView):
            return view
        import shiboken6
        return shiboken6.wrapInstance(shiboken6.getCppPointer(view)[0], QtWidgets.QGraphicsView)

    # ------------------------------------------------------------ scene reading
    # Each function reads the scene and returns plain numbers: no item outlives the call.
    WIRE_Z = 0.0

    def is_node_item(item):
        return item.zValue() >= 1.0   # 1, or 1.5 when selected

    def node_boxes(view):
        """{node name: (x, y, w, h)} in scene coordinates, for the graph shown."""
        rects = [i.sceneBoundingRect() for i in view.scene().items() if is_node_item(i)]
        boxes = {}
        for n in jos.all_nodes():
            anchor = QtCore.QPointF(n.x + 60, n.y + 15)
            inside = [r for r in rects if r.contains(anchor)]
            if inside:
                r = min(inside, key=lambda r: r.width() * r.height())
                boxes[n.name] = (r.x(), r.y(), r.width(), r.height())
        return boxes

    def wire_outlines(view, samples=80):
        """[(start point, far point, outline polyline)] for every wire, scene coordinates."""
        out = []
        for item in view.scene().items():
            if item.zValue() != WIRE_Z:
                continue
            path = item.mapToScene(item.shape())
            pts = [path.pointAtPercent(t / float(samples)) for t in range(samples + 1)]
            pts = [(p.x(), p.y()) for p in pts]
            start = pts[0]
            far = max(pts, key=lambda p: (p[0] - start[0]) ** 2 + (p[1] - start[1]) ** 2)
            out.append((start, far, pts))
        return out

    def box_distance(px, py, box):
        dx = max(box[0] - px, 0.0, px - (box[0] + box[2]))
        dy = max(box[1] - py, 0.0, py - (box[1] + box[3]))
        return (dx * dx + dy * dy) ** 0.5

    def point_on_node(view, scene_point):
        return any(is_node_item(i) and i.sceneBoundingRect().contains(scene_point)
                   for i in view.scene().items(scene_point))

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
        """[(node, input index)] for the wires the scene-space stroke crosses."""
        boxes = node_boxes(view)
        if not boxes:
            return []
        lo_x = min(p[0] for p in stroke); hi_x = max(p[0] for p in stroke)
        lo_y = min(p[1] for p in stroke); hi_y = max(p[1] for p in stroke)
        cuts = set()
        for start, far, outline in wire_outlines(view):
            if (max(p[0] for p in outline) < lo_x or min(p[0] for p in outline) > hi_x or
                    max(p[1] for p in outline) < lo_y or min(p[1] for p in outline) > hi_y):
                continue
            if not polylines_cross(stroke, outline):
                continue
            source = min(boxes, key=lambda k: box_distance(start[0], start[1], boxes[k]))
            for name in sorted(boxes, key=lambda k: box_distance(far[0], far[1], boxes[k]))[:3]:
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
            pen = QtGui.QPen(QtGui.QColor(255, 80, 60), 2, Qt.DashLine)
            p.setPen(pen)
            p.drawPolyline(QtGui.QPolygonF([QtCore.QPointF(*pt) for pt in self.points]))
            p.end()

    # ------------------------------------------------------------ sockets
    # {type: {"inputs": [names, input 0 first], "repeat": name, "multi": name}},
    # from jos-mcp list_node_types (2026-12).
    with open(os.path.join(_plugin_dir(), "node_inputs.json")) as f:
        INPUT_INFO = json.load(f)
    GENERIC = {"inputs": ["input"]}   # a type the list doesn't know (an OpenFX plugin...)
    PORT_X, OUT_DY, SLOT = 60.0, 40.0, 26.0
    KISS_RADIUS_PX = 80.0   # on screen, whatever the zoom

    def snapshot():
        """{name: {"type", "x", "y", "inputs": {index: source name}}}: plain data."""
        snap = {}
        for n in jos.all_nodes():
            info = INPUT_INFO.get(n.type, GENERIC)
            count = len(info["inputs"]) + (16 if info.get("repeat") else 0)
            ins = {}
            for k in range(count):
                try:
                    src = n.input(k)
                except Exception:
                    break
                if src is not None:
                    ins[k] = src.name
            snap[n.name] = {"type": n.type, "x": n.x, "y": n.y, "inputs": ins}
        return snap

    def top_row(name, snap, pos):
        """[(index, label, (x, y), connected)] for the sockets on the node's top edge,
        the node being at pos; scene coordinates."""
        s = snap[name]
        info = INPUT_INFO.get(s["type"], GENERIC)
        if not info or not info["inputs"]:
            return []
        names, ins = info["inputs"], s["inputs"]
        if info.get("multi"):   # a Scene: every object on one socket
            shown = [(0, names[0])]
        elif s["type"] == "Blend":   # 1..12 shown as they fill, then mask
            last = max([k for k in ins if k < 12], default=-1)
            shown = [(k, names[k]) for k in range(min(max(3, last + 2), 12))] + [(12, names[12])]
        else:
            shown = list(enumerate(names))
            rep = info.get("repeat")
            if rep and rep in names:
                base = len(names)
                extra = sorted(k for k in ins if k >= base)
                shown += [(k, "%s%d" % (rep, k - base + 2)) for k in extra]
                if names.index(rep) in ins:   # all used: one more free slot
                    k = extra[-1] + 1 if extra else base
                    shown.append((k, "%s%d" % (rep, k - base + 2)))
        x, y = pos
        row = []
        for k, label in shown:
            src = snap.get(ins.get(k))
            if src is not None and k != 0 and not info.get("multi") and abs(src["x"] - x) > 75:
                continue   # wired from beyond the box's side: JOS puts the socket there
            row.append((k, label))
        if not row:
            return []
        order = [row[1], row[2], row[0]] + row[3:] if len(row) >= 3 else row[::-1]
        centre = order.index(row[0])
        return [(k, label, (x + PORT_X + (i - centre) * SLOT, y),
                 k in ins and not info.get("multi"))
                for i, (k, label) in enumerate(order)]

    def wiring(snap, name):
        """What feeds the node and what it feeds: to see whether JOS rewired it."""
        feeds = sorted((other, k) for other, s in snap.items()
                       for k, src in s["inputs"].items() if src == name)
        return (sorted(snap[name]["inputs"].items()), feeds)

    def free_inputs(row):
        """The row's free sockets, the default one (input 0, else the lowest free) first."""
        return sorted((r for r in row if not r[3]), key=lambda r: r[0])

    def kiss_target(dragged, pos, snap, radius):
        """(consumer, source, [free sockets of consumer], source output point) or None."""
        def dist(a, b):
            return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
        here = dict(snap)
        here[dragged] = dict(snap[dragged], x=pos[0], y=pos[1])
        out_pt = (pos[0] + PORT_X, pos[1] + OUT_DY)
        my_all = top_row(dragged, here, pos)
        my_row = free_inputs(my_all)
        best, best_d = None, radius
        for other, s in here.items():
            if other == dragged:
                continue
            row = top_row(other, here, (s["x"], s["y"]))
            free = free_inputs(row)
            if free:                      # dragged feeds other
                d = min(dist(out_pt, r[2]) for r in row)
                if d < best_d:
                    best, best_d = (other, dragged, free, out_pt), d
            if my_row:                    # other feeds dragged
                o_out = (s["x"] + PORT_X, s["y"] + OUT_DY)
                d = min(dist(o_out, r[2]) for r in my_all)
                if d < best_d:
                    best, best_d = (dragged, other, my_row, o_out), d
        return best

    class KissOverlay(QtWidgets.QWidget):
        """The kiss preview: a glowing, pulsing pip on the chosen input, its label, a
        line from the source's output and an outline round the node it goes into."""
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

        def pulse(self):
            self.phase = (self.phase + 1) % 25
            if self.pip is not None:
                self.update()

        def paintEvent(self, _event):
            if self.pip is None:
                return
            import math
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
            # the chosen input: pulsing halo, then a solid pip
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

    class NodeTweaks(QtCore.QObject):
        def __init__(self):
            super().__init__()
            self.cut = None          # (view, overlay) while a Shift+drag cut is going on
            self.drag = None         # a node drag being watched for a kiss
            self.d_down = False      # D held over the node editor
            self.d_used = False      # a click happened while it was held
            self.clicking = False    # between our D+click press and its release
            self.replaying = False   # sending the plain D back to JOS
            self.z_down = False      # Z held: kissing on

        # -------------------------------------------------------- D key
        def key(self, view, ev):
            if self.replaying or ev.key() != Qt.Key_D or ev.modifiers() not in (Qt.NoModifier, Qt.KeypadModifier):
                return False
            if ev.type() == E.KeyPress:
                if not ev.isAutoRepeat():
                    self.d_down, self.d_used = True, False
                return True
            # Release. Auto-repeat sends release/press pairs while held: ignore them.
            if ev.isAutoRepeat():
                return True
            self.d_down = False
            if not self.d_used:
                self.replay_d(view)
            return True

        def replay_d(self, view):
            self.replaying = True
            try:
                for kind in (E.KeyPress, E.KeyRelease):
                    QtWidgets.QApplication.sendEvent(view, QtGui.QKeyEvent(kind, Qt.Key_D, Qt.NoModifier, "d"))
            finally:
                self.replaying = False

        # -------------------------------------------------------- D + click
        def mouse(self, view, viewport, ev):
            t = ev.type()
            if t == E.MouseButtonPress and self.d_down and ev.button() == Qt.LeftButton:
                self.d_used, self.clicking = True, True
                jos.select([])
                return False  # JOS's press selects the node under the cursor
            if not self.clicking:
                return False
            if t == E.MouseMove:
                return True   # no dragging while deleting
            if t == E.MouseButtonDblClick:
                return True
            if t == E.MouseButtonRelease and ev.button() == Qt.LeftButton:
                self.clicking = False
                QtCore.QTimer.singleShot(0, lambda: self.delete_selected(view))
                return False
            return False

        # -------------------------------------------------------- Shift + drag cut
        def cut_mouse(self, view, viewport, ev):
            t = ev.type()
            pos = ev.position()
            if self.cut is None:
                if (t == E.MouseButtonPress and ev.button() == Qt.LeftButton
                        and ev.modifiers() == Qt.ShiftModifier and not self.d_down):
                    gv = as_graphics_view(view)
                    if point_on_node(gv, gv.mapToScene(pos.toPoint())):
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
                overlay.hide()
                overlay.deleteLater()
                self.cut = None
                self.apply_cut(gv, points)
                return True
            return True  # other buttons, double clicks: swallowed during a cut

        def apply_cut(self, gv, points):
            try:
                if len(points) < 2:
                    return
                stroke = []
                for x, y in points:
                    s = gv.mapToScene(QtCore.QPoint(int(x), int(y)))
                    stroke.append((s.x(), s.y()))
                cuts = wires_crossed(gv, stroke)  # every item read is done here
                if not cuts:
                    return
                with jos.undo_group("Cut %d wire%s" % (len(cuts), "" if len(cuts) == 1 else "s")):
                    # Highest input first: a Scene's multi-input shifts later inputs up.
                    for name, k in sorted(cuts, key=lambda c: (c[0], -c[1])):
                        jos.node(name).set_input(k, None)
                jos.refresh()
            except Exception:
                print("jos_panda_nodeTweaks: cut failed\n" + traceback.format_exc())

        # -------------------------------------------------------- kissing
        def kiss_mouse(self, view, viewport, ev):
            """Watches node drags; never swallows anything."""
            t = ev.type()
            if t == E.MouseButtonPress:
                self.end_drag()
                if ev.button() != Qt.LeftButton or ev.modifiers() != Qt.NoModifier or self.d_down:
                    return
                gv = as_graphics_view(view)
                sp = gv.mapToScene(ev.position().toPoint())
                boxes = node_boxes(gv)
                hits = [k for k, b in boxes.items()
                        if b[0] <= sp.x() <= b[0] + b[2] and b[1] <= sp.y() <= b[1] + b[3]]
                if not hits:
                    return
                name = min(hits, key=lambda k: boxes[k][2] * boxes[k][3])
                selected = [n.name for n in jos.selected_nodes()]
                if name in selected and len(selected) > 1:
                    return   # a group moves together: no kissing
                snap = snapshot()
                self.drag = {"view": gv, "viewport": viewport, "name": name, "boxes": boxes,
                             "start": (sp.x(), sp.y()), "origin": (snap[name]["x"], snap[name]["y"]),
                             "pos": (snap[name]["x"], snap[name]["y"]), "snap": snap,
                             "overlay": None, "target": None, "pick": 0, "choice": None}
                return
            if self.drag is None:
                return
            d = self.drag
            if t == E.MouseMove and (ev.buttons() & Qt.LeftButton):
                sp = d["view"].mapToScene(ev.position().toPoint())
                d["pos"] = (d["origin"][0] + sp.x() - d["start"][0], d["origin"][1] + sp.y() - d["start"][1])
                self.update_kiss()
            elif t == E.MouseButtonRelease and ev.button() == Qt.LeftButton:
                choice = d["choice"] if self.z_down else None
                name, before = d["name"], wiring(d["snap"], d["name"])
                self.end_drag()
                if choice is not None:
                    # After JOS has handled the release and stored the move.
                    QtCore.QTimer.singleShot(0, lambda: self.connect(*choice, dragged=name, before=before))

        def connect_now(self):
            """Z let go mid-drag: connect what the preview shows, and keep dragging."""
            d = self.drag
            choice = d["choice"]
            if choice is None:
                return
            name, before = d["name"], wiring(d["snap"], d["name"])

            def go():
                self.connect(*choice, dragged=name, before=before)
                if self.drag is d:
                    d["snap"] = snapshot()   # the new wire counts from here on
                    self.update_kiss()
            QtCore.QTimer.singleShot(0, go)

        def update_kiss(self):
            """Recomputes the target and redraws the preview, from the drag's last position."""
            d = self.drag
            gv = d["view"]
            d["choice"] = None
            if d["overlay"] is None:
                d["overlay"] = KissOverlay(d["viewport"])
            ov = d["overlay"]
            if not self.z_down:
                ov.pip, ov.line, ov.others, ov.box = None, None, [], None
                ov.update()
                return

            def to_view(pt):
                v = gv.mapFromScene(QtCore.QPointF(*pt))
                return (v.x(), v.y())

            def box_view(name):
                b = d["boxes"].get(name)
                if b is None:
                    return None
                if name == d["name"]:   # moved with the drag
                    b = (b[0] + d["pos"][0] - d["origin"][0], b[1] + d["pos"][1] - d["origin"][1], b[2], b[3])
                tl, br = to_view((b[0], b[1])), to_view((b[0] + b[2], b[1] + b[3]))
                return (tl[0], tl[1], br[0] - tl[0], br[1] - tl[1])

            radius = KISS_RADIUS_PX / max(gv.transform().m11(), 1e-3)
            target = kiss_target(d["name"], d["pos"], d["snap"], radius)
            if target is None:
                # No node near: show the dragged node's own input that A/Shift picks
                # (its output if it has no free input).
                here = dict(d["snap"])
                here[d["name"]] = dict(here[d["name"]], x=d["pos"][0], y=d["pos"][1])
                free = free_inputs(top_row(d["name"], here, d["pos"]))
                if d["target"] is not None:
                    d["target"], d["pick"] = None, 0
                if free:
                    k, label, pt, _ = free[d["pick"] % len(free)]
                    ov.pip = (to_view(pt), label + ("   A: next" if len(free) > 1 else ""))
                    ov.others = [to_view(r[2]) for r in free if r[0] != k]
                else:
                    ov.pip = (to_view((d["pos"][0] + PORT_X, d["pos"][1] + OUT_DY)), "output")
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
            ov.pip = (to_view(in_pt), label + ("   A: next" if len(free) > 1 else ""))
            ov.others = [to_view(r[2]) for r in free if r[0] != k]
            ov.box = box_view(consumer if consumer != d["name"] else source)
            ov.update()

        def kiss_key(self, ev):
            """Z, and A or Shift while dragging. True: swallow the event."""
            t, key = ev.type(), ev.key()
            if t == E.ShortcutOverride:
                if self.drag is not None and key in (Qt.Key_Z, Qt.Key_A):
                    ev.accept()   # keeps A's Show alpha from firing mid-drag
                    return True
                return False
            if key == Qt.Key_Z and ev.modifiers() in (Qt.NoModifier, Qt.KeypadModifier):
                if not ev.isAutoRepeat():
                    self.z_down = t == E.KeyPress
                    if self.drag is not None:
                        if not self.z_down:
                            self.connect_now()   # letting go of Z connects
                        self.update_kiss()
                return self.drag is not None
            if self.drag is not None and self.z_down and key in (Qt.Key_A, Qt.Key_Shift):
                if t == E.KeyPress and not ev.isAutoRepeat():
                    self.drag["pick"] += 1
                    self.update_kiss()
                return True
            return False

        def end_drag(self):
            if self.drag is not None and self.drag["overlay"] is not None:
                self.drag["overlay"].hide()
                self.drag["overlay"].deleteLater()
            self.drag = None

        def connect(self, consumer, source, k, dragged, before):
            try:
                c, s = jos.node(consumer), jos.node(source)
                if c is None or s is None:
                    return
                if wiring(snapshot(), dragged) != before:
                    return   # JOS wired the drop itself (dropped on a wire: Insert)
                try:
                    with jos.undo_group("Kiss connect"):
                        if INPUT_INFO.get(c.type, {}).get("multi"):
                            c.add_input(s)
                        elif c.input(k) is None:
                            c.set_input(k, s)
                except RuntimeError as e:  # a cycle, an image into a 3D input...
                    print("jos_panda_nodeTweaks: no kiss %s -> %s: %s" % (source, consumer, e))
                jos.refresh()
            except Exception:
                print("jos_panda_nodeTweaks: kiss failed\n" + traceback.format_exc())

        def delete_selected(self, view):
            try:
                picked = jos.selected_nodes()
                if len(picked) != 1:
                    return  # clicked empty space or a wire
                view.setFocus(Qt.OtherFocusReason)
                self.replaying = True
                try:
                    for kind in (E.KeyPress, E.KeyRelease):
                        QtWidgets.QApplication.sendEvent(view, QtGui.QKeyEvent(kind, Qt.Key_Delete, Qt.NoModifier))
                finally:
                    self.replaying = False
            except Exception:
                print("jos_panda_nodeTweaks: D+click failed\n" + traceback.format_exc())

        # -------------------------------------------------------- filter
        def eventFilter(self, obj, ev):
            try:
                t = ev.type()
                if t in KEY_EVENTS or t == E.ShortcutOverride:
                    # Kissing keys count wherever the focus is: a drag holds the mouse,
                    # not necessarily the keyboard focus.
                    if not self.replaying and self.kiss_key(ev):
                        return True
                    if t != E.ShortcutOverride:
                        view = node_view(obj)
                        if view is not None:
                            return self.key(view, ev)
                elif t in MOUSE_EVENTS:
                    view = node_view(obj)
                    if view is not None and obj.metaObject().className() != VIEW_CLASS:  # the viewport
                        if self.cut is not None or not self.clicking:
                            if self.cut_mouse(view, obj, ev):
                                return True
                        if self.mouse(view, obj, ev):
                            return True
                        self.kiss_mouse(view, obj, ev)
                        return False
                elif t in (E.FocusOut, E.ApplicationDeactivate):
                    if t == E.ApplicationDeactivate or node_view(obj) is not None:
                        self.d_down = False  # D released elsewhere: don't stay armed
                    if t == E.ApplicationDeactivate:
                        self.z_down = False
            except Exception:
                print("jos_panda_nodeTweaks: " + traceback.format_exc())
            return False

    tweaks = NodeTweaks()
    QtWidgets.QApplication.instance().installEventFilter(tweaks)
    return tweaks


if jos.has_ui():
    from PySide6 import QtWidgets as _QtWidgets

    _old = getattr(sys, "_jos_node_tweaks", None)
    if _old is not None:
        _QtWidgets.QApplication.instance().removeEventFilter(_old)
    try:
        sys._jos_node_tweaks = _install()
        print("jos_panda_nodeTweaks: D+click delete, Shift+drag cut, Z+drag kissing (A/Shift: next input) on")
    except Exception:
        print("jos_panda_nodeTweaks failed to start:\n" + traceback.format_exc())
