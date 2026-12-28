"""Parametric Corner Round; supports Part Design Tip or standalone solids."""
import FreeCAD as App
import Part
from .corner_round import resolve_edge,round_shape
from .sharp_feature import _container,_is_body,_property


def creation_reference(source,names):
    if source is None or not hasattr(source,"Shape") or not names:
        raise ValueError("Select one or more corner edges on the same solid.")
    names=list(dict.fromkeys(names))
    if _is_body(source):
        tip=source.Tip
        if tip is None or not hasattr(tip,"Shape"):
            raise ValueError("Select a Body with a solid Tip.")
        mapped=[]
        for name in names:
            e=resolve_edge(source.Shape,name)
            matches=[]
            for i,candidate in enumerate(tip.Shape.Edges,1):
                if abs(candidate.Length-e.Length)>1e-6:continue
                if candidate.Curve.TypeId!="Part::GeomLine":continue
                candidate=candidate.transformed(source.Placement.toMatrix(),True)
                if candidate.common(e).Length>=e.Length-1e-6:
                    matches.append("Edge"+str(i))
            if len(matches)!=1:
                raise ValueError("Cannot uniquely resolve the selected edge on the Body Tip.")
            mapped.append(matches[0])
        source,names=tip,mapped
    parent=_container(source)
    if _is_body(parent) and parent.Tip!=source:
        raise ValueError("Select the current solid Tip of the Body.")
    for name in names:resolve_edge(source.Shape,name)
    return source,names


def resolve_round(obj):
    link=obj.baseObject
    if not link or link[0] is None or not link[1] or link[0]==obj:
        raise ValueError("Set Base Object to valid source corner edges.")
    return link[0],list(link[1])


class CornerRoundFeature:
    def __init__(self,obj):
        obj.Proxy=self

    def execute(self,obj):
        try:
            source,names=resolve_round(obj)
            obj.Shape=round_shape(source.Shape,names,obj.Radius.Value)
            obj.UpdateStatus="Up to date"
        except Exception as exc:
            obj.Shape=Part.Shape()
            obj.UpdateStatus="Error: "+str(exc)
            raise RuntimeError(obj.UpdateStatus)

    def dumps(self):return None
    def loads(self,state):pass
    def __getstate__(self):return None
    def __setstate__(self,state):pass


def create_corner_round(doc,source,names,radius=1.):
    if source.Document!=doc:raise ValueError("Select edges in the active document.")
    source,names=creation_reference(source,names)
    round_shape(source.Shape,names,radius)
    parent=_container(source)
    if _is_body(parent):
        obj=parent.newObject("PartDesign::FeaturePython","CSMCornerRound")
    else:
        obj=doc.addObject("Part::FeaturePython","CSMCornerRound")
        if parent is not None:parent.addObject(obj)
    obj.Label="Corner Round"
    # Use the common baseObject convention so Nominal Unfold follows
    # the flange feature history through Corner Round for relief exclusion.
    _property(obj,"App::PropertyLinkSub","baseObject",(source,names),"Parameters","Selected source corner edges")
    _property(obj,"App::PropertyLength","Radius",float(radius),"Parameters","Profile corner radius")
    _property(obj,"App::PropertyString","UpdateStatus","Not computed","Result","Recompute status",True)
    CornerRoundFeature(obj)
    if App.GuiUp:
        from .corner_view import CornerRoundViewProvider
        CornerRoundViewProvider(obj.ViewObject)
    doc.recompute()
    if obj.UpdateStatus!="Up to date" or obj.Shape.isNull():
        error=obj.UpdateStatus
        doc.removeObject(obj.Name)
        if _is_body(parent):parent.Tip=source
        doc.recompute()
        raise ValueError(error)
    return obj
