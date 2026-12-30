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
        # The native input allows signed distances. Do not clamp existing
        # negative values when opening old features: allow their current
        # value until the user changes it to zero or positive.
        for prop in ("gap1","gap2","extend1","extend2"):
            spin=getattr(self.form,prop)
            def set_minimum(widget,minimum):
                old=widget.property("minimum")
                value=App.Units.Quantity(str(minimum)+" mm") if hasattr(old,"Value") else float(minimum)
                if not widget.setProperty("minimum",value):
                    App.Console.PrintWarning("CAMPSMITH: Could not set native offset input minimum.\n")
            def restrict(value,widget=spin):
                number=float(getattr(value,"Value",value))
                if number>=0:set_minimum(widget,0.)
            current=float(getattr(obj,prop).Value)
            set_minimum(spin,min(0.,current))
            spin.valueChanged.connect(restrict)
        parent=self.form.reliefWidth.parentWidget()
        while parent is not None and not isinstance(parent,QtWidgets.QGroupBox):
            parent=parent.parentWidget()
        if parent is None:
            raise ValueError("The installed SheetMetal form has no Relief Cuts group.")
        parent.setCheckable(True)
        parent.setChecked(bool(obj.ReliefCuts))
        parent.toggled.connect(self._toggle_relief)
        self.relief_group=parent
        self.relief_all_ends=QtWidgets.QCheckBox("Relief at zero/small gaps",parent)
        self.relief_all_ends.setToolTip("Cut eligible bend ends even when the gap is zero or below the native minimum. Keep the flange gap unchanged.")
        self.relief_all_ends.setChecked(bool(obj.ReliefAllEnds))
        self.relief_all_ends.toggled.connect(self._toggle_relief_all_ends)
        self._add_option(parent,self.relief_all_ends)
        offsets=self.form.gap1.parentWidget()
        while offsets is not None and not isinstance(offsets,QtWidgets.QGroupBox):
            offsets=offsets.parentWidget()
        if offsets is None:
            raise ValueError("The installed SheetMetal form has no Side Offsets group.")
        self.align_checkbox=QtWidgets.QCheckBox("Align A/B directions",offsets)
        self.align_checkbox.setToolTip("Use the same A-to-B direction for parallel selected edges, based on the first edge in each parallel group.")
        self.align_checkbox.setChecked(bool(obj.AlignABDirections))
        self.align_checkbox.toggled.connect(self._toggle_align)
        self._add_option(offsets,self.align_checkbox)
        self.ab_overlay=None
        try:
            self.ab_overlay=OffsetOverlay(obj,self.form)
        except Exception as exc:
            App.Console.PrintWarning("CAMPSMITH Flange A/B: "+str(exc)+"\n")

    @staticmethod
    def _add_option(group,checkbox):
        layout=group.layout()
        if isinstance(layout,QtWidgets.QGridLayout):
            layout.addWidget(checkbox,layout.rowCount(),0,1,max(1,layout.columnCount()))
        elif isinstance(layout,QtWidgets.QFormLayout):
            layout.addRow(checkbox)
        else:
            layout.addWidget(checkbox)

    def _toggle_align(self,value):
        self.obj.AlignABDirections=bool(value)
        self.obj.Document.recompute()
        if self.ab_overlay is not None:self.ab_overlay.refresh()

    def _toggle_relief_all_ends(self,value):
        self.obj.ReliefAllEnds=bool(value)
        self.obj.Document.recompute()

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
