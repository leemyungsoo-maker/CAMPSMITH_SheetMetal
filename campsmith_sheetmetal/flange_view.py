"""Keep the native SheetMetal task form and live preview; add a local toggle."""
from pathlib import Path
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtWidgets
from .flange import upstream
sm=upstream()
tools=sm.SheetMetalTools

class FlangeTaskPanel(sm.SMBendWallTaskPanel):
    def __init__(self,obj,checkRefFace=False):
        super().__init__(obj,checkRefFace)
        parent=self.form.reliefWidth.parentWidget()
        while parent is not None and not isinstance(parent,QtWidgets.QGroupBox):
            parent=parent.parentWidget()
        if parent is None:
            raise ValueError("The installed SheetMetal form has no Relief Cuts group.")
        parent.setCheckable(True)
        parent.setChecked(bool(obj.ReliefCuts))
        parent.toggled.connect(self._toggle_relief)
        self.relief_group=parent

    def _toggle_relief(self,value):
        self.obj.ReliefCuts=bool(value)
        self.obj.Document.recompute()

    def accept(self):
        # Do not write native SheetMetal's global default preferences.
        self.obj.Document.recompute()
        if self.obj.Shape.isNull() or not self.obj.Shape.isValid() or "Invalid" in self.obj.State:
            QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"Flange","Correct the invalid flange before accepting.")
            return False
        return tools.taskAccept(self)


class FlangeViewProvider(sm.SMViewProviderTree):
    def getIcon(self):
        return str(Path(__file__).resolve().parent/"icons"/"flange.svg")

    def getTaskPanel(self,obj):
        return FlangeTaskPanel(obj)

    def setEdit(self,vobj,mode):
        if mode!=0:return False
        doc=vobj.Object.Document
        doc.openTransaction("Edit Flange")
        try:
            task=self.getTaskPanel(vobj.Object)
            tools.updateTaskTitleIcon(task)
            vobj.Visibility=True
            Gui.Control.showDialog(task)
            return True
        except Exception as exc:
            doc.abortTransaction()
            App.Console.PrintError("CAMPSMITH Flange: "+str(exc)+"\n")
            return False
