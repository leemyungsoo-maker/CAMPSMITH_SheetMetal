"""Selection and command registration for Multi-Body Pocket."""
from pathlib import Path
import FreeCAD as App
import FreeCADGui as Gui
try:
    from PySide import QtWidgets, QtCore
except ImportError:
    from PySide import QtGui as QtWidgets, QtCore
from .multi_pocket import MultiPocketSession
from .sharp_command import _selection_snapshot, _restore_selection


def _target_body(obj):
    if obj.TypeId=="PartDesign::Body":return obj
    # A face on a solid feature can be selected in the 3D view.
    if not hasattr(obj,"Shape") or obj.Shape.isNull() or not obj.Shape.Solids:return None
    try:body=obj.getParentGeoFeatureGroup()
    except AttributeError:return None
    return body if body is not None and body.TypeId=="PartDesign::Body" else None


def selection():
    sketch=None
    bodies=[]
    for record in Gui.Selection.getSelectionEx():
        obj=record.Object
        # Selection from a container can carry a subobject path. If it is
        # a real selected Sketch, use it rather than the enclosing Body.
        if obj.TypeId!="Sketcher::SketchObject" and record.SubElementNames:
            subs=record.SubElementNames
            if len(subs)==1 and subs[0].endswith("."):
                try:sub=obj.getSubObject(subs[0],1)
                except Exception:sub=None
                if getattr(sub,"TypeId",None)=="Sketcher::SketchObject":obj=sub
                elif getattr(sub,"TypeId",None)=="PartDesign::Body":obj=sub
        if obj.TypeId=="Sketcher::SketchObject":
            if sketch is not None and sketch!=obj:return None
            sketch=obj
        else:
            body=_target_body(obj)
            if body is None:return None
            if body not in bodies:bodies.append(body)
    if sketch is None or not bodies:return None
    return sketch,bodies


class MultiPocketOptions(QtWidgets.QWidget):
    def __init__(self,pocket):
        super().__init__()
        self.setWindowTitle("Multi-Body Pocket")
        self.layout=layout=QtWidgets.QFormLayout(self)
        self.start=self._combo("Start",["Profile plane","Offset"])
        if not {"StartType","StartOffset"}.issubset(pocket.PropertiesList):
            self.start.model().item(1).setEnabled(False)
            self.start.setToolTip("Start Offset requires native Pocket start offsets (newer FreeCAD).")
        self.offset=self._length("Offset",0.,signed=True)
        self.direction=self._combo("Direction",["One side","Two sides","Symmetric"])
        self.kind=self._combo("Type",["Dimension","Through all"])
        self.kind.setCurrentIndex(1)
        self.depth=self._length("Length",5.)
        self.kind2=self._combo("Type (side 2)",["Dimension","Through all"])
        self.kind2.setCurrentIndex(1)
        self.depth2=self._length("Length (side 2)",5.)
        self.reverse=QtWidgets.QCheckBox("Reversed")
        layout.addRow(self.reverse)
        self.status=QtWidgets.QLabel()
        self.status.setWordWrap(True)
        layout.addRow(self.status)
        self.independent="Type2" in pocket.PropertiesList
        self.sync_fields()

    def _combo(self,label,items):
        field=QtWidgets.QComboBox()
        field.addItems(items)
        self.layout.addRow(label,field)
        return field

    def _length(self,label,value,signed=False):
        field=QtWidgets.QDoubleSpinBox()
        field.setDecimals(3)
        field.setRange(-1000000. if signed else .001,1000000.)
        field.setValue(value)
        field.setSuffix(" mm")
        field.setSingleStep(1.)
        field.setKeyboardTracking(False)
        self.layout.addRow(label,field)
        return field

    def _visible(self,field,visible):
        field.setVisible(visible)
        label=self.layout.labelForField(field)
        if label is not None:label.setVisible(visible)

    def sync_fields(self):
        two=self.direction.currentIndex()==1
        symmetric=self.direction.currentIndex()==2
        finite=self.kind.currentIndex()==0
        self._visible(self.offset,self.start.currentIndex()==1)
        self._visible(self.depth,finite)
        self._visible(self.kind2,two and self.independent)
        self._visible(self.depth2,two and (self.kind2.currentIndex()==0 if self.independent else finite))
        self.reverse.setEnabled(not symmetric)

    def options(self):
        mode=lambda field:("Length","ThroughAll")[field.currentIndex()]
        return dict(start=self.start.currentText(),offset=self.offset.value(),
                    direction=self.direction.currentText(),mode=mode(self.kind),
                    length=self.depth.value(),mode2=mode(self.kind2) if self.independent else mode(self.kind),
                    length2=self.depth2.value(),reversed=self.reverse.isChecked())


