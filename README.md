# jos_panda_nodeTweaks

Node editor tweaks for JOS Compositor (Jungle of Sharks), as a plugin (Python + PySide6, no build step).

[![Z+drag kissing, Shift+drag cut and D+click delete in the node editor](examples/jos_ins.gif)](examples/jos_ins.webm)

*Z + drag to kiss (Shift steps through the inputs, letting go of Z connects), Shift + drag
to cut, D + click to delete. [Video (WebM)](examples/jos_ins.webm).*

| Shortcut | What it does |
|---|---|
| **D + left click** on a node | Deletes it, as JOS's own Delete does (wires healed, one undo step). D tapped alone still toggles Disable, on release. |
| **Shift + left drag** from empty space or a wire | Cuts every wire the red stroke crosses (one undo step). Shift+click on a node still adds it to the selection. |
| **Z held while dragging a node** | Kissing. A glowing pip shows an input (the dragged node's own while no node is near). Bring the dragged node's output near another node's inputs, or its inputs near another node's output, and a line, the pip and an outline show where it will connect. |
| **A or Shift** (during a Z drag) | Steps to the next free input (Merge: B, A, mask, A2...). |
| **Let go of Z** | Connects there and then (one undo step); letting go of the mouse with Z still held does too. A connected input is never replaced. |

## Install

The repository folder is the plugin. Put it in JOS's user plugin folder, keeping the
folder name `jos_panda_nodeTweaks`, and restart JOS. The user plugin folder is `plugins`
inside JOS's application data folder; create it if it isn't there.

### Linux

The plugin folder is `~/.local/share/Jungle of Sharks/JOS Compositor/plugins`.

```sh
mkdir -p ~/.local/share/"Jungle of Sharks/JOS Compositor/plugins"
cd ~/.local/share/"Jungle of Sharks/JOS Compositor/plugins"
git clone https://github.com/lukaszomasta/jos_panda_nodeTweaks.git jos_panda_nodeTweaks
```

### Windows

The plugin folder is `%APPDATA%\Jungle of Sharks\JOS Compositor\plugins`
(`C:\Users\<you>\AppData\Roaming\...`; AppData is a hidden folder: paste the path
into Explorer's address bar).

With Git (PowerShell):

```powershell
$plugins = "$env:APPDATA\Jungle of Sharks\JOS Compositor\plugins"
New-Item -ItemType Directory -Force $plugins | Out-Null
cd $plugins
git clone https://github.com/lukaszomasta/jos_panda_nodeTweaks.git jos_panda_nodeTweaks
```

Without Git: on the repository page choose **Code > Download ZIP**, extract it into the
plugin folder and rename the extracted folder from `jos_panda_nodeTweaks-main` to
`jos_panda_nodeTweaks`. The result should be
`...\plugins\jos_panda_nodeTweaks\menu.py`, not a folder nested one level deeper.

### Checking the folder, and other places

To see the plugin folder JOS uses on any system, run this in its Script Editor:

```python
from PySide6 import QtCore
print(QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.AppDataLocation) + "/plugins")
```

Or keep the plugin anywhere and add its parent folder to the `JOS_PLUGIN_PATH`
environment variable (folders separated by `:` on Linux, `;` on Windows). On Windows, for
the current user: `setx JOS_PLUGIN_PATH "D:\jos_plugins"`, then start JOS again from a new
session.

JOS's console shows `jos_panda_nodeTweaks: D+click delete, Shift+drag cut, Z+drag kissing (A/Shift: next input) on` when it has loaded.

**Update:** `git pull` in the folder (or download the ZIP again and replace the folder), then
restart JOS, or in the Script Editor:

```python
import panda_nodetweaks
panda_nodetweaks.reload()      # re-imports the code from disk and restarts the tweaks
panda_nodetweaks.uninstall()   # turns them off until the next start
```

**Uninstall:** delete the `jos_panda_nodeTweaks` folder and restart JOS.

## Layout

Like JOS's bundled plugins, `menu.py` only starts the code, which is a package beside it
(JOS puts the plugin folder on `sys.path`). There is no `init.py`: the tweaks need the app's
node editor, so there is nothing to do headless (`jos-python`, renders).

```
jos_panda_nodeTweaks/            the plugin folder
  menu.py                        app start-up: import panda_nodetweaks; install()
  panda_nodetweaks/
    __init__.py                  install(), uninstall(), reload()
    tweaks.py                    the event filter: hands node editor events to the tools
    delete.py                    D + click
    cut.py                       Shift + drag
    kiss.py                      Z + drag
    editor.py                    reading the node editor's scene (node boxes, wires)
    sockets.py                   where each node's inputs and output are
    node_inputs.json             every node type's inputs
examples/                        the demo video (WebM) and its GIF, for this README
```

## Settings

In `panda_nodetweaks/kiss.py`:

- `KISS_RADIUS_PX` (80): how close, in screen pixels at any zoom, an output and an input have to be.
- `KissOverlay.COLOUR`: the preview's colour.

## How it works, and its limits

JOS has no Python API for node editor input, so the plugin installs one Qt event filter
on the application and watches the node editor (`jos::ui::NodeGraphView`). It reads the
editor's scene for node boxes and wires and makes every change through the `jos` API, so
everything is undoable as usual. It never keeps a scene item between events: JOS rebuilds
them when the graph changes.

- **Pip positions are worked out, not read from JOS.** The input list per node type is in
  `node_inputs.json` (from `jos-mcp list_node_types`); a type it doesn't know, such as an
  OpenFX plugin, counts as having one input. JOS reorders a node's inputs once some are
  connected and moves connected secondary inputs (Merge A) to the node's side; that isn't
  modelled, so a pip can sit a slot off. Its label always names the right input.
- **Dropping a node on a wire** is JOS's own Insert; a kiss then stands back.
- Dragging several selected nodes together doesn't kiss.
- Shift+drag from empty space cuts instead of extending a rubber-band selection.
- Written against the JOS Compositor build of December 2026. Since it reads the node
  editor's internals, a JOS update can break it; the code prints what went wrong to the console.

## License

[MIT](LICENSE). JOS Compositor itself is Jungle of Sharks' software under its own license;
this plugin is not affiliated with or endorsed by Jungle of Sharks.
