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
VIEW_DIRECTIONS=("Top","Bottom","Left","Right")
VIEW_SPECS=(
    ('ViewSketch','CSMFoldedViews','Folded Views',(0.,0.,0.)),
    ('HiddenViewSketch','CSMHiddenViews','Hidden Lines',(0.85,.65,0.)),
)

def pattern_children(obj):
    if 'ReferenceFace' in obj.PropertiesList:
        return [s for name,*_ in SKETCH_SPECS+VIEW_SPECS if (s:=getattr(obj,name,None)) is not None]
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

def validate_options(source,index,apply_relief,diameter,height,return_frame=False,automatic=False,slits=None):
    if not math.isfinite(height) or height<=0:
        raise ValueError("Bend label height must be positive.")
    if not automatic and (not math.isfinite(diameter) or diameter<=0):
        raise ValueError("Relief diameter must be positive.")
    if slits is None:
        from .bend_slit import related_slits
        slits=related_slits(source)
    return calculate(source.Shape,index,diameter,return_frame=return_frame,
                     apply_relief=apply_relief,automatic=automatic,source=source,slits=slits)

def ensure_relief_options(obj,automatic=False):
    _property(obj,'App::PropertyBool','AutoReliefDiameter',bool(automatic),'Options',
              'Use the detected sheet thickness as the relief diameter')
    if 'EffectiveReliefDiameter' not in obj.PropertiesList:
        _property(obj,'App::PropertyLength','EffectiveReliefDiameter',0.,'Result',
                  'Effective automatic or manual relief diameter',1)
    obj.setEditorMode('ReliefDiameter',1 if automatic else 0)


def _replace_geometry(sketch,geometry):
    # Keep each output's object identity. Constraints or hand edits are
    # discarded because this is a derived sketch, not an input sketch.
    if sketch.ConstraintCount:
        sketch.deleteAllConstraints()
    if sketch.GeometryCount:
        sketch.deleteAllGeometry()
    if geometry:
        sketch.addGeometry(geometry,False)

def _style_output(sketch,name,color):
    apply_sketch_display_defaults(sketch,name in ('CutSketch','ViewSketch'))
    if App.GuiUp:
        sketch.ViewObject.LineColor=color
        sketch.ViewObject.PointColor=color
        sketch.ViewObject.LineWidth=2.
        if name in ('BendDownSketch','HiddenViewSketch') and 'DrawStyle' in sketch.ViewObject.PropertiesList:
            try:sketch.ViewObject.DrawStyle='Dashed'
            except Exception:pass


def _create_output(obj,spec):
    name,internal,label,color=spec
    sketch=obj.Document.addObject('Sketcher::SketchObject',internal)
    sketch.Label=label
    _property(sketch,'App::PropertyLink','CSMOwner',obj,'CAMPSMITH','Parametric unfold feature',2)
    _property(obj,'App::PropertyLinkHidden',name,sketch,'Result','Generated sketch',2)
    _style_output(sketch,name,color)
    return sketch


def selected_views(obj):
    return [name for name in VIEW_DIRECTIONS if bool(getattr(obj,"Show"+name+"View",True))]


def ensure_direction_options(obj,directions=None):
    for name in VIEW_DIRECTIONS:
        prop="Show"+name+"View"
        if prop not in obj.PropertiesList or directions is not None:
            _property(obj,"App::PropertyBool",prop,directions is None or name in directions,"Options","Generate "+name.lower()+" folded view")


def ensure_view_options(obj,enabled=False,spacing=20.,directions=None):
    """Create stable output slots outside execute, including on editing an
    older saved feature. Never create document objects during recompute."""
    if not math.isfinite(spacing) or spacing<=0:
        raise ValueError("View spacing must be positive.")
    _property(obj,'App::PropertyBool','GenerateFoldedViews',bool(enabled),'Options','Generate four orthographic views of the folded source')
    _property(obj,'App::PropertyLength','ViewSpacing',spacing,'Options','Gap from flat pattern to folded views')
    ensure_direction_options(obj,directions)
    for spec in VIEW_SPECS:
        if getattr(obj,spec[0],None) is None:
            _create_output(obj,spec)


def sync_slits(obj,source):
    from .bend_slit import related_slits
    _property(obj,"App::PropertyLinkList","BendSlits",related_slits(source),"Source",
              "Manufacturing slit annotations for this sheet",2)