class MultiPocketTaskPanel:
    def __init__(self,session,selected):
        self.session=session
        self.selected=selected
        self.finished=False
        self.form=MultiPocketOptions(session.pockets[0])
        self.timer=QtCore.QTimer(self.form)
        self.timer.setSingleShot(True)
        self.timer.setInterval(120)
        self.timer.timeout.connect(self.refresh)
        for field in (self.form.start,self.form.direction,self.form.kind,self.form.kind2):
            field.currentIndexChanged.connect(self.schedule)
        for field in (self.form.offset,self.form.depth,self.form.depth2):
            field.valueChanged.connect(self.schedule)
        self.form.reverse.toggled.connect(self.schedule)
        self.form.destroyed.connect(self._destroyed)

    def getStandardButtons(self):
        value=QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel
        return int(value.value if hasattr(value,"value") else value)
    def isAllowedAlterDocument(self):return False
    def isAllowedAlterSelection(self):return True
    def isAllowedAlterView(self):return True

    def schedule(self,*args):
        if self.finished:return
        self.form.sync_fields()
        self.timer.start()

    def refresh(self):
        if self.finished:return False
        self.timer.stop()
        try:
            self.session.update(**self.form.options())
            self.form.status.clear()
            return True
        except Exception as exc:
            self.form.status.setStyleSheet("color: #e53935;")
            self.form.status.setText(str(exc))
            return False

    def _destroyed(self,*args):
        if not self.finished:
            self.finished=True
            try:self.session.cancel();_restore_selection(self.selected)
            except (ReferenceError,RuntimeError):pass

    def reject(self):
        if self.finished:return True
        self.finished=True
        self.timer.stop()
        self.session.cancel()
        _restore_selection(self.selected)
        Gui.Control.closeDialog()
        return True

    def accept(self):
        if not self.refresh():return False
        pockets=self.session.commit()
        self.finished=True
        Gui.Control.closeDialog()
        Gui.Selection.clearSelection()
        for pocket in pockets:Gui.Selection.addSelection(pocket)
        App.Console.PrintMessage("CAMPSMITH Multi-Body Pocket: "+str(len(pockets))+" linked Pockets created.\n")
        return True


class MultiBodyPocketCommand:
    def GetResources(self):
        return {"Pixmap":str(Path(__file__).resolve().parent/"icons"/"multi-pocket.svg"),
                "MenuText":"Multi-Body Pocket",
                "ToolTip":"Ctrl-select one master sketch and one or more separate Bodies. Preview and create linked Pockets in all selected Bodies."}
    def IsActive(self):
        try:return App.ActiveDocument is not None and selection() is not None
        except Exception:return False
    def Activated(self):
        try:
            picked=selection()
            if picked is None:raise ValueError("Ctrl-select one master sketch and one or more target Bodies.")
            sketch,bodies=picked
            if Gui.Control.activeDialog():raise ValueError("Finish the current task first.")
            selected=_selection_snapshot()
            session=MultiPocketSession(sketch,bodies)
            try:
                panel=MultiPocketTaskPanel(session,selected)
                Gui.Selection.clearSelection()
                Gui.Control.showDialog(panel)
                panel.refresh()
            except Exception:
                if 'panel' in locals():panel.finished=True
                session.cancel()
                _restore_selection(selected)
                raise
        except Exception as error:
            App.Console.PrintError("CAMPSMITH Multi-Body Pocket: "+str(error)+"\n")
            QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"Multi-Body Pocket",str(error))


Gui.addCommand("CSM_MultiBodyPocket",MultiBodyPocketCommand())
