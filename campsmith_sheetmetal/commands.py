"""CAMPSMITH Sheet Metal command registration."""
from pathlib import Path
import re
import FreeCAD as App
import FreeCADGui as Gui
try:
    from PySide import QtWidgets
except ImportError:
    from PySide import QtGui as QtWidgets

from .projection import export_group
from .feature import create_feature,follow_body_tip,resolve_reference,validate_options,pattern_children,_face_at,ensure_view_options,ensure_relief_options,selected_views,VIEW_DIRECTIONS
from .engine import _development_thickness
ICONS=Path(__file__).resolve().parent/'icons'

def _message(title,error):
    App.Console.PrintError("CAMPSMITH: "+str(error)+"\n")
    QtWidgets.QMessageBox.warning(Gui.getMainWindow(),title,str(error))

def _selection():
    selected=Gui.Selection.getSelectionEx()
    if len(selected)!=1:return None
    record=selected[0]
    names=record.SubElementNames
    if len(names)!=1:return None
    match=re.fullmatch(r"Face(\d+)",names[0])
    if not match:return None
    obj=record.Object
    if not hasattr(obj,'Shape'):return None
    i=int(match.group(1))
    if not 0<i<=len(obj.Shape.Faces):return None
    if obj.Shape.Faces[i-1].Surface.TypeId!='Part::GeomPlane':return None
    return obj,names[0],i

