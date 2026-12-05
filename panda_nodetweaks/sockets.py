"""Where a node's sockets are, and what is wired to them.

The node editor doesn't expose its sockets, so they are worked out (checked on
JOS 2026-12): the output is at (x + 60, y + 40); the inputs are on the top edge (y),
26 apart, in the order 1, 2, 0, 3, 4... of the inputs shown, input 0 at x + 60.
A wired input other than 0 whose source lies beyond the box's side moves to that
side and drops out of the row; repeating inputs (Merge's A2, A3...) show one free
slot once all are used. JOS also reorders the row by where wired inputs come from,
which isn't modelled: a preview names the input it means.

node_inputs.json lists every type's inputs, input 0 first ({type: {"inputs": [...],
"repeat": name, "multi": name}}), from jos-mcp list_node_types (JOS 2026-12).
"""
import json
import os

import jos

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "node_inputs.json")) as _f:
    INPUT_INFO = json.load(_f)
GENERIC = {"inputs": ["input"]}   # a type the list doesn't know (an OpenFX plugin...)

PORT_X, OUT_DY, SLOT = 60.0, 40.0, 26.0


def info(node_type):
    return INPUT_INFO.get(node_type, GENERIC)


def output_point(x, y):
    return (x + PORT_X, y + OUT_DY)


def snapshot():
    """{name: {"type", "x", "y", "inputs": {index: source name}}}: the graph as plain data."""
    snap = {}
    for n in jos.all_nodes():
        i = info(n.type)
        count = len(i["inputs"]) + (16 if i.get("repeat") else 0)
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


def moved(snap, name, pos):
    """The snapshot with one node at another position."""
    here = dict(snap)
    here[name] = dict(snap[name], x=pos[0], y=pos[1])
    return here


def top_row(name, snap, pos):
    """[(index, label, (x, y), connected)] for the sockets on the node's top edge,
    left to right, the node being at pos; scene coordinates."""
    s = snap[name]
    i = info(s["type"])
    if not i["inputs"]:
        return []
    names, ins, multi = i["inputs"], s["inputs"], i.get("multi")
    if multi:   # a Scene: every object on one socket
        shown = [(0, names[0])]
    elif s["type"] == "Blend":   # 1..12 shown as they fill, then mask
        last = max([k for k in ins if k < 12], default=-1)
        shown = [(k, names[k]) for k in range(min(max(3, last + 2), 12))] + [(12, names[12])]
    else:
        shown = list(enumerate(names))
        rep = i.get("repeat")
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
        if src is not None and k != 0 and not multi and abs(src["x"] - x) > 75:
            continue   # wired from beyond the box's side: JOS puts the socket there
        row.append((k, label))
    if not row:
        return []
    order = [row[1], row[2], row[0]] + row[3:] if len(row) >= 3 else row[::-1]
    centre = order.index(row[0])
    return [(k, label, (x + PORT_X + (n - centre) * SLOT, y), k in ins and not multi)
            for n, (k, label) in enumerate(order)]


def free_inputs(row):
    """A top row's free sockets, the default one (input 0, else the lowest free) first."""
    return sorted((r for r in row if not r[3]), key=lambda r: r[0])


def wiring(snap, name):
    """What feeds the node and what it feeds: to see whether JOS rewired it."""
    feeds = sorted((other, k) for other, s in snap.items()
                   for k, src in s["inputs"].items() if src == name)
    return (sorted(snap[name]["inputs"].items()), feeds)
