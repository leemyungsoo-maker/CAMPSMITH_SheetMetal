"""Parametric Sharp Fold feature. Source and sketch links stay editable."""
import FreeCAD as App
import Part
from .feature import _face_at
from .sharp_fold import fold_shape


def _container(obj):
    try:
        return obj.getParentGeoFeatureGroup()
    except AttributeError:
        return None


def _parent_placement(obj):
    # Shape already includes the object's own Placement. Only transport
    # the enclosing Part/Body coordinate frame here (avoid double-placement).
    try:
        return obj.getGlobalPlacement().multiply(obj.Placement.inverse())
    except AttributeError:
        return App.Placement()


def _is_body(obj):
    return bool(obj and obj.TypeId == "PartDesign::Body")


def _matching_face(shape, target):
    matches = []
    n = target.normalAt(0,0).normalize()
    tol = max(1e-5, target.Area*1e-7)
    for i, f in enumerate(shape.Faces,1):
        if (f.Surface.TypeId != "Part::GeomPlane"
                or abs(f.Area-target.Area) > tol
                or f.normalAt(0,0).normalize().dot(n) < 1.-1e-7):
            continue
        try:
            if f.common(target).Area >= target.Area-tol:
                matches.append(i)
        except Exception:
            continue
    if len(matches) != 1:
        raise ValueError("The selected face could not be mapped uniquely to the current Body tip.")
    return "Face"+str(matches[0])


def creation_reference(source, name, sketch):
    """A fold consumes the current solid, never the Body that will contain it."""
    if not source or not sketch or source.Document != sketch.Document:
        raise ValueError("Select the source face and its bend sketch in the same document.")
    if sketch.TypeId != "Sketcher::SketchObject":
        raise ValueError("Select one bend sketch containing a straight line.")
    index = _face_at(source,name)
    if _is_body(source):
        body = source
        tip = body.Tip
        if tip is None or not hasattr(tip,"Shape") or len(tip.Shape.Solids)!=1:
            raise ValueError("Select a Body with a valid solid Tip.")
        # Body.Shape is in its enclosing frame, while Tip.Shape is in Body
        # coordinates. Match the actual face, not a guessed face number.
        selected_face = body.Shape.Faces[index-1].transformed(body.Placement.toMatrix().inverse())
        name = _matching_face(tip.Shape, selected_face)
        source = tip
    source_container = _container(source)
    sketch_container = _container(sketch)
    if _is_body(source_container):
        if source != source_container.Tip:
            raise ValueError("Select the current solid Tip of the Body before adding Sharp Fold.")
        if sketch_container != source_container:
            raise ValueError("Place the bend sketch in the same Body as the selected face.")
    elif sketch_container != source_container:
        # Keep Links within their container. The sketch and source should
        # both be outside a Body or be in the same App::Part.
        raise ValueError("Place the source and bend sketch in the same part/container.")
    return source,name


def bend_edge_in_source_frame(source, sketch):
    if sketch is None or sketch.TypeId != "Sketcher::SketchObject":
        raise ValueError("Set Bend Line to a sketch containing one straight line.")
    if sketch.Shape.isNull() or len(sketch.Shape.Edges) != 1:
        raise ValueError("The bend sketch must contain exactly one non-construction line.")
    edge = sketch.Shape.Edges[0]
    transform = _parent_placement(source).inverse().multiply(_parent_placement(sketch))
    return edge.transformed(transform.toMatrix())


def resolve_fold(obj):
    ref = obj.ReferenceFace
    if not ref or ref[0] is None or len(ref[1]) != 1:
        raise ValueError("Set Base Object to one planar face of the source solid.")
    source, names = ref
    if source == obj or obj.BendLine == obj:
        raise ValueError("Sharp Fold may not reference itself.")
    return source, _face_at(source,names[0]), obj.BendLine


def calculate_fold(source, index, sketch, angle, flip_direction=False,
                   flip_side=False, unbend=False):
    edge = bend_edge_in_source_frame(source,sketch)
    return fold_shape(source.Shape,index,edge,angle,flip_direction,flip_side,unbend)


def _property(obj,kind,name,value,group,description,read_only=False):
    if name not in obj.PropertiesList:
        obj.addProperty(kind,name,group,description)
    setattr(obj,name,value)
    if read_only:
        obj.setEditorMode(name,1)


class SharpFoldFeature:
    def __init__(self,obj):
        obj.Proxy=self

    def execute(self,obj):
        try:
            source,index,sketch=resolve_fold(obj)
            obj.Shape=calculate_fold(source,index,sketch,obj.BendAngle.Value,
                                     obj.FlipDirection,obj.FlipMovingSide,obj.Unbend)
            obj.UpdateStatus="Up to date"
        except Exception as exc:
            obj.Shape=Part.Shape()
            obj.UpdateStatus="Error: "+str(exc)
            raise RuntimeError(obj.UpdateStatus)

    def dumps(self):
        return None
    def loads(self,state):
        pass
    def __getstate__(self):
        return None
    def __setstate__(self,state):
        pass


def create_sharp_fold(doc,source,face_name,sketch,angle=90.,flip_direction=False,
                      flip_side=False,unbend=False):
    source,face_name = creation_reference(source,face_name,sketch)
    idx = _face_at(source,face_name)
    # Validate before changing Tip or creating any document object.
    calculate_fold(source,idx,sketch,angle,flip_direction,flip_side,unbend)
    parent = _container(source)
    if _is_body(parent):
        obj = parent.newObject("PartDesign::FeaturePython","CSMSharpFold")
    else:
        obj = doc.addObject("Part::FeaturePython","CSMSharpFold")
        if parent is not None:
            parent.addObject(obj)
    obj.Label="Sharp Fold"
    _property(obj,"App::PropertyLinkSub","ReferenceFace",(source,[face_name]),
              "Parameters","Base Object: selected planar sheet face")
    _property(obj,"App::PropertyLink","BendLine",sketch,"Parameters",
              "Bend line sketch")
    _property(obj,"App::PropertyString","Position","Intersection of Planes",
              "Parameters","At R0 nominal allowance all bend-line positions coincide",True)
    _property(obj,"App::PropertyAngle","BendAngle",angle,"Parameters","Angle of rotation")
    _property(obj,"App::PropertyBool","FlipDirection",flip_direction,
              "Parameters","Reverse the bend direction")
    _property(obj,"App::PropertyBool","FlipMovingSide",flip_side,
              "Parameters","Swap the fixed and moving portions of the sheet")
    _property(obj,"App::PropertyBool","Unbend",unbend,"Parameters",
              "Temporarily show the source before folding")
    _property(obj,"App::PropertyString","UpdateStatus","Not computed",
              "Result","Recompute status",True)
    SharpFoldFeature(obj)
    if App.GuiUp:
        from .sharp_view import SharpFoldViewProvider
        SharpFoldViewProvider(obj.ViewObject)
    doc.recompute()
    if obj.UpdateStatus != "Up to date" or obj.Shape.isNull():
        error = obj.UpdateStatus
        doc.removeObject(obj.Name)
        if _is_body(parent):
            parent.Tip = source
        doc.recompute()
        raise ValueError(error)
    return obj
