"""Round an exposed square sheet corner using an exact quarter-arc cut.
No OCC fillet operation is used. The cut is bounded by the selected edge's
two endpoints (the thickness of the local sheet).
"""
import math
import Part
from FreeCAD import Vector
TOL=1e-6


def resolve_edge(shape,name):
    try:e=shape.getElement(name)
    except Exception as exc:raise ValueError("The selected edge no longer exists.") from exc
    if not isinstance(e,Part.Edge) or e.Curve.TypeId!="Part::GeomLine" or e.Length<TOL:
        raise ValueError("Select a straight thickness-direction edge of a square sheet corner.")
    return e


def _span(face,axis):
    vals=[v.Point.dot(axis) for v in face.Vertexes]
    return max(vals)-min(vals)


def corner_cutter(shape,edge,radius):
    """Detect the two exposed, planar perpendicular end walls, cut inward."""
    if not math.isfinite(radius) or radius<=TOL:
        raise ValueError("Radius must be positive.")
    p=edge.valueAt(edge.FirstParameter)
    q=edge.valueAt(edge.LastParameter)
    along=q-p
    axis=Vector(along).normalize()
    faces=shape.ancestorsOfType(edge,Part.Face)
    if len(faces)!=2 or any(f.Surface.TypeId!="Part::GeomPlane" for f in faces):
        raise ValueError("Corner Round requires two planar faces at a square corner.")
    n1,n2=[f.normalAt(0,0).normalize() for f in faces]
    if abs(n1.dot(n2))>TOL or max(abs(n.dot(axis)) for n in (n1,n2))>TOL:
        raise ValueError("Corner Round requires a 90-degree thickness edge.")
    thickness=edge.Length
    # End-wall faces must occupy exactly this thickness interval. A long
    # edge shared by broad faces, or only part of a thicker corner, is not
    # an exposed sheet corner. At a touching flange the opposite sheet skin
    # may be fused, so one actual adjacent planar skin is sufficient.
    if any(abs(_span(f,axis)-thickness)>TOL for f in faces):
        raise ValueError("Select the complete thickness edge, not a bend or split edge.")
    skins=[]
    for f in shape.ancestorsOfType(edge.Vertexes[0],Part.Face)+shape.ancestorsOfType(edge.Vertexes[-1],Part.Face):
        if f.Surface.TypeId!="Part::GeomPlane":continue
        if abs(f.normalAt(0,0).normalize().dot(axis))>1-TOL and f.Area>thickness*thickness:
            skins.append(f)
    if not skins:
        raise ValueError("Cannot identify a planar sheet surface at this corner.")
    u,v=-n1,-n2
    a=p+u*radius;b=p+v*radius
    mid=p+(u+v)*(radius*(1.-1./math.sqrt(2.)))
    arc=Part.Arc(a,mid,b).toShape()
    wire=Part.Wire([Part.makeLine(p,a),arc,Part.makeLine(b,p)])
    face=Part.Face(wire)
    cutter=face.extrude(along)
    # Reject concave corners, oversize radii, holes, and interrupted material.
    # The intended exact cutter must be completely contained in this sheet.
    volume=cutter.Volume
    if volume<TOL or abs(shape.common(cutter).Volume-volume)>max(TOL,volume*1e-6):
        raise ValueError("Radius is too large or the selected edge is not a convex sheet corner.")
    return cutter


def round_shape(shape,names,radius):
    if shape.isNull() or len(shape.Solids)!=1 or not shape.isValid():
        raise ValueError("Select one valid sheet-metal solid.")
    if not names:raise ValueError("Select one or more thickness-direction corner edges.")
    cutters=[]
    seen=[]
    for name in names:
        edge=resolve_edge(shape,name)
        if any(edge.isSame(old) for old in seen):continue
        seen.append(edge)
        cut=corner_cutter(shape,edge,float(radius))
        if any(cut.common(old).Volume>TOL for old in cutters):
            raise ValueError("Corner rounds overlap. Reduce the radius.")
        cutters.append(cut)
    result=shape
    for cutter in cutters:
        before=result.Volume
        result=result.cut(cutter)
        if (result.isNull() or len(result.Solids)!=1 or not result.isValid()
                or abs(before-result.Volume-cutter.Volume)>max(TOL,cutter.Volume*1e-6)):
            raise ValueError("Corner round would invalidate the sheet; reduce the radius.")
    return result
