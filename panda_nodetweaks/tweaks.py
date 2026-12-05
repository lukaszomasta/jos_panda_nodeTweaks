"""The event filter: watches the node editor and hands events to the tools.

It sits on the whole application (installed by panda_nodetweaks.install()), as the
node editor's own widgets are created by JOS. Keys go to the kissing tool wherever
the focus is (a node drag holds the mouse, not the focus), then to D+click if they
reach the node editor; mouse events on the editor's viewport go to the cut, then
D+click, then kissing (which only watches).
"""
from PySide6 import QtCore

from . import editor, log
from .cut import CutTool
from .delete import DeleteTool
from .kiss import KissTool

E = QtCore.QEvent
KEY_EVENTS = (E.KeyPress, E.KeyRelease, E.ShortcutOverride)
MOUSE_EVENTS = (E.MouseButtonPress, E.MouseButtonRelease, E.MouseMove, E.MouseButtonDblClick)


class NodeTweaks(QtCore.QObject):
    def __init__(self):
        super().__init__()
        self.delete = DeleteTool()
        self.cut = CutTool()
        self.kiss = KissTool()

    def shutdown(self):
        self.cut.shutdown()
        self.kiss.shutdown()

    def eventFilter(self, obj, ev):
        try:
            t = ev.type()
            if t in KEY_EVENTS:
                if not self.delete.replaying and self.kiss.key(ev):
                    return True
                if t != E.ShortcutOverride:
                    view = editor.node_view(obj)
                    if view is not None:
                        return self.delete.key(view, ev)
            elif t in MOUSE_EVENTS:
                if editor.is_viewport(obj):
                    view = editor.node_view(obj)
                    d_down = self.delete.d_down
                    if self.cut.active or not self.delete.clicking:
                        if self.cut.mouse(view, obj, ev, d_down):
                            return True
                    if self.delete.mouse(view, ev):
                        return True
                    self.kiss.mouse(view, obj, ev, d_down)
            elif t == E.FocusOut:
                if editor.node_view(obj) is not None:
                    self.delete.reset()   # D released elsewhere: don't stay armed
            elif t == E.ApplicationDeactivate:
                self.delete.reset()
                self.kiss.reset()
        except Exception:
            import traceback
            log(traceback.format_exc())
        return False
