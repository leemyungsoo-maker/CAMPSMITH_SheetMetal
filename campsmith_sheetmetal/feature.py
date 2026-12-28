"""Parametric Nominal Unfold feature and its generated, dependent sketches."""
import math
import FreeCAD as App
from .projection import calculate,projection_geometry,apply_sketch_display_defaults

SKETCH_SPECS=(
    ('CutSketch','CSMCut','Cut',(0.,0.,0.)),
    ('BendUpSketch','CSMBendUp','Bend (+)',(0.,.8,.2)),
    ('BendDownSketch','CSMBendDown','Bend (-)',(0.,.8,.2)),
    ('LabelSketch','CSMBendLabels','Bend Angles',(0.,.8,.2)),
)

def pattern_children(obj):
    if 'ReferenceFace' in obj.PropertiesList:
        return [s for name,*_ in SKETCH_SPECS if (s:=getattr(obj,name,None)) is not None]
    # v0.1.x snapshot groups remain exportable.
    return list(getattr(obj,'Group',[]))

def _property(obj,kind,name,value,group,description,mode=0):
    if name not in obj.PropertiesList:
        obj.addProperty(kind,name,group,description)
    setattr(obj,name,value)
    if mode: obj.setEditorMode(name,mode)

def _face_at(source,sub):
    """Resolve FreeCAD's LinkSub using the shape's current mapped element."""
    if source is None or not hasattr(source,'Shape') or source.Shape.isNull():
        raise ValueError("Select a valid reference face.")
    shape=source.Shape
    try:
        face=shape.getElement(sub)
    except Exception:
        face=source.getSubObject(sub)
    if face is None or getattr(face,'ShapeType',None)!='Face':
        raise ValueError("Reference face no longer exists. Choose another planar face.")
    if face.Surface.TypeId!='Part::GeomPlane':
        raise ValueError("Reference face must be planar.")
    for i,f in enumerate(shape.Faces,1):
        if f.isSame(face):
            return i
    raise ValueError("Reference face no longer belongs to the current shape.")

def resolve_reference(obj):
    ref=obj.ReferenceFace
    if not ref or not ref[0] or len(ref[1])!=1:
        raise ValueError("Reference face is missing. Set Reference Face in the feature properties.")
    source,subs=ref
    return source,_face_at(source,subs[0])

def follow_body_tip(source,face_name,index):
    """A final PartDesign feature can be linked through its Body, so added
    features downstream also update the unfold, provided the face survives.
    Verify geometric correspondence before switching the actual reference.
    """
    try:
        body=source.getParentGeoFeatureGroup()
        if not body or body.TypeId!='PartDesign::Body' or body.Tip!=source:
            return source,face_name
        a=source.Shape.Faces[index-1].transformed(body.Placement.toMatrix())
        # Prefer corresponding number, then search for the same geometric face.
        indices=[index]+[j for j in range(1,len(body.Shape.Faces)+1) if j!=index]
        for j in indices:
            if j>len(body.Shape.Faces):continue
            b=body.Shape.Faces[j-1]
            if b.Surface.TypeId!='Part::GeomPlane':continue
            if abs(a.Area-b.Area)>max(1e-5,a.Area*1e-7):continue
            if a.normalAt(0,0).dot(b.normalAt(0,0))<1.-1e-7:continue
            if a.common(b).Area>=a.Area-max(1e-5,a.Area*1e-7):
                return body,'Face'+str(j)
    except Exception:
        pass
    return source,face_name

def validate_options(source,index,apply_relief,diameter,height):
    if not math.isfinite(height) or height<=0:
        raise ValueError("Bend label height must be positive.")
    if apply_relief and (not math.isfinite(diameter) or diameter<=0):
        raise ValueError("Relief diameter must be positive.")
    return calculate(source.Shape,index,diameter if apply_relief else None)

def _replace_geometry(sketch,geometry):
    # Keep each output's object identity. Constraints or hand edits are
    # discarded because this is a derived sketch, not an input sketch.
    if sketch.ConstraintCount:
        sketch.deleteAllConstraints()
    if sketch.GeometryCount:
        sketch.deleteAllGeometry()
    if geometry:
        sketch.addGeometry(geometry,False)

