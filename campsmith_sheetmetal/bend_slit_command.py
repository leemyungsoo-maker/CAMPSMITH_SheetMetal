"""Create/edit manufacturing-only bend cuts."""
from pathlib import Path
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtWidgets as Qt
from .bend_slit import create_slit, resolve, resolve_object, _source
from .commands import _message
ICON=str(Path(__file__).parent/"icons"/"bend-slit.svg")

def _body_edge(obj,name):
    body=obj.getParentGeoFeatureGroup()
    if not body or body.TypeId!="PartDesign::Body" or body.Tip!=obj:return obj,name
    edge=obj.Shape.getElement(name).transformed(body.Placement.toMatrix())
    matches=[i for i,e in enumerate(body.Shape.Edges,1) if abs(e.Length-edge.Length)<1e-6 and e.common(edge).Length>=edge.Length-1e-6]
    if len(matches)!=1:raise ValueError("Select the edge on the final Body.")
    return body,"Edge"+str(matches[0])

def selection():
    entries=[]
    for rec in Gui.Selection.getSelectionEx():
        for name in rec.SubElementNames:
            if not name.startswith("Edge"):raise ValueError("Select the bend edge, then cutout edges.")
            entries.append(_body_edge(rec.Object,name))
    if not entries or any(o!=entries[0][0] for o,_ in entries):raise ValueError("Select edges on one sheet.")
    return entries[0][0],entries[0][1],[n for _,n in entries[1:]]

class SlitOptions(Qt.QDialog):
    def __init__(self,source,bend,holes,obj=None):
        super().__init__(Gui.getMainWindow())
        self.setWindowTitle("Bend Slit")
        layout=Qt.QFormLayout(self)
        self.auto=Qt.QCheckBox("Automatic length from selected cutouts")
        self.auto.setChecked(obj.AutomaticLength if obj else bool(holes));self.auto.setEnabled(bool(holes))
        layout.addRow(self.auto)
        self.fields={}
        for name,label,default in (("Start","Start from edge A",0.),("Length","Length",1.),("ExtendA","Extend A",0.),("ExtendB","Extend B",0.)):
            field=Qt.QDoubleSpinBox();field.setRange(0.,100000.);field.setDecimals(3);field.setSuffix(" mm")
            field.setValue(getattr(obj,name).Value if obj else default);self.fields[name]=field
            layout.addRow(label,field)
        self.note=Qt.QLabel();self.note.setWordWrap(True);layout.addRow(self.note)
        buttons=Qt.QDialogButtonBox(Qt.QDialogButtonBox.Ok|Qt.QDialogButtonBox.Cancel);layout.addRow(buttons)
        buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject)
        def update(*_):
            for name in ("Start","Length"):self.fields[name].setEnabled(not self.auto.isChecked())
            try:
                _,values,_=resolve(source,bend,holes,*self.values())
                self.note.setStyleSheet("");self.note.setText("CUT length: %.3f mm. No solid geometry is removed."%sum(b-a for a,b in values))
                buttons.button(Qt.QDialogButtonBox.Ok).setEnabled(True)
            except Exception as error:
                self.note.setStyleSheet("color:red");self.note.setText(str(error));buttons.button(Qt.QDialogButtonBox.Ok).setEnabled(False)
        self.auto.toggled.connect(update)
        for field in self.fields.values():field.valueChanged.connect(update)
        update()
    def values(self):
        return (self.auto.isChecked(),*(self.fields[n].value() for n in ("Start","Length","ExtendA","ExtendB")))

def run_dialog(source,bend,holes,obj=None):
    dlg=SlitOptions(source,bend,holes,obj)
    if (dlg.exec() if hasattr(dlg,"exec") else dlg.exec_())!=Qt.QDialog.Accepted:return
    doc=source.Document;doc.openTransaction("Bend Slit")
    try:
        values=dlg.values()
        if obj:
            for name,val in zip(("AutomaticLength","Start","Length","ExtendA","ExtendB"),values):setattr(obj,name,val)
            doc.recompute()
            if obj.UpdateStatus!="Up to date":raise ValueError(obj.UpdateStatus)
        else:obj=create_slit(doc,source,bend,holes,*values)
        for p in doc.Objects:
            if obj in getattr(p,"BendSlits",[]) and p.UpdateStatus!="Up to date":raise ValueError(p.UpdateStatus)
        doc.commitTransaction()
        Gui.Selection.clearSelection();Gui.Selection.addSelection(obj)
    except Exception:
        doc.abortTransaction();doc.recompute();raise

class SlitView:
    def __init__(self,vobj):
        vobj.Proxy=self
        vobj.LineColor=(1.,0.,0.);vobj.LineWidth=4.
    def getIcon(self):return ICON
    def attach(self,vobj):self.Object=vobj.Object
    def doubleClicked(self,vobj):
        obj=vobj.Object
        try:run_dialog(_source(obj),obj.BendReference[1][0],obj.CutoutEdges[1] if obj.CutoutEdges else [],obj)
        except Exception as exc:_message("Bend Slit",exc)
        return True
    def dumps(self):return None
    def loads(self,state):pass

class Command:
    def GetResources(self):
        return {"Pixmap":ICON,"MenuText":"Bend Slit","ToolTip":"Select a straight bend edge, then Ctrl-select cutout edges. Create manufacturing-only laser cut lines in Nominal Unfold."}
    def IsActive(self):
        try:return App.ActiveDocument is not None and bool(selection())
        except Exception:return False
    def Activated(self):
        try:run_dialog(*selection())
        except Exception as exc:_message("Bend Slit",exc)
Gui.addCommand("CSM_BendSlit",Command())
