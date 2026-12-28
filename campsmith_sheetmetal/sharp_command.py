"""Sharp Fold native task panel with a transactional live solid preview."""
from pathlib import Path
import FreeCAD as App
import FreeCADGui as Gui
try:
    from PySide import QtWidgets, QtCore
except ImportError:
    from PySide import QtGui as QtWidgets, QtCore
from .feature import _face_at
from .sharp_feature import (creation_reference, create_sharp_fold, resolve_fold,
                            calculate_fold, bend_edge_in_source_frame,
                            _parent_placement, _container, _is_body)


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


class SharpFoldOptions(QtWidgets.QWidget):
    def __init__(self,source,face_name,sketch,angle=90.,flip_direction=False,
                 flip_side=False,unbend=False):
        super().__init__()
        self.setWindowTitle("Sharp Fold")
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
        self.status=QtWidgets.QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

    def values(self):
        return (self.angle.value(),self.direction.isChecked(),self.side.isChecked(),
                self.unbend.isChecked())


def _visibility(obj):
    try:
        return bool(obj.ViewObject.Visibility)
    except (AttributeError, ReferenceError, RuntimeError):
        return None


def _set_visibility(obj,value):
    if value is not None and _visibility(obj)!=value:
        obj.ViewObject.Visibility=value


def _selection_snapshot():
    return [(x.Object.Document.Name,x.Object.Name,tuple(x.SubElementNames))
            for x in Gui.Selection.getSelectionEx()]


def _restore_selection(snapshot):
    Gui.Selection.clearSelection()
    for doc,name,subs in snapshot:
        try:
            if subs:
                for sub in subs:
                    Gui.Selection.addSelection(doc,name,sub)
            else:
                Gui.Selection.addSelection(doc,name)
        except Exception:
            continue


def _pending_transaction(doc):
    value=getattr(doc,"HasPendingTransaction",False)
    return bool(value() if callable(value) else value)