class NominalOptions(QtWidgets.QDialog):
    def __init__(self,parent=None,apply_relief=False,diameter=2.,height=2.,generate_views=True,spacing=20.,automatic=True,thickness=2.,directions=None):
        super().__init__(parent)
        self.setWindowTitle("Nominal Unfold")
        self.setMinimumWidth(330)
        layout=QtWidgets.QVBoxLayout(self)
        relief_group=QtWidgets.QGroupBox("Relief")
        form=QtWidgets.QFormLayout(relief_group)
        layout.addWidget(relief_group)
        self.relief=QtWidgets.QCheckBox("Apply corner and bend-end relief")
        form.addRow(self.relief)
        self.automatic=QtWidgets.QCheckBox("Automatic (Sheet Thickness)")
        self.automatic.setChecked(bool(automatic))
        form.addRow(self.automatic)
        self.diameter=QtWidgets.QDoubleSpinBox()
        self.diameter.setRange(.001,1000.)
        self.diameter.setDecimals(3)
        self.diameter.setSingleStep(.5)
        self.diameter.setSuffix(" mm")
        self.manual_diameter=diameter
        self.thickness=thickness
        def refresh(auto):
            if auto:
                self.manual_diameter=self.diameter.value()
            self.diameter.setValue(self.thickness if auto else self.manual_diameter)
            self.diameter.setEnabled(not auto)
        self.diameter.setValue(diameter)
        self.automatic.toggled.connect(refresh)
        refresh(bool(automatic))
        self.relief.setChecked(apply_relief)
        form.addRow("Relief diameter",self.diameter)
        labels_group=QtWidgets.QGroupBox("Bend Labels")
        form=QtWidgets.QFormLayout(labels_group)
        layout.addWidget(labels_group)
        self.height=QtWidgets.QDoubleSpinBox()
        self.height.setRange(.1,100.)
        self.height.setDecimals(2)
        self.height.setValue(height)
        self.height.setSuffix(" mm")
        form.addRow("Bend label height",self.height)
        views_group=QtWidgets.QGroupBox("Folded Views")
        form=QtWidgets.QFormLayout(views_group)
        layout.addWidget(views_group)
        self.views=QtWidgets.QCheckBox("Generate folded views")
        self.views.setChecked(generate_views)
        form.addRow(self.views)
        grid=QtWidgets.QGridLayout()
        self.direction_checks={}
        for i,name in enumerate(VIEW_DIRECTIONS):
            box=QtWidgets.QCheckBox(name+" View")
            box.setChecked(directions is None or name in directions)
            box.setEnabled(generate_views)
            self.views.toggled.connect(box.setEnabled)
            grid.addWidget(box,i//2,i%2)
            self.direction_checks[name]=box
        form.addRow(grid)
        self.spacing=QtWidgets.QDoubleSpinBox()
        self.spacing.setRange(.1,10000.)
        self.spacing.setDecimals(2)
        self.spacing.setValue(spacing)
        self.spacing.setSuffix(" mm")
        self.spacing.setEnabled(generate_views)
        self.views.toggled.connect(self.spacing.setEnabled)
        form.addRow("View spacing",self.spacing)
        # Explicit description of the geometric, non-calibrated development.
        note=QtWidgets.QLabel("Nominal inside dimensions. Linked 2D sketches update automatically. Manual sketch edits are replaced on update.")
        note.setWordWrap(True);layout.addWidget(note)
        buttons=QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def directions(self):
        return [name for name,box in self.direction_checks.items() if box.isChecked()]

class NominalUnfoldCommand:
    def GetResources(self):
        return {"Pixmap":str(ICONS/'nominal-unfold.svg'),"MenuText":"Nominal Unfold",
                "ToolTip":"Select a planar sheet face. Create linked 2D cut, bend and angle sketches with nominal inside dimensions."}
    def IsActive(self):
        try:return App.ActiveDocument is not None and _selection() is not None
        except Exception:return False
    def Activated(self):
        selected=_selection()
        if selected is None:
            _message("Nominal Unfold","Select exactly one planar face of a sheet-metal solid.")
            return
        source,face_name,index=selected
        try:
            source,face_name=follow_body_tip(source,face_name,index)
            index=_face_at(source,face_name)
            thickness=_development_thickness(source.Shape,index-1)
        except Exception as error:
            _message("Nominal Unfold",error);return
        options=NominalOptions(Gui.getMainWindow(),thickness=thickness)
        result=options.exec() if hasattr(options,'exec') else options.exec_()
        if result!=QtWidgets.QDialog.Accepted:return
        automatic=options.automatic.isChecked()
        diameter=options.manual_diameter if automatic else options.diameter.value()
        apply_relief=options.relief.isChecked()
        height=options.height.value()
        doc=source.Document
        begun=False
        try:
            source,face_name=follow_body_tip(source,face_name,index)
            index=_face_at(source,face_name)
            validate_options(source,index,apply_relief,diameter,height,automatic=automatic)
            doc.openTransaction("CAMPSMITH Nominal Unfold");begun=True
            group=create_feature(doc,source,face_name,apply_relief,diameter,height,options.views.isChecked(),options.spacing.value(),automatic=automatic,directions=options.directions())
            doc.commitTransaction();begun=False
            # Hide the 3D source for clear drawing view, never delete it.
            source.ViewObject.Visibility=False
            for slit in getattr(group,"BendSlits",[]):slit.ViewObject.Visibility=False
            Gui.Selection.clearSelection()
            Gui.Selection.addSelection(group)
            view=Gui.activeDocument().activeView()
            view.viewTop();view.fitAll()
            App.Console.PrintMessage(f"CAMPSMITH: {group.Label}: {len(group.UpAngles)+len(group.DownAngles)} bend segments, {group.ReliefCount} reliefs.\n")
        except Exception as error:
            if begun:doc.abortTransaction()
            _message("Nominal Unfold",error)

def edit_feature(obj):
    """Used by the view provider on double click, with current option values."""
    try:
        source,index=resolve_reference(obj)
        thickness=_development_thickness(source.Shape,index-1)
    except Exception as error:
        _message("Edit Nominal Unfold",error);return
    options=NominalOptions(Gui.getMainWindow(),bool(obj.ApplyRelief),
                           float(obj.ReliefDiameter.Value),float(obj.LabelHeight.Value),
                           bool(getattr(obj,'GenerateFoldedViews',False)),
                           float(getattr(obj,'ViewSpacing',20.)),
                           bool(getattr(obj,'AutoReliefDiameter',False)),thickness,selected_views(obj))
    result=options.exec() if hasattr(options,'exec') else options.exec_()
    if result!=QtWidgets.QDialog.Accepted:return
    automatic=options.automatic.isChecked()
    diameter=options.manual_diameter if automatic else options.diameter.value()
    apply_relief=options.relief.isChecked()
    height=options.height.value()
    doc=obj.Document
    begun=False
    try:
        doc.recompute()
        source,index=resolve_reference(obj)
        validate_options(source,index,apply_relief,diameter,height,automatic=automatic)
        doc.openTransaction("Edit Nominal Unfold");begun=True
        obj.ApplyRelief=apply_relief
        obj.ReliefDiameter=diameter
        ensure_relief_options(obj,automatic)
        obj.LabelHeight=height
        ensure_view_options(obj,options.views.isChecked(),options.spacing.value(),options.directions())
        obj.touch()
        doc.recompute()
        if obj.UpdateStatus!='Up to date':
            raise ValueError(obj.UpdateStatus)
        doc.commitTransaction();begun=False
    except Exception as error:
        if begun:
            doc.abortTransaction()
            doc.recompute()
        _message("Edit Nominal Unfold",error)


def _is_pattern(obj):
    return 'CSMFlatPattern' in obj.PropertiesList and bool(obj.CSMFlatPattern)

def _find_pattern():
    doc=App.ActiveDocument
    if doc is None:return None
    patterns=[o for o in doc.Objects if _is_pattern(o)]
    selected=Gui.Selection.getSelection()
    found=[p for p in patterns if p in selected or any(c in selected for c in pattern_children(p))]
    if len(found)==1:return found[0]
    if len(found)>1:return None
    return patterns[0] if len(patterns)==1 else None

class ExportDXFCommand:
    def GetResources(self):
        return {"Pixmap":str(ICONS/'export-dxf.svg'),"MenuText":"Export DXF",
                "ToolTip":"Export selected CAMPSMITH Nominal Unfold feature and selected Draft Text/Dimension objects. Cut: ACI 7; Bend: ACI 3. Folded views, if enabled, also use Cut; hidden edges use ACI 2/HIDDEN2."}
    def IsActive(self):
        try:return App.ActiveDocument is not None and any(_is_pattern(o) for o in App.ActiveDocument.Objects)
        except Exception:return False
    def Activated(self):
        group=_find_pattern()
        if group is None:
            _message("Export DXF","Select one CAMPSMITH Nominal Unfold feature or one of its sketches.")
            return
        default=re.sub(r'[\\/:*?"<>|]+','_',group.Label)+'.dxf'
        path,_=QtWidgets.QFileDialog.getSaveFileName(Gui.getMainWindow(),"Export DXF",default,"DXF (*.dxf)")
        if not path:return
        if not path.lower().endswith('.dxf'):path+='.dxf'
        try:
            if getattr(group,'GenerateFoldedViews',False):
                App.Console.PrintWarning("CAMPSMITH: DXF includes folded views on Cut. For machine cutting, disable Generate folded views and export again.\n")
            from .draft_dxf import is_annotation
            export_group(group,path,[o for o in Gui.Selection.getSelection() if is_annotation(o)])
            App.Console.PrintMessage("CAMPSMITH DXF saved: "+path+"\n")
        except Exception as error:_message("Export DXF",error)

Gui.addCommand("CSM_NominalUnfold",NominalUnfoldCommand())
Gui.addCommand("CSM_ExportDXF",ExportDXFCommand())
