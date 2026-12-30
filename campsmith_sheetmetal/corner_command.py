"""Transactional live preview and editing of the Corner Round solid."""
from pathlib import Path
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtWidgets,QtCore
from .corner_round import resolve_edge,round_shape
from .corner_feature import creation_reference,create_corner_round,resolve_round
from .sharp_feature import _parent_placement,_container,_is_body
from .sharp_command import (_visibility,_set_visibility,_selection_snapshot,
                            _restore_selection,_pending_transaction)


def selection():
    records=Gui.Selection.getSelectionEx()
    if not records:return None
    source=records[0].Object
    if not hasattr(source,"Shape"):return None
    names=[]
    for record in records:
        if record.Object!=source or not record.SubElementNames:return None
        for name in record.SubElementNames:
            try:resolve_edge(source.Shape,name)
            except Exception:return None
            names.append(name)
    return source,list(dict.fromkeys(names))


def _warning(exc):
    App.Console.PrintError("CAMPSMITH Corner Round: "+str(exc)+"\n")
    QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"Corner Round",str(exc))


class CornerRoundOptions(QtWidgets.QWidget):
    def __init__(self,source,names,radius=1.):
        super().__init__()
        self.setWindowTitle("Corner Round")
        form=QtWidgets.QFormLayout(self)
        base=QtWidgets.QLineEdit(source.Label+": "+", ".join(names))
        base.setReadOnly(True)
        form.addRow("Base Object",base)
        self.radius=QtWidgets.QDoubleSpinBox()
        self.radius.setRange(.001,10000.)
        self.radius.setDecimals(3)
        self.radius.setSingleStep(.5)
        self.radius.setSuffix(" mm")
        self.radius.setValue(radius)
        form.addRow("Radius",self.radius)
        self.status=QtWidgets.QLabel()
        self.status.setWordWrap(True)
        form.addRow(self.status)


