"""D + left click on a node deletes it.

JOS's own Delete does the work (wires healed, one undo step): the tool clears the
selection, lets JOS's press select the node under the cursor, then sends Delete.
D is swallowed while held and sent on to JOS on release when no click happened, so
D tapped alone still toggles Disable (on release instead of press).
"""
from PySide6 import QtCore, QtGui, QtWidgets

import jos

from . import log

Qt, E = QtCore.Qt, QtCore.QEvent


class DeleteTool:
    def __init__(self):
        self.d_down = False      # D held over the node editor
        self.d_used = False      # a click happened while it was held
        self.clicking = False    # between our D+click press and its release
        self.replaying = False   # sending keys to JOS ourselves

    def key(self, view, ev):
        """D in the node editor. True: swallow the event."""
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
            self.send_keys(view, Qt.Key_D, "d")
        return True

    def mouse(self, view, ev):
        """Mouse events on the node editor's viewport. True: swallow the event."""
        t = ev.type()
        if t == E.MouseButtonPress and self.d_down and ev.button() == Qt.LeftButton:
            self.d_used, self.clicking = True, True
            jos.select([])
            return False  # JOS's press selects the node under the cursor
        if not self.clicking:
            return False
        if t in (E.MouseMove, E.MouseButtonDblClick):
            return True   # no dragging while deleting
        if t == E.MouseButtonRelease and ev.button() == Qt.LeftButton:
            self.clicking = False
            QtCore.QTimer.singleShot(0, lambda: self.delete_selected(view))
        return False

    def reset(self):
        self.d_down = False  # D released elsewhere: don't stay armed

    def delete_selected(self, view):
        try:
            if len(jos.selected_nodes()) != 1:
                return  # clicked empty space or a wire
            view.setFocus(Qt.OtherFocusReason)
            self.send_keys(view, Qt.Key_Delete, "")
        except Exception:
            import traceback
            log("D+click failed\n" + traceback.format_exc())

    def send_keys(self, view, key, text):
        self.replaying = True
        try:
            for kind in (E.KeyPress, E.KeyRelease):
                QtWidgets.QApplication.sendEvent(view, QtGui.QKeyEvent(kind, key, Qt.NoModifier, text))
        finally:
            self.replaying = False
