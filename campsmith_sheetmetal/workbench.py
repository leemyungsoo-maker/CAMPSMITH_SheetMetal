"""Registration in an ordinary Python module, independent of InitGui.py scope."""
from pathlib import Path
import FreeCADGui as Gui

ICON = str(Path(__file__).resolve().parent / "icons" / "workbench.svg")
COMMANDS = ["PartDesign_Body", "PartDesign_NewSketch", "CSM_Flange", "CSM_SharpFold", "CSM_CornerRound", "CSM_MultiBodyPocket", "CSM_BendSlit", "CSM_NominalUnfold", "CSM_ExportDXF"]

def register_workbench(base):
    if "CAMPSMITHSheetMetalWorkbench" in Gui.listWorkbenches():
        return

    class CAMPSMITHSheetMetalWorkbench(base):
        MenuText = "CAMPSMITH Sheet Metal"
        ToolTip = "CAMPSMITH independent sheet-metal drafting tools"
        Icon = ICON

        def Initialize(self):
            # Load native Part Design/Sketcher commands without switching
            # away from this workbench. They remain the stock commands.
            import PartDesignGui, SketcherGui
            from . import commands, sharp_command, multi_pocket_command, flange_command, corner_command, bend_slit_command
            self.appendToolbar("CAMPSMITH Sheet Metal", COMMANDS)
            self.appendMenu("CAMPSMITH Sheet Metal", COMMANDS)

        def GetClassName(self):
            return "Gui::PythonWorkbench"

    Gui.addWorkbench(CAMPSMITHSheetMetalWorkbench())
