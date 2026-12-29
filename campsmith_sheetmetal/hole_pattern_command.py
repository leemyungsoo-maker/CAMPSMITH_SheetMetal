"""Sketcher tool for constrained linear, quadrilateral and circular hole rows."""
from math import radians
from pathlib import Path
import re
import FreeCAD as App
import FreeCADGui as Gui
try:
    from PySide import QtWidgets
except ImportError:
    try:
        from PySide2 import QtWidgets
    except ImportError:
        from PySide import QtGui as QtWidgets
from .hole_pattern import (classify, create_hole_pattern, lengths, equal_groups,
                           allocate_segments, MAX_QUANTITY)

COMMAND = "CSM_HolePattern"
TOOLBAR = "CAMPSMITH Sketch Tools"


def _active_sketch():
    if not Gui.activeDocument():return None
    edited=Gui.activeDocument().getInEdit()
    if isinstance(edited,(tuple,list)):edited=edited[0] if edited else None
    obj=getattr(edited,"Object",edited)
    if getattr(obj,"TypeId",None)=="Sketcher::SketchObject":
        return obj
    return None


def selection():
    sketch=_active_sketch()
    if sketch is None:return None
    indices=[]
    for record in Gui.Selection.getSelectionEx():
        # Depending on selection context, a Body may carry the sketch path.
        for name in record.SubElementNames:
            sub=name.split(".")[-1]
            if record.Object != sketch:
                path=name.rsplit(".",1)[0]+ "." if "." in name else ""
                if not path:return None
                try:obj=record.Object.getSubObject(path,1)
                except Exception:return None
                if obj!=sketch:return None
            match=re.fullmatch(r"Edge([1-9][0-9]*)",sub)
            if match is None:return None
            indices.append(int(match.group(1))-1)
    if not indices:return None
    try:guide=classify(sketch,indices)
    except (ValueError,RuntimeError):return None
    return sketch,tuple(dict.fromkeys(indices)),guide


class HolePatternDialog(QtWidgets.QDialog):
    def __init__(self,sketch,guide,parent=None):
        super().__init__(parent)
        self.sketch,self.guide=sketch,guide
        self.setWindowTitle("Hole Pattern")
        form=QtWidgets.QFormLayout(self)
        self.quantity=QtWidgets.QSpinBox()
        self.diameter=QtWidgets.QDoubleSpinBox()
        self.diameter.setDecimals(3)
        self.diameter.setRange(.001,10000.)
        self.diameter.setValue(3.)
        self.diameter.setSuffix(" mm")
        self.exclude=QtWidgets.QCheckBox("Exclude both ends")
        self.angle=QtWidgets.QDoubleSpinBox()
        self.angle.setRange(-360.,360.)
        self.angle.setDecimals(2)
        self.angle.setSuffix("°")
        title={"linear":"Linear","quadrilateral":"Quadrilateral","circular":"Circular"}[guide.mode]
        form.addRow("Pattern",QtWidgets.QLabel(title))
        if guide.mode=="quadrilateral":
            square=len(equal_groups(lengths(sketch,guide)))==1
            self.quantity.setRange(4,MAX_QUANTITY)
            self.quantity.setSingleStep(4 if square else 2)
            self.quantity.setValue(16)
        else:
            self.quantity.setRange(2,MAX_QUANTITY)
            self.quantity.setValue(8 if guide.mode=="circular" else 6)
        form.addRow("Quantity",self.quantity)
        if guide.mode=="quadrilateral":
            label=QtWidgets.QLabel("Even numbers only." if not square else
                                   "Even numbers only. For four equal sides, use a multiple of 4.")
            label.setWordWrap(True)
            form.addRow(label)
        form.addRow("Diameter",self.diameter)
        if guide.mode=="linear":form.addRow(self.exclude)
        if guide.mode=="circular":form.addRow("Start angle",self.angle)
        self.buttons=QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok|
                                                QtWidgets.QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        form.addRow(self.buttons)
        self.quantity.valueChanged.connect(self._validate)
        self.exclude.toggled.connect(self._validate)
        self._validate()

    def _validate(self,*_):
        n=self.quantity.value()
        valid=True
        if self.guide.mode=="quadrilateral":
            try:allocate_segments(lengths(self.sketch,self.guide),n)
            except ValueError:valid=False
        elif self.guide.mode=="linear" and self.exclude.isChecked():
            valid=n>=3
        self.buttons.button(QtWidgets.QDialogButtonBox.Ok).setEnabled(valid)

    def values(self):
        return (self.quantity.value(),self.diameter.value(),self.exclude.isChecked(),
                radians(self.angle.value()))


class HolePatternCommand:
    def GetResources(self):
        return {"Pixmap":str(Path(__file__).resolve().parent/"icons"/"hole-pattern.svg"),
                "MenuText":"Hole Pattern",
                # Sketcher task dialogs disallow normal document-altering
                # commands. This command is explicitly scoped to sketch edit.
                "CmdType":"ForEdit AlterDoc AlterSelection",
                "ToolTip":"In a sketch, select one straight line, four connected straight sides, or one full circle. Create equal-diameter, constrained holes along the selected guide."}

    def IsActive(self):
        try:return selection() is not None
        except Exception:return False

    def Activated(self):
        picked=selection()
        if picked is None:
            QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"Hole Pattern",
                "Edit a sketch and select one line, four sides of a closed quadrilateral, or one circle.")
            return
        sketch,indices,guide=picked
        dialog=HolePatternDialog(sketch,guide,Gui.getMainWindow())
        exec_dialog=getattr(dialog,"exec",None) or dialog.exec_
        if exec_dialog()!=QtWidgets.QDialog.Accepted:return
        try:
            if _active_sketch()!=sketch:
                raise ValueError("The sketch is no longer in edit mode.")
            create_hole_pattern(sketch,indices,*dialog.values())
            Gui.Selection.clearSelection()
        except Exception as exc:
            App.Console.PrintError("CAMPSMITH Hole Pattern: "+str(exc)+"\n")
            QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"Hole Pattern",str(exc))


def _workbench_name():
    active=Gui.activeWorkbench()
    return next((name for name,handler in Gui.listWorkbenches().items()
                 if handler is active),"")


class _SketchToolbar:
    def modifyToolBars(self):
        if _workbench_name()!="SketcherWorkbench":return []
        return [{"append":TOOLBAR,"toolBar":""},{"append":COMMAND,"toolBar":TOOLBAR}]


_manipulator=None


def register():
    global _manipulator
    if _manipulator is not None:return
    Gui.addCommand(COMMAND,HolePatternCommand())
    # A FreeCAD 1.0+ workbench manipulator contributes to Sketcher without
    # editing user preferences or any files in the native workbench.
    if hasattr(Gui,"addWorkbenchManipulator"):
        _manipulator=_SketchToolbar()
        Gui.addWorkbenchManipulator(_manipulator)
