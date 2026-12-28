"""Keep the native SheetMetal task form and live preview; add a local toggle."""
from pathlib import Path
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtWidgets
from .flange import upstream
from .flange_overlay import OffsetOverlay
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
        self.ab_overlay=None
        try:
            self.ab_overlay=OffsetOverlay(obj,self.form)
        except Exception as exc:
            App.Console.PrintWarning("CAMPSMITH Flange A/B: "+str(exc)+"\n")

    def _toggle_relief(self,value):
        self.obj.ReliefCuts=bool(value)
        self.obj.Document.recompute()

    def accept(self):
        # Do not write native SheetMetal's global default preferences.
        self.obj.Document.recompute()
        if self.obj.Shape.isNull() or not self.obj.Shape.isValid() or "Invalid" in self.obj.State:
            QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"Flange","Correct the invalid flange before accepting.")
            return False
        self.close_overlay()
        return tools.taskAccept(self)

    def close_overlay(self):
        if self.ab_overlay is not None:
            self.ab_overlay.close()

    def reject(self):
        self.close_overlay()
        return super().reject()


class FlangeViewProvider(sm.SMViewProviderTree):
    def getIcon(self):
        return str(Path(__file__).resolve().parent/"icons"/"flange.svg")

    def getTaskPanel(self,obj):
        return FlangeTaskPanel(obj)

    def setEdit(self,vobj,mode):
        if mode!=0:return False
        doc=vobj.Object.Document
        doc.openTransaction("Edit Flange")
        task=None
        try:
            task=self.getTaskPanel(vobj.Object)
            tools.updateTaskTitleIcon(task)
            vobj.Visibility=True
            self._active_task=task
            Gui.Control.showDialog(task)
            return True
        except Exception as exc:
            if task is not None:task.close_overlay()
            self._active_task=None
            doc.abortTransaction()
            App.Console.PrintError("CAMPSMITH Flange: "+str(exc)+"\n")
            return False

    def unsetEdit(self,vobj,mode):
        task=getattr(self,"_active_task",None)
        if task is not None:
            task.close_overlay()
            self._active_task=None
        return super().unsetEdit(vobj,mode)
