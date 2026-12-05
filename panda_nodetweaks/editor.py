"""Reading JOS's node editor: the view, node boxes and wires.

JOS has no Python API for its node editor (the C++ class jos::ui::NodeGraphView, a
QGraphicsView), so this reads its scene. What it relies on (checked on JOS 2026-12):

- node items have z 1 or more (a selected node is raised to 1.5); a node's box has
  its centre x at node.x + 60 and contains the point (node.x + 60, node.y + 15);
- wire items have z 0, and their shape is the wire's closed outline: it starts and
  ends at the source node's output, its far end at the input the wire feeds.

Every function here reads the scene and returns plain numbers. Never keep a
QGraphicsItem: JOS rebuilds its items when the graph changes, and touching a stale
one crashes JOS.
"""
from PySide6 import QtCore, QtWidgets

import jos

VIEW_CLASS = "jos::ui::NodeGraphView"
WIRE_Z = 0.0


def node_view(obj):
    """The node editor obj is, or whose viewport it is; else None."""
    if not isinstance(obj, QtWidgets.QWidget):
        return None
    if obj.metaObject().className() == VIEW_CLASS:
        return obj
    parent = obj.parentWidget()
    if parent is not None and parent.metaObject().className() == VIEW_CLASS:
        return parent
    return None


def is_viewport(obj):
    """Whether obj is a node editor's viewport (where its mouse events arrive)."""
    return node_view(obj) is not None and obj.metaObject().className() != VIEW_CLASS


def as_graphics_view(view):
    if isinstance(view, QtWidgets.QGraphicsView):
        return view
    import shiboken6
    return shiboken6.wrapInstance(shiboken6.getCppPointer(view)[0], QtWidgets.QGraphicsView)


def is_node_item(item):
    return item.zValue() >= 1.0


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


def node_at(view, scene_point):
    """(name, {name: box}) for the node under a scene point, or (None, boxes)."""
    boxes = node_boxes(view)
    x, y = scene_point.x(), scene_point.y()
    hits = [k for k, b in boxes.items() if b[0] <= x <= b[0] + b[2] and b[1] <= y <= b[1] + b[3]]
    if not hits:
        return None, boxes
    return min(hits, key=lambda k: boxes[k][2] * boxes[k][3]), boxes
