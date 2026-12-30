"""Native SheetMetal flange solver adapter and per-bend relief provenance.

Requires an installed SheetMetal workbench only to create/recompute Flange
features. Existing Nominal Unfold and other commands work independently.
No SheetMetal preferences, functions or installed source files are changed.
"""
from types import SimpleNamespace
import importlib
import FreeCAD as App
import Part


def upstream():
    try:
        mod=importlib.import_module("SheetMetalCmd")
        if not hasattr(mod,"SMBendWall"):
            raise ImportError("SMBendWall is unavailable")
        return mod
    except ImportError as exc:
        raise ValueError("Flange requires the SheetMetal add-on (v0.8.31 API). Install or update SheetMetal and restart FreeCAD.") from exc


class _ReliefDisabled:
    """Pass effective zero dimensions into the native solver without writing
    zero into the stored editable width/depth or changing global functions."""
    def __init__(self,obj):
        object.__setattr__(self,"_obj",obj)
    def __getattr__(self,name):
        if name in ("reliefw","reliefd"):return SimpleNamespace(Value=0.)
        if name=="UseReliefFactor":return False
        return getattr(self._obj,name)
    def __setattr__(self,name,value):
        if name in ("reliefw","reliefd","UseReliefFactor"):
            raise RuntimeError("The installed SheetMetal solver attempts to change disabled relief settings.")
        setattr(self._obj,name,value)


class FlangeFeature:
    def __init__(self,obj,base,edges,reference=None,check_reference=False):
        # Native Make Wall reads globally remembered settings in __init__.
        # Use an isolated constructor so CAMPSMITH never inherits or changes
        # the user's SheetMetal defaults, including an R0-incompatible position.
        from .flange_solver import _isolated,_NativeAdapter
        sm=upstream()
        local_tools=_NativeAdapter(sm.SheetMetalTools,taskRestoreDefaults=lambda *a,**kw:None)
        init=_isolated(sm.SMBendWall.__init__,SheetMetalTools=local_tools)
        init(self,obj,base,edges,reference,check_reference)
        obj.BendType="Material Outside"
        obj.LengthSpec="Leg"
        obj.angle=90.
        obj.kfactor=.4
        obj.radius=0.
        obj.AutoMiter=False
        obj.reliefType="Round"
        obj.reliefw=1.
        obj.reliefd=1.
        obj.UseReliefFactor=False
        obj.ReliefCuts=False
        obj.AlignABDirections=True
        obj.ReliefAllEnds=True
        obj.CSMNonnegativeOffsets=True

    def addVerifyProperties(self,obj,refAngOffset=None,checkRefFace=False):
        upstream().SMBendWall.addVerifyProperties(self,obj,refAngOffset,checkRefFace)
        if "ReliefCuts" not in obj.PropertiesList:
            obj.addProperty("App::PropertyBool","ReliefCuts","ParametersRelief",
                            "Enable native flange relief cuts; exclude this flange from Nominal Unfold automatic relief.")
            obj.ReliefCuts=False
        if "AlignABDirections" not in obj.PropertiesList:
            obj.addProperty("App::PropertyBool","AlignABDirections","Parameters",
                            "Use the first selected edge direction for each parallel group")
            # Existing projects must preserve their stored native geometry.
            obj.AlignABDirections=False
        if "ReliefAllEnds" not in obj.PropertiesList:
            obj.addProperty("App::PropertyBool","ReliefAllEnds","ParametersRelief",
                            "Add relief at eligible zero/small-gap ends, independently of Gap")
            obj.ReliefAllEnds=False
        if "CSMNonnegativeOffsets" not in obj.PropertiesList:
            obj.addProperty("App::PropertyBool","CSMNonnegativeOffsets","CAMPSMITH",
                            "Restrict new Flanges to nonnegative Gap and Extend values")
            obj.CSMNonnegativeOffsets=all(getattr(obj,n).Value>=0 for n in ("gap1","gap2","extend1","extend2"))
            obj.setEditorMode("CSMNonnegativeOffsets",2)
        if "CSMFlange" not in obj.PropertiesList:
            obj.addProperty("App::PropertyBool","CSMFlange","CAMPSMITH","CAMPSMITH Flange")
            obj.CSMFlange=True
            obj.setEditorMode("CSMFlange",2)

    def execute(self,obj):
        self.addVerifyProperties(obj)
        negative=any(getattr(obj,n).Value<0 for n in ("gap1","gap2","extend1","extend2"))
        if obj.CSMNonnegativeOffsets and negative:
            raise ValueError("Gap and Extend must be zero or positive.")
        if not negative and not obj.CSMNonnegativeOffsets:
            obj.CSMNonnegativeOffsets=True
        # Native execute only accesses ordinary properties/Shape of fp on
        # the 0.8.31 API. No changes to the original workbench are needed.
        target=obj if obj.ReliefCuts else _ReliefDisabled(obj)
        from .flange_solver import execute_flange
        execute_flange(upstream(),obj,target)

    def onDocumentRestored(self,obj):
        self.addVerifyProperties(obj)

    def getElementMapVersion(self,fp,ver,prop,restored):
        return upstream().SMBendWall.getElementMapVersion(self,fp,ver,prop,restored)

    def dumps(self):return None
    def loads(self,state):pass
    def __getstate__(self):return self.dumps()
    def __setstate__(self,state):self.loads(state)


