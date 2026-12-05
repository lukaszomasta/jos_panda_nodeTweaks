"""panda_nodetweaks: node editor tweaks for JOS Compositor.

  D + left click on a node   deletes it (delete.py).
  Shift + left drag          cuts the wires the stroke crosses (cut.py).
  Z held while dragging      kissing: connects the dragged node to the node it
  a node                     nears, A or Shift picking the input (kiss.py).

One application-level event filter (tweaks.py) watches the node editor and hands
events to the three tools. editor.py reads the editor's scene, sockets.py works out
where each node's inputs are. Everything here needs the app (PySide6 and a node
editor): the plugin's menu.py calls install().

Run from the Script Editor:
    import panda_nodetweaks
    panda_nodetweaks.reload()      # after editing the code
    panda_nodetweaks.uninstall()   # off until the next start
"""
import sys

NAME = "jos_panda_nodeTweaks"
_ATTR = "_jos_panda_nodetweaks"   # where the running filter is kept, across reloads


def log(message):
    print("%s: %s" % (NAME, message))


def install():
    """Starts the tweaks (replacing a running copy). Returns the event filter."""
    from PySide6 import QtWidgets
    from .tweaks import NodeTweaks

    uninstall()
    tweaks = NodeTweaks()
    QtWidgets.QApplication.instance().installEventFilter(tweaks)
    setattr(sys, _ATTR, tweaks)
    log("D+click delete, Shift+drag cut, Z+drag kissing (A/Shift: next input) on")
    return tweaks


def uninstall():
    """Stops the running tweaks, if any."""
    tweaks = getattr(sys, _ATTR, None)
    if tweaks is None:
        return
    from PySide6 import QtWidgets
    QtWidgets.QApplication.instance().removeEventFilter(tweaks)
    tweaks.shutdown()
    setattr(sys, _ATTR, None)


def reload():
    """Re-imports the package from disk and installs it again: for editing the code."""
    import importlib
    uninstall()
    for name in [m for m in sys.modules if m == __name__ or m.startswith(__name__ + ".")]:
        del sys.modules[name]
    return importlib.import_module(__name__).install()