class NominalUnfoldFeature:
    """App::FeaturePython: Source -> feature -> four regular sketches.
    Hidden output links avoid circular recompute dependencies; each sketch
    has a read-only, ordinary owner link to order its recompute after ours.
    """
    def __init__(self,obj):
        obj.Proxy=self

    def execute(self,obj):
        try:
            source,index=resolve_reference(obj)
            height=float(obj.LabelHeight.Value)
            flat,bends,thickness,n=validate_options(
                source,index,bool(obj.ApplyRelief),float(obj.ReliefDiameter.Value),height)
            cut,up,down,labels,up_angles,down_angles=projection_geometry(flat,bends,height)
            for (name,*_),geometries in zip(SKETCH_SPECS,(cut,up,down,labels)):
                sketch=getattr(obj,name,None)
                if sketch is None:
                    raise ValueError("Generated sketch is missing. Recreate the Nominal Unfold feature.")
                apply_sketch_display_defaults(sketch,name=='CutSketch')
                _replace_geometry(sketch,geometries)
            obj.SheetThickness=thickness
            obj.ReliefCount=n
            obj.UpAngles=up_angles
            obj.DownAngles=down_angles
            obj.UpdateStatus='Up to date'
        except Exception as exc:
            # Never let an invalid source leave a previous valid cut pattern
            # apparently current, or enable its manufacturing export.
            obj.UpdateStatus='Error: '+str(exc)
            obj.UpAngles=[]
            obj.DownAngles=[]
            obj.ReliefCount=0
            obj.SheetThickness=0.
            for sketch in pattern_children(obj):
                try:_replace_geometry(sketch,[])
                except Exception:pass
            raise RuntimeError(obj.UpdateStatus)

    def onDocumentRestored(self,obj):
        # Upgrade generated sketches of existing v0.2.x features.
        def apply_defaults():
            try:
                for name,*_ in SKETCH_SPECS:
                    sketch=getattr(obj,name,None)
                    if sketch is not None:
                        apply_sketch_display_defaults(sketch,name=='CutSketch')
            except (ReferenceError,RuntimeError):
                # A queued callback can outlive a document closed by the user.
                pass
        apply_defaults()
        if App.GuiUp:
            # GuiDocument.xml restores saved view colors after App properties.
            # Apply our display default again after this restoration finishes.
            try:from PySide import QtCore
            except ImportError:
                try:from PySide6 import QtCore
                except ImportError:from PySide2 import QtCore
            QtCore.QTimer.singleShot(0,apply_defaults)

    def dumps(self):
        return None
    def loads(self,state):
        pass
    def __getstate__(self):
        return None
    def __setstate__(self,state):
        pass


def create_feature(doc,source,face_name,apply_relief=False,diameter=2.,label_height=2.):
    obj=doc.addObject('App::FeaturePython','CSMNominalUnfold')
    obj.Label=source.Label+' - Nominal Unfold'
    _property(obj,'App::PropertyBool','CSMFlatPattern',True,'CAMPSMITH','Recognize nominal unfold',2)
    _property(obj,'App::PropertyLinkSub','ReferenceFace',(source,[face_name]),'Source','Linked model and reference face')
    _property(obj,'App::PropertyBool','ApplyRelief',bool(apply_relief),'Options','Apply tangent corner and bend-end relief')
    _property(obj,'App::PropertyLength','ReliefDiameter',diameter,'Options','Three-arc relief diameter')
    _property(obj,'App::PropertyLength','LabelHeight',label_height,'Options','Bend angle label height')
    _property(obj,'App::PropertyLength','SheetThickness',0.,'Result','Detected sheet thickness',1)
    _property(obj,'App::PropertyInteger','ReliefCount',0,'Result','Generated relief locations',1)
    _property(obj,'App::PropertyString','UpdateStatus','Not computed','Result','Recompute status',1)
    _property(obj,'App::PropertyFloatList','UpAngles',[],'Result','Angles ordered by positive bend sketch',2)
    _property(obj,'App::PropertyFloatList','DownAngles',[],'Result','Angles ordered by negative bend sketch',2)
    # All four sketch objects exist permanently; a direction with zero bends
    # has an empty sketch so later topology changes need not create objects.
    for name,internal,label,color in SKETCH_SPECS:
        sk=doc.addObject('Sketcher::SketchObject',internal)
        sk.Label=label
        apply_sketch_display_defaults(sk,name=='CutSketch')
        _property(sk,'App::PropertyLink','CSMOwner',obj,'CAMPSMITH','Parametric unfold feature',2)
        _property(obj,'App::PropertyLinkHidden',name,sk,'Result','Generated sketch',2)
        if App.GuiUp:
            sk.ViewObject.LineColor=color
            sk.ViewObject.PointColor=color
            sk.ViewObject.LineWidth=2.
            if name=='BendDownSketch' and 'DrawStyle' in sk.ViewObject.PropertiesList:
                try:sk.ViewObject.DrawStyle='Dashed'
                except Exception:pass
    NominalUnfoldFeature(obj)
    if App.GuiUp:
        from .feature_view import NominalUnfoldViewProvider
        NominalUnfoldViewProvider(obj.ViewObject)
    doc.recompute()
    if obj.UpdateStatus!='Up to date':
        raise ValueError(obj.UpdateStatus)
    return obj