class SharpFoldTaskPanel:
    """Preview independently of the source/edited feature.

    The preview owns a short-lived transaction, which is always aborted
    before OK opens the final creation/edit transaction. Cancel never
    changes the source shape, the actual feature's parameters or Body Tip.
    """
    def __init__(self,source,face_name,sketch,existing=None):
        self.doc=source.Document
        self.source=source
        self.face_name=face_name
        self.sketch=sketch
        self.existing=existing
        self.preview=None
        self.preview_transaction=False
        self.finished=False
        self.valid=False
        self.selection=_selection_snapshot()
        settings=(existing.BendAngle.Value,existing.FlipDirection,
                  existing.FlipMovingSide,existing.Unbend) if existing else (90.,False,False,False)
        self.form=SharpFoldOptions(source,face_name,sketch,*settings)
        # Temporarily hide only the edited sheet/body and its linked sketch.
        # Keep exact visibility flags for restoration, including Body children.
        self.visibility={}
        self.hide_targets=[]
        body=_container(source)
        if _is_body(body):
            self.hide_targets.append(body)
            for child in body.Group:
                self._remember(child)
        else:
            self.hide_targets.append(source)
            if existing is not None:
                self.hide_targets.append(existing)
        if not _is_body(body):
            self.hide_targets.append(sketch)
        # Parent flags first in restoration order (before child flags).
        for obj in self.hide_targets:
            self._remember(obj)
        self.timer=QtCore.QTimer(self.form)
        self.timer.setSingleShot(True)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.refresh)
        self.form.angle.valueChanged.connect(self.schedule)
        for checkbox in (self.form.direction,self.form.side,self.form.unbend):
            checkbox.toggled.connect(self.schedule)
        self.form.destroyed.connect(self._destroyed)

    def _remember(self,obj):
        value=_visibility(obj)
        if value is not None:
            self.visibility[obj.Name]=value

    def getStandardButtons(self):
        buttons=QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel
        return int(buttons.value if hasattr(buttons,"value") else buttons)

    def isAllowedAlterDocument(self):
        return False

    def isAllowedAlterSelection(self):
        return True

    def isAllowedAlterView(self):
        return True

    def begin(self):
        if _pending_transaction(self.doc):
            raise ValueError("Finish the current document operation before opening Sharp Fold.")
        self.doc.openTransaction("Sharp Fold preview")
        self.preview_transaction=True
        self.preview=self.doc.addObject("Part::Feature","CSMSharpFoldPreview")
        self.preview.Label="Sharp Fold (Preview)"
        if "ShowInTree" in self.preview.ViewObject.PropertiesList:
            self.preview.ViewObject.ShowInTree=False
        style=(self.existing if self.existing is not None else self.source).ViewObject
        for prop in ("ShapeColor","LineColor","Transparency","DisplayMode"):
            try:
                setattr(self.preview.ViewObject,prop,getattr(style,prop))
            except Exception:
                pass
        self.preview.ViewObject.Visibility=False
        Gui.Selection.clearSelection()

    def schedule(self,*args):
        if not self.finished:
            self.timer.start()

    def _restore_visibility(self):
        # Body visibility setters can propagate to children. Restore parents first.
        order=sorted(self.visibility, key=lambda name: 0 if _is_body(self.doc.getObject(name)) else 1)
        for name in order:
            obj=self.doc.getObject(name)
            if obj is not None:
                _set_visibility(obj,self.visibility[name])

    def _hide_source(self):
        for obj in self.hide_targets:
            _set_visibility(obj,False)

    def refresh(self):
        if self.finished or not self.preview_transaction:
            return False
        self.timer.stop()
        self.valid=False
        try:
            index=_face_at(self.source,self.face_name)
            result=calculate_fold(self.source,index,self.sketch,*self.form.values())
            # Standalone preview is at document root; bring the source-frame
            # shape into world coordinates including a placed Body/App::Part.
            placement=_parent_placement(self.source)
            if self.existing is not None:
                placement=placement.multiply(self.existing.Placement)
            # Shape must have identity top Placement for Part::Feature.
            result=result.transformed(placement.toMatrix(),True)
            self.preview.Shape=result
            self._hide_source()
            self.preview.ViewObject.Visibility=True
            self.doc.recompute()
            self.valid=True
            self.form.status.setText("Preview ready")
            return True
        except Exception as exc:
            if self.preview is not None:
                _set_visibility(self.preview,False)
            self._restore_visibility()
            self.form.status.setText("Cannot preview: "+str(exc))
            return False

    def _end_preview(self,restore_selection=True):
        try:
            self.timer.stop()
        except RuntimeError:
            pass
        if self.preview_transaction:
            self.preview_transaction=False
            preview_name=self.preview.Name if self.preview is not None else None
            self.preview=None
            self.doc.abortTransaction()
            # With document undo disabled, abortTransaction does not remove
            # objects. Explicitly clean up our temporary preview in that case.
            if preview_name and self.doc.getObject(preview_name) is not None:
                self.doc.removeObject(preview_name)
            self.doc.recompute()
        self._restore_visibility()
        if restore_selection:
            _restore_selection(self.selection)

    def _destroyed(self,*args):
        # If the task panel is closed externally, do not leave a preview
        # object or an open document transaction in the user's project.
        if not self.finished:
            self.finished=True
            try:
                self._end_preview()
            except (ReferenceError,RuntimeError):
                pass

    def reject(self):
        if self.finished:
            return True
        self.finished=True
        self._end_preview()
        Gui.Control.closeDialog()
        return True

    def accept(self):
        if self.finished or not self.refresh():
            return False
        values=self.form.values()
        actual=self.existing
        self._end_preview(restore_selection=False)
        begun=False
        try:
            self.doc.openTransaction("Edit Sharp Fold" if actual is not None else "CAMPSMITH Sharp Fold")
            begun=True
            if actual is None:
                actual=create_sharp_fold(self.doc,self.source,self.face_name,self.sketch,*values)
                _set_visibility(self.source,False)
                _set_visibility(self.sketch,False)
                _set_visibility(actual,True)
            else:
                actual.BendAngle,actual.FlipDirection,actual.FlipMovingSide,actual.Unbend=values
                actual.touch()
                self.doc.recompute()
                if actual.UpdateStatus!="Up to date" or actual.Shape.isNull():
                    raise ValueError(actual.UpdateStatus)
            self.doc.commitTransaction()
            begun=False
            self.finished=True
            Gui.Control.closeDialog()
            Gui.Selection.clearSelection()
            Gui.Selection.addSelection(actual)
            return True
        except Exception as exc:
            if begun:
                self.doc.abortTransaction()
                self.doc.recompute()
            self._restore_visibility()
            _restore_selection(self.selection)
            self.finished=True
            Gui.Control.closeDialog()
            _warning(exc)
            return False


def _open_panel(source,name,sketch,existing=None):
    if Gui.Control.activeDialog():
        raise ValueError("Finish the current task before opening Sharp Fold.")
    panel=SharpFoldTaskPanel(source,name,sketch,existing)
    try:
        panel.begin()
        Gui.Control.showDialog(panel)
        panel.refresh()
    except Exception:
        panel.finished=True
        panel._end_preview()
        raise
    return panel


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
        try:
            source,name,sketch=sel
            source,name=creation_reference(source,name,sketch)
            bend_edge_in_source_frame(source,sketch)
            _open_panel(source,name,sketch)
        except Exception as exc:
            _warning(exc)


def edit_sharp_fold(obj):
    try:
        source,index,sketch=resolve_fold(obj)
        name=obj.ReferenceFace[1][0]
        _open_panel(source,name,sketch,obj)
    except Exception as exc:
        _warning(exc)


Gui.addCommand("CSM_SharpFold",SharpFoldCommand())