class CornerRoundTaskPanel:
    def __init__(self,source,names,existing=None):
        self.doc=source.Document
        self.source=source
        self.names=list(names)
        self.existing=existing
        self.preview=None
        self.transaction=False
        self.finished=False
        self.valid=False
        self.selection=_selection_snapshot()
        self.form=CornerRoundOptions(source,names,existing.Radius.Value if existing else 1.)
        self.visibility={}
        parent=_container(source)
        self.hide_targets=[parent] if _is_body(parent) else [source]+([existing] if existing else [])
        targets=([parent]+list(parent.Group)) if _is_body(parent) else self.hide_targets
        for obj in targets:
            value=_visibility(obj)
            if value is not None:self.visibility[obj.Name]=value
        self.timer=QtCore.QTimer(self.form)
        self.timer.setSingleShot(True)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.refresh)
        self.form.radius.valueChanged.connect(self.schedule)
        self.form.destroyed.connect(self._destroyed)

    def getStandardButtons(self):
        value=QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel
        return int(value.value if hasattr(value,"value") else value)
    def isAllowedAlterDocument(self):return False
    def isAllowedAlterSelection(self):return True
    def isAllowedAlterView(self):return True

    def begin(self):
        if _pending_transaction(self.doc):
            raise ValueError("Finish the current document operation first.")
        self.doc.openTransaction("Corner Round preview")
        self.transaction=True
        self.preview=self.doc.addObject("Part::Feature","CSMCornerRoundPreview")
        self.preview.Label="Corner Round (Preview)"
        v=self.preview.ViewObject
        if "ShowInTree" in v.PropertiesList:v.ShowInTree=False
        style=(self.existing or self.source).ViewObject
        for prop in ("ShapeColor","LineColor","Transparency","DisplayMode"):
            try:setattr(v,prop,getattr(style,prop))
            except Exception:pass
        v.Visibility=False
        Gui.Selection.clearSelection()

    def schedule(self,*args):
        if not self.finished:self.timer.start()

    def restore_visibility(self):
        for name in sorted(self.visibility,key=lambda n:0 if _is_body(self.doc.getObject(n)) else 1):
            obj=self.doc.getObject(name)
            if obj is not None:_set_visibility(obj,self.visibility[name])

    def refresh(self):
        if self.finished or not self.transaction:return False
        self.timer.stop()
        self.valid=False
        try:
            shape=round_shape(self.source.Shape,self.names,self.form.radius.value())
            placement=_parent_placement(self.source)
            if self.existing is not None:placement=placement.multiply(self.existing.Placement)
            self.preview.Shape=shape.transformed(placement.toMatrix(),True)
            for obj in self.hide_targets:_set_visibility(obj,False)
            _set_visibility(self.preview,True)
            self.doc.recompute()
            self.valid=True
            self.form.status.setStyleSheet("")
            self.form.status.setText("Preview ready")
            return True
        except Exception as exc:
            if self.preview is not None:_set_visibility(self.preview,False)
            self.restore_visibility()
            self.form.status.setStyleSheet("color: #e53935;")
            self.form.status.setText(str(exc))
            return False

    def end_preview(self,restore_selection=True):
        try:self.timer.stop()
        except RuntimeError:pass
        if self.transaction:
            self.transaction=False
            name=self.preview.Name if self.preview is not None else None
            self.preview=None
            self.doc.abortTransaction()
            if name and self.doc.getObject(name) is not None:self.doc.removeObject(name)
            self.doc.recompute()
        self.restore_visibility()
        if restore_selection:_restore_selection(self.selection)

    def _destroyed(self,*_):
        if not self.finished:
            self.finished=True
            try:self.end_preview()
            except (ReferenceError,RuntimeError):pass

    def reject(self):
        if self.finished:return True
        self.finished=True
        self.end_preview()
        Gui.Control.closeDialog()
        return True

    def accept(self):
        if self.finished or not self.refresh():return False
        radius=self.form.radius.value()
        actual=self.existing
        self.end_preview(False)
        begun=False
        try:
            self.doc.openTransaction("Edit Corner Round" if actual is not None else "CAMPSMITH Corner Round")
            begun=True
            if actual is None:
                actual=create_corner_round(self.doc,self.source,self.names,radius)
                _set_visibility(self.source,False)
                _set_visibility(actual,True)
            else:
                actual.Radius=radius
                actual.touch()
                self.doc.recompute()
                if actual.UpdateStatus!="Up to date" or actual.Shape.isNull():raise ValueError(actual.UpdateStatus)
            self.doc.commitTransaction()
            begun=False
            self.finished=True
            Gui.Control.closeDialog()
            Gui.Selection.clearSelection()
            Gui.Selection.addSelection(actual)
            return True
        except Exception as exc:
            if begun:self.doc.abortTransaction();self.doc.recompute()
            self.restore_visibility()
            _restore_selection(self.selection)
            self.finished=True
            Gui.Control.closeDialog()
            _warning(exc)
            return False


def _open(source,names,existing=None):
    if Gui.Control.activeDialog():raise ValueError("Finish the current task first.")
    panel=CornerRoundTaskPanel(source,names,existing)
    try:
        panel.begin()
        Gui.Control.showDialog(panel)
        panel.refresh()
    except Exception:
        panel.finished=True
        panel.end_preview()
        raise
    return panel


class CornerRoundCommand:
    def GetResources(self):
        return {"Pixmap":str(Path(__file__).resolve().parent/"icons"/"corner-round.svg"),
                "MenuText":"Corner Round",
                "ToolTip":"Round square sheet corners. Select straight thickness-direction edges."}

    def IsActive(self):
        try:return App.ActiveDocument is not None and selection() is not None
        except Exception:return False

    def Activated(self):
        try:
            selected=selection()
            if selected is None:raise ValueError("Select one or more thickness-direction edges of the same sheet.")
            source,names=creation_reference(*selected)
            _open(source,names)
        except Exception as exc:_warning(exc)


def edit_corner_round(obj):
    try:
        source,names=resolve_round(obj)
        _open(source,names,obj)
    except Exception as exc:_warning(exc)


Gui.addCommand("CSM_CornerRound",CornerRoundCommand())