class NominalUnfoldFeature:
    """App::FeaturePython: Source -> feature -> linked 2D sketches.
    Hidden output links avoid circular recompute dependencies; each sketch
    has a read-only, ordinary owner link to order its recompute after ours.
    """
    def __init__(self,obj):
        obj.Proxy=self

    def execute(self,obj):
        try:
            source,index=resolve_reference(obj)
            height=float(obj.LabelHeight.Value)
            enabled=bool(getattr(obj,'GenerateFoldedViews',False) and selected_views(obj))
            result=validate_options(source,index,bool(obj.ApplyRelief),float(obj.ReliefDiameter.Value),height,return_frame=enabled,automatic=bool(getattr(obj,"AutoReliefDiameter",False)),slits=getattr(obj,"BendSlits",None))
            flat,bends,thickness,n=result[:4]
            cut,up,down,labels,up_angles,down_angles=projection_geometry(flat,bends,height)
            visible,hidden=[],[]
            if enabled:
                from .folded_views import folded_view_geometry
                visible,hidden=folded_view_geometry(source.Shape,flat,result[4],float(obj.ViewSpacing.Value),thickness,selected_views(obj))
            for (name,*_),geometries in zip(SKETCH_SPECS,(cut,up,down,labels)):
                sketch=getattr(obj,name,None)
                if sketch is None:
                    raise ValueError("Generated sketch is missing. Recreate the Nominal Unfold feature.")
                apply_sketch_display_defaults(sketch,name=='CutSketch')
                _replace_geometry(sketch,geometries)
            for (name,_,_,color),geometries in zip(VIEW_SPECS,(visible,hidden)):
                sketch=getattr(obj,name,None)
                if sketch is None:
                    if enabled:raise ValueError("Folded-view sketch is missing. Edit Nominal Unfold to restore it.")
                    continue
                _style_output(sketch,name,color)
                _replace_geometry(sketch,geometries)
                if App.GuiUp:
                    sketch.ViewObject.Visibility=bool(enabled and obj.ViewObject.Visibility)
                    if 'ShowInTree' in sketch.ViewObject.PropertiesList:
                        sketch.ViewObject.ShowInTree=enabled
            if 'EffectiveReliefDiameter' in obj.PropertiesList:
                obj.EffectiveReliefDiameter=thickness if obj.AutoReliefDiameter else float(obj.ReliefDiameter.Value)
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
            if 'EffectiveReliefDiameter' in obj.PropertiesList:obj.EffectiveReliefDiameter=0.
            for sketch in pattern_children(obj):
                try:_replace_geometry(sketch,[])
                except Exception:pass
            raise RuntimeError(obj.UpdateStatus)

    def onChanged(self,obj,prop):
        if prop=="AutoReliefDiameter" and "ReliefDiameter" in obj.PropertiesList:
            obj.setEditorMode("ReliefDiameter",1 if obj.AutoReliefDiameter else 0)

    def onDocumentRestored(self,obj):
        # Existing projects keep the previously saved manual diameter.
        ensure_relief_options(obj,bool(getattr(obj,"AutoReliefDiameter",False)))
        ensure_direction_options(obj)
        if "BendSlits" not in obj.PropertiesList and obj.ReferenceFace:
            sync_slits(obj,obj.ReferenceFace[0])
        # Upgrade generated sketches of existing v0.2.x features.
        def apply_defaults():
            try:
                for name,_,_,color in SKETCH_SPECS+VIEW_SPECS:
                    sketch=getattr(obj,name,None)
                    if sketch is not None:
                        _style_output(sketch,name,color)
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


def create_feature(doc,source,face_name,apply_relief=False,diameter=2.,label_height=2.,generate_views=False,view_spacing=20.,automatic=True,directions=None):
    obj=doc.addObject('App::FeaturePython','CSMNominalUnfold')
    obj.Label=source.Label+' - Nominal Unfold'
    _property(obj,'App::PropertyBool','CSMFlatPattern',True,'CAMPSMITH','Recognize nominal unfold',2)
    _property(obj,'App::PropertyLinkSub','ReferenceFace',(source,[face_name]),'Source','Linked model and reference face')
    _property(obj,'App::PropertyBool','ApplyRelief',bool(apply_relief),'Options','Apply tangent corner and bend-end relief')
    _property(obj,'App::PropertyLength','ReliefDiameter',diameter,'Options','Three-arc relief diameter')
    ensure_relief_options(obj,automatic)
    _property(obj,'App::PropertyLength','LabelHeight',label_height,'Options','Bend angle label height')
    _property(obj,'App::PropertyLength','SheetThickness',0.,'Result','Detected sheet thickness',1)
    _property(obj,'App::PropertyInteger','ReliefCount',0,'Result','Generated relief locations',1)
    _property(obj,'App::PropertyString','UpdateStatus','Not computed','Result','Recompute status',1)
    _property(obj,'App::PropertyFloatList','UpAngles',[],'Result','Angles ordered by positive bend sketch',2)
    _property(obj,'App::PropertyFloatList','DownAngles',[],'Result','Angles ordered by negative bend sketch',2)
    # Permanent output identities allow option toggling without changing links.
    for spec in SKETCH_SPECS:
        _create_output(obj,spec)
    ensure_view_options(obj,generate_views,view_spacing,directions)
    sync_slits(obj,source)
    NominalUnfoldFeature(obj)
    if App.GuiUp:
        from .feature_view import NominalUnfoldViewProvider
        NominalUnfoldViewProvider(obj.ViewObject)
    doc.recompute()
    if obj.UpdateStatus!='Up to date':
        raise ValueError(obj.UpdateStatus)
    return obj
