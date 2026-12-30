"""Parametric manufacturing-only bend slits. Never alter the source solid."""
import math
import FreeCAD as App
import Part
from .engine import _outer_bend_faces,_tangent_graph,_same_axis,_axial_overlap,_opposite_planes,_development_thickness
from .slit_geometry import points,merge,TOL

def _element(source,name):
    e=source.Shape.getElement(name)
    if e is None or e.ShapeType!="Edge":raise ValueError("Bend Slit requires valid edge references.")
    return e

def _axis_interval(edges,axis):
    # Transform the projection axis onto X and use kernel bounds of each
    # curve, including extrema between vertices of closed circles/arcs.
    rotation=App.Rotation(axis,App.Vector(1,0,0))
    matrix=App.Placement(App.Vector(),rotation).toMatrix()
    boxes=[e.transformed(matrix,True).BoundBox for e in edges]
    return min(b.XMin for b in boxes),max(b.XMax for b in boxes)

def resolve(source,bend_name,hole_names,automatic=True,start=0.,length=1.,extend_a=0.,extend_b=0.):
    shape=source.Shape
    edge=_element(source,bend_name)
    if edge.Curve.TypeId!="Part::GeomLine" or edge.Length<=TOL:
        raise ValueError("Select a straight edge along a bend first.")
    a,b=points(edge);direction=(b-a).normalize()
    faces=shape.Faces;graph=_tangent_graph(shape)
    outer=_outer_bend_faces(faces,graph)
    candidates=[]
    for i,neighbors in outer.items():
        f=faces[i]
        if abs(f.Surface.Axis.normalize().dot(direction))<1-1e-7 or not _axial_overlap(edge,f,direction):continue
        direct=any(e.isSame(edge) for e in f.Edges)
        # R0 inside hinge lies on the cylinder axis. For a positive-radius
        # inner tangent, require its parent planar skin to match the outside.
        adjacent=shape.ancestorsOfType(edge,Part.Face)
        related=False
        if not direct:
            if _same_axis(f.Surface,a,direction):
                related=True
            else:
                for j in neighbors:
                    t=_development_thickness(shape,j)
                    if any(g.Surface.TypeId=="Part::GeomPlane" and _opposite_planes(g,faces[j],t)
                           for g in adjacent):
                        for inner in adjacent:
                            if (inner.Surface.TypeId=="Part::GeomCylinder" and
                                _same_axis(inner.Surface,f.Surface.Center,f.Surface.Axis) and
                                abs(f.Surface.Radius-inner.Surface.Radius-t)<1e-5):
                                related=True
        if direct or related:candidates.append((i,neighbors))
    if len(candidates)!=1:
        raise ValueError("Select a straight edge of exactly one sheet-metal bend (inside hinge or outer tangent).")
    i,neighbors=candidates[0];bend=faces[i]
    axis=bend.Surface.Axis.normalize()
    lo,hi=_axis_interval([e for e in bend.Edges],direction)
    if not all(math.isfinite(v) and v>=0 for v in (start,length,extend_a,extend_b)):
        raise ValueError("Slit dimensions must be nonnegative.")
    if automatic:
        if not hole_names:raise ValueError("Select one or more hole/cutout edges after the bend edge.")
        intervals=[];wires=[]
        for name in hole_names:
            hole=_element(source,name)
            matches=[]
            for face in shape.ancestorsOfType(hole,Part.Face):
                if face.Surface.TypeId!="Part::GeomPlane":continue
                same_panel=any(face.isSame(faces[j]) or _opposite_planes(face,faces[j],_development_thickness(shape,j)) for j in neighbors)
                if not same_panel:continue
                for wire in face.Wires:
                    if wire.isSame(face.OuterWire):continue
                    if any(e.isSame(hole) for e in wire.Edges):matches.append(wire)
            if not matches:raise ValueError("Select an internal cutout on a panel adjacent to this bend.")
            wire=matches[0]
            if not any(wire.isSame(w) for w in wires):wires.append(wire)
        intervals=[_axis_interval(wire.Edges,direction) for wire in wires]
    else:
        if length<=TOL:raise ValueError("Slit length must be positive.")
        pos=a.dot(direction)+start
        intervals=[(pos,pos+length)]
    intervals=merge([(max(lo,x-extend_a),min(hi,y+extend_b)) for x,y in intervals])
    if not intervals:raise ValueError("The slit does not overlap the selected bend.")
    # In the initial implementation do not permit fully severing a bend.
    if sum(y-x for x,y in intervals)>=hi-lo-TOL:
        raise ValueError("A slit must leave part of the bend connected.")
    # Return physical bend and intervals in its cylinder-axis coordinate.
    sense=1. if axis.dot(direction)>0 else -1.
    values=merge([tuple(sorted((x*sense,y*sense))) for x,y in intervals])
    overlay=[Part.makeLine(a+direction*(x-a.dot(direction)),a+direction*(y-a.dot(direction))) for x,y in intervals]
    return bend,values,overlay

