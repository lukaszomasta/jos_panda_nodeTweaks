# jos_panda_nodeTweaks: node editor tweaks for JOS Compositor (app only, so no init.py).
# JOS puts this folder on sys.path; the code is the panda_nodetweaks package beside
# this file. See README.md.
try:
    import panda_nodetweaks
    panda_nodetweaks.install()
except Exception:
    import traceback
    print("jos_panda_nodeTweaks failed to start:\n" + traceback.format_exc())