def create_flange(doc,base,edges,reference=None,check_reference=False):
    """Create a parametric Flange; caller owns the transaction."""
    if not edges or base is None or base.Document!=doc:
        raise ValueError("Select one or more sheet edges.")
    if base.TypeId=="PartDesign::Body":
        raise ValueError("Select edges of the current Body Tip, not the Body container.")
    parent=base.getParentGeoFeatureGroup() if hasattr(base,"getParentGeoFeatureGroup") else None
    if parent is not None and parent.TypeId=="PartDesign::Body":
        if parent.Tip!=base:raise ValueError("Select the current Tip of the target Body.")
        obj=parent.newObject("PartDesign::FeaturePython","Flange")
    else:
        obj=doc.addObject("Part::FeaturePython","Flange")
        if parent is not None and parent.TypeId=="App::Part":parent.addObject(obj)
    FlangeFeature(obj,base,list(edges),reference,check_reference)
    if App.GuiUp:
        from .flange_view import FlangeViewProvider
        FlangeViewProvider(obj.ViewObject)
    doc.recompute()
    if obj.Shape.isNull() or not obj.Shape.isValid() or len(obj.Shape.Solids)!=1 or "Invalid" in obj.State:
        raise ValueError("Flange did not produce a valid single solid.")
    return obj


def _base(obj):
    link=getattr(obj,"baseObject",None)
    if link and link[0] is not None:return link[0]
    return getattr(obj,"BaseFeature",None)


def _chain(source):
    obj=source.Tip if source.TypeId=="PartDesign::Body" else source
    seen=set()
    while obj is not None and obj.Name not in seen:
        seen.add(obj.Name)
        yield obj
        obj=_base(obj)


def _parent_matrix(obj):
    # Shape includes its own Placement, but not its containing Body/Part.
    return obj.getGlobalPlacement().multiply(obj.Placement.inverse()).toMatrix()


def _in_source_frame(obj,source):
    return obj.Shape.transformed(_parent_matrix(source).inverse()*_parent_matrix(obj),True)


def _outer_cylinders(shape):
    from .engine import _outer_bend_faces,_tangent_graph
    faces=shape.Faces
    return [faces[i] for i in _outer_bend_faces(faces,_tangent_graph(shape))]


def _same_bend(a,b,thickness=0.):
    from .engine import _same_axis,_axial_overlap,_bend_theta
    ca,cb=a.Surface,b.Surface
    return (_same_axis(ca,cb.Center,cb.Axis) and _axial_overlap(a,b,ca.Axis)
            and abs(_bend_theta(a)-_bend_theta(b))<1e-5
            and min(abs(ca.Radius-cb.Radius),abs(abs(ca.Radius-cb.Radius)-thickness))<1e-4)


def _native_enabled(obj):
    if bool(getattr(obj,"CSMFlange",False)):return bool(getattr(obj,"ReliefCuts",False))
    # Native SheetMetal Make Wall has no independent toggle. A positive
    # width/depth alone is not enough: the gap must exceed minReliefGap.
    # Preserve actual stock relief configurations without suppressing
    # standard zero-gap flanges merely because of their default dimensions.
    if not all(hasattr(obj,n) for n in ("baseObject","reliefw","reliefd","gap1","gap2","minReliefGap")):
        return False
    dims=bool(getattr(obj,"UseReliefFactor",False)) or (obj.reliefw.Value>0 and obj.reliefd.Value>0)
    return dims and max(obj.gap1.Value,obj.gap2.Value)>obj.minReliefGap.Value


def mark_native_relief_bends(source,bends,thickness):
    """Associate the developed bend with the feature that created its physical
    cylinder, not the last feature or a global Relief Cuts setting."""
    excluded=[]
    for obj in _chain(source):
        if not _native_enabled(obj):continue
        base=_base(obj)
        if base is None or not hasattr(base,"Shape"):continue
        current=_in_source_frame(obj,source)
        previous=_in_source_frame(base,source)
        before=_outer_cylinders(previous)
        for f in _outer_cylinders(current):
            if not any(_same_bend(f,g) for g in before):
                excluded.append(f)
    for bend in bends:
        face=getattr(bend,"physical_face",None)
        bend.native_relief=bool(face is not None and any(_same_bend(face,f,thickness) for f in excluded))