def _source(obj):
    return obj.BendReference[0] if obj.BendReference else None

def is_slit(obj):
    return bool(getattr(obj,"CSMBendSlit",False))

def related_slits(source):
    if source is None:return []
    return [o for o in source.Document.Objects if is_slit(o) and _source(o)==source]

def resolve_object(obj):
    source=_source(obj)
    if source is None:raise ValueError("Bend Slit source is missing.")
    cutouts=obj.CutoutEdges
    if obj.AutomaticLength and (not cutouts or cutouts[0]!=source):
        raise ValueError("Bend Slit cutout references are missing.")
    return resolve(source,obj.BendReference[1][0],cutouts[1] if cutouts else [],
                   obj.AutomaticLength,obj.Start.Value,obj.Length.Value,obj.ExtendA.Value,obj.ExtendB.Value)

class BendSlitFeature:
    def __init__(self,obj,source,bend,holes,automatic,start,length,ea,eb):
        obj.addProperty("App::PropertyBool","CSMBendSlit","CAMPSMITH");obj.CSMBendSlit=True;obj.setEditorMode("CSMBendSlit",2)
        obj.addProperty("App::PropertyLinkSub","BendReference","Source");obj.BendReference=(source,[bend])
        obj.addProperty("App::PropertyLinkSub","CutoutEdges","Source")
        if holes:obj.CutoutEdges=(source,list(holes))
        obj.addProperty("App::PropertyBool","AutomaticLength","Slit");obj.AutomaticLength=automatic
        for n,v in (("Start",start),("Length",length),("ExtendA",ea),("ExtendB",eb)):
            obj.addProperty("App::PropertyLength",n,"Slit");setattr(obj,n,v)
        obj.addProperty("App::PropertyString","UpdateStatus","Result");obj.setEditorMode("UpdateStatus",1)
        obj.Proxy=self
    def execute(self,obj):
        try:
            bend,intervals,overlay=resolve_object(obj)
            source=_source(obj)
            # Overlay is an independent wire object, not a Body/solid feature.
            matrix=source.getGlobalPlacement().multiply(source.Placement.inverse()).toMatrix()
            obj.Shape=Part.Compound([e.transformed(matrix,True) for e in overlay])
            obj.UpdateStatus="Up to date"
        except Exception as exc:
            obj.Shape=Part.Shape();obj.UpdateStatus="Error: "+str(exc)
            raise ValueError(obj.UpdateStatus)
    def dumps(self):return None
    def loads(self,state):pass

def create_slit(doc,source,bend,holes,automatic=True,start=0.,length=1.,extend_a=0.,extend_b=0.):
    resolve(source,bend,holes,automatic,start,length,extend_a,extend_b)
    obj=doc.addObject("Part::FeaturePython","CSMBendSlit")
    obj.Label="Bend Slit"
    BendSlitFeature(obj,source,bend,holes,automatic,start,length,extend_a,extend_b)
    if App.GuiUp:
        from .bend_slit_command import SlitView
        SlitView(obj.ViewObject)
    from .feature import sync_slits
    for pattern in doc.Objects:
        if getattr(pattern,"CSMFlatPattern",False) and getattr(pattern,"ReferenceFace",None) and pattern.ReferenceFace[0]==source:
            sync_slits(pattern,source)
            pattern.touch()
    doc.recompute()
    if obj.UpdateStatus!="Up to date":raise ValueError(obj.UpdateStatus)
    return obj

def projected_slits(source,bends,slits):
    out=[]
    for obj in slits:
        if _source(obj)!=source:raise ValueError("Bend Slit is linked to a different sheet.")
        physical,intervals,_=resolve_object(obj)
        axis=physical.Surface.Axis.normalize()
        matched=False
        for b in bends:
            f=getattr(b,"physical_face",None)
            if f is None or not _same_axis(f.Surface,physical.Surface.Center,axis) or not _axial_overlap(f,physical,axis):continue
            # Cylinders on opposite skins may have opposite axis direction.
            orient=1. if f.Surface.Axis.normalize().dot(axis)>0 else -1.
            s,e=b.axial_start*orient,b.axial_end*orient
            if abs(e-s)<TOL:continue
            a,z=points(b.line)
            for low,high in intervals:
                l=max(min(s,e),low);h=min(max(s,e),high)
                if h-l<=TOL:continue
                matched=True
                out.append(Part.makeLine(a+(z-a)*((l-s)/(e-s)),a+(z-a)*((h-s)/(e-s))))
        if not matched:raise ValueError("Bend Slit could not be mapped to the developed bend.")
    return out
