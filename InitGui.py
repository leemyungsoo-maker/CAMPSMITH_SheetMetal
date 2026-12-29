# FreeCAD may exec this script with distinct globals and locals and no __file__.
# Keep the real workbench class in a normal imported Python module.
import os
import sys
import FreeCAD as App
import FreeCADGui as Gui

_csm_user_dir = os.path.join(App.getUserAppDataDir(), "Mod", "CAMPSMITH_SheetMetal")
if os.path.isdir(_csm_user_dir) and _csm_user_dir not in sys.path:
    sys.path.insert(0, _csm_user_dir)

from campsmith_sheetmetal.workbench import register_workbench
try:
    _csm_workbench_base = Gui.Workbench
except AttributeError:
    _csm_workbench_base = Workbench

register_workbench(_csm_workbench_base)

# Hole Pattern is a native Sketcher tool; register before Sketcher first opens.
from campsmith_sheetmetal.hole_pattern_command import register as _csm_register_hole_pattern
_csm_register_hole_pattern()
