"""Sharp Fold GUI command and double-click options."""
from pathlib import Path
import FreeCAD as App
import FreeCADGui as Gui
try:
    from PySide import QtWidgets
except ImportError:
    from PySide import QtGui as QtWidgets
from .feature import _face_at
from .sharp_feature import (creation_reference, create_sharp_fold,
                            resolve_fold, calculate_fold, bend_edge_in_source_frame)


def _warning(error):
    App.Console.PrintError("CAMPSMITH Sharp Fold: "+str(error)+"\n")
    QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"Sharp Fold",str(error))


def fold_selection():
    """Select a solid planar face and one sketch, in either order."""
    selected = Gui.Selection.getSelectionEx()
    source = name = sketch = None
    for record in selected:
        obj = record.Object
        names = record.SubElementNames
        if obj.TypeId == "Sketcher::SketchObject":
            if sketch is not None or len(names)>1:
                return None
            if names and not str(names[0]).startswith("Edge"):
                return None
            sketch=obj
        else:
            if source is not None or len(names)!=1 or not hasattr(obj,"Shape"):
                return None
            try:
                _face_at(obj,names[0])
            except Exception:
                return None
            source,name = obj,names[0]
    if source is None or sketch is None:
        return None
    return source,name,sketch


class SharpFoldOptions(QtWidgets.QDialog):
    def __init__(self,parent,source,face_name,sketch,angle=90.,flip_direction=False,
                 flip_side=False,unbend=False):
        super().__init__(parent)
        self.setWindowTitle("Sharp Fold")
        self.setMinimumWidth(365)
        layout=QtWidgets.QVBoxLayout(self)
        form=QtWidgets.QFormLayout()
        self.base=QtWidgets.QLineEdit(source.Label+": "+face_name)
        self.base.setReadOnly(True)
        form.addRow("Base Object",self.base)
        self.line=QtWidgets.QLineEdit(sketch.Label)
        self.line.setReadOnly(True)
        form.addRow("Bend Line",self.line)
        self.position=QtWidgets.QLabel("Intersection of Planes")
        form.addRow("Position",self.position)
        self.direction=QtWidgets.QCheckBox("Flip Direction")
        self.direction.setChecked(flip_direction)
        self.unbend=QtWidgets.QCheckBox("Unbend")
        self.unbend.setChecked(unbend)
        row=QtWidgets.QHBoxLayout()
        row.addWidget(self.direction)
        row.addWidget(self.unbend)
        form.addRow(row)
        self.side=QtWidgets.QCheckBox("Flip Moving Side")
        self.side.setToolTip("Swap the fixed and moving portions of the sheet.")
        self.side.setChecked(flip_side)
        form.addRow(self.side)
        self.angle=QtWidgets.QDoubleSpinBox()
        self.angle.setRange(0.01,180.)
        self.angle.setDecimals(2)
        self.angle.setSingleStep(5.)
        self.angle.setSuffix("°")
        self.angle.setValue(angle)
        form.addRow("Bend Angle",self.angle)
        layout.addLayout(form)
        buttons=QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self):
        return (self.angle.value(),self.direction.isChecked(),self.side.isChecked(),
                self.unbend.isChecked())


def _run_dialog(dialog):
    return (dialog.exec() if hasattr(dialog,"exec") else dialog.exec_()) == QtWidgets.QDialog.Accepted


class SharpFoldCommand:
    def GetResources(self):
        return {"Pixmap":str(Path(__file__).resolve().parent/"icons"/"sharp-fold.svg"),
                "MenuText":"Sharp Fold",
                "ToolTip":"Select a planar sheet face and a single-line sketch. Fold with zero inner radius."}
    def IsActive(self):
        try:
            return App.ActiveDocument is not None and fold_selection() is not None
        except Exception:
            return False
    def Activated(self):
        sel=fold_selection()
        if sel is None:
            _warning("Select one planar sheet face and a bend sketch using Ctrl.")
            return
        source,name,sketch=sel
        begun=False
        doc=source.Document
        try:
            source,name=creation_reference(source,name,sketch)
            # Catch malformed selection early, but allow the user to choose
            # the fold orientation and angle before validating the solid.
            bend_edge_in_source_frame(source,sketch)
            options=SharpFoldOptions(Gui.getMainWindow(),source,name,sketch)
            if not _run_dialog(options):
                return
            doc.openTransaction("CAMPSMITH Sharp Fold")
            begun=True
            feature=create_sharp_fold(doc,source,name,sketch,*options.values())
            doc.commitTransaction()
            begun=False
            source.ViewObject.Visibility=False
            sketch.ViewObject.Visibility=False
            feature.ViewObject.Visibility=True
            Gui.Selection.clearSelection()
            Gui.Selection.addSelection(feature)
            Gui.activeDocument().activeView().fitAll()
        except Exception as exc:
            if begun:
                doc.abortTransaction()
                doc.recompute()
            _warning(exc)


def edit_sharp_fold(obj):
    begun=False
    doc=obj.Document
    try:
        source,index,sketch=resolve_fold(obj)
        name=obj.ReferenceFace[1][0]
        dlg=SharpFoldOptions(Gui.getMainWindow(),source,name,sketch,obj.BendAngle.Value,
                             obj.FlipDirection,obj.FlipMovingSide,obj.Unbend)
        if not _run_dialog(dlg):
            return
        angle,flip,side,unbend=dlg.values()
        # Validate first so Cancel or an invalid edit does not overwrite
        # the previously valid feature.
        doc.recompute()
        source,index,sketch=resolve_fold(obj)
        calculate_fold(source,index,sketch,angle,flip,side,unbend)
        doc.openTransaction("Edit Sharp Fold")
        begun=True
        obj.BendAngle=angle
        obj.FlipDirection=flip
        obj.FlipMovingSide=side
        obj.Unbend=unbend
        obj.touch()
        doc.recompute()
        if obj.UpdateStatus!="Up to date" or obj.Shape.isNull():
            raise ValueError(obj.UpdateStatus)
        doc.commitTransaction()
        begun=False
    except Exception as exc:
        if begun:
            doc.abortTransaction()
            doc.recompute()
        _warning(exc)


Gui.addCommand("CSM_SharpFold",SharpFoldCommand())
