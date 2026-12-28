"""Three-tangent-arc corner or bend-end reliefs. Coordinates are mm."""
from math import atan2, cos, sin, pi, sqrt
import FreeCAD
import Part
from FreeCAD import Vector

TOL=1e-5

def _xy(p): return Vector(p.x,p.y,0)
def _cross(a,b): return a.x*b.y-a.y*b.x
def _unit(a): return a.normalize()
def _near(a,b,tol=TOL):return (a-b).Length<=tol

def _arc(center,start,end,sign):
    da=start-center; db=end-center
    a=atan2(da.y,da.x); b=atan2(db.y,db.x)
    sweep=(b-a)%(2*pi) if sign>0 else -((a-b)%(2*pi))
    if abs(sweep)<1e-9: raise ValueError("Degenerate relief arc.")
    m=a+sweep/2
    mid=center+Vector(cos(m),sin(m),0)*da.Length
    return Part.Arc(start,mid,end).toShape()

def _minor_sign(c,a,b):
    angle=atan2(_cross(a-c,b-c),(a-c).dot(b-c))
    if abs(angle)<1e-9: raise ValueError("Degenerate relief fillet.")
    return 1 if angle>0 else -1

def _boundary_lines(flat,p):
    hits=[]
    for f in flat.Faces:
        for e in f.OuterWire.Edges:
            if e.Curve.TypeId!="Part::GeomLine": continue
            a=_xy(e.valueAt(e.FirstParameter)); b=_xy(e.valueAt(e.LastParameter))
            d=b-a
            if d.Length<TOL:continue
            u=d.dot(p-a)/d.dot(d)
            if -TOL<=u<=1+TOL and (a+d*min(1,max(0,u))-p).Length < .001:
                for q in (a,b):
                    vec=q-p
                    if vec.Length>TOL:
                        length=vec.Length; direction=_unit(vec)
                        if not any(direction.dot(old[0])>1-1e-8 for old in hits):
                            hits.append((direction,length))
    return hits

def _near_outline(flat,p):
    return any(f.OuterWire.distToShape(Part.Vertex(p))[0]<.001 for f in flat.Faces)

def make_relief_cutter(flat, center, radius):
    """Circle centered on bend endpoint, blended to two boundary rays, R=radius."""
    center=_xy(center)
    rays=_boundary_lines(flat,center)
    if len(rays)!=2:
        raise ValueError("Relief requires two straight boundary rays near a bend end/corner.")
    setback=sqrt(3)*radius
    points=[]
    for d,length in rays:
        if length<setback+TOL:
            raise ValueError("Relief diameter too large for adjacent straight segment.")
        A=center+d*setback
        n=Vector(-d.y,d.x,0)
        probe=min(radius*.05,.01)
        inside=flat.isInside(A+n*probe,1e-7,False)
        other=flat.isInside(A-n*probe,1e-7,False)
        if inside==other:raise ValueError("Cannot determine material side at relief.")
        if not inside:n=-n
        F=A+n*radius
        T=center+(F-center)*.5
        points.append((A,F,T))
    A1,F1,T1=points[0]; A2,F2,T2=points[1]
    s1=_minor_sign(F1,A1,T1);s2=_minor_sign(F2,T2,A2)
    if s1!=s2:raise ValueError("Unsupported acute/convex corner relief geometry.")
    # Opposite curvature: external tangency. Three equal radius arcs.
    arcs=[_arc(F1,A1,T1,s1),_arc(center,T1,T2,-s1),_arc(F2,T2,A2,s2)]
    wire=Part.Wire(arcs+[Part.makeLine(A2,center),Part.makeLine(center,A1)])
    if not wire.isClosed():raise ValueError("Relief cutter is open.")
    cutter=Part.Face(wire)
    if not cutter.isValid() or cutter.Area<TOL:raise ValueError("Invalid relief cutter.")
    if abs(flat.common(cutter).Area-cutter.Area)>max(.001,cutter.Area*1e-5):
        raise ValueError("Relief would intersect another cut or leave the plate; reduce diameter.")
    return cutter,arcs

def clip_bend_lines(flat,bends):
    from .engine import BendInfo
    clipped=[]
    for b in bends:
        for e in flat.common(b.line).Edges:
            if e.Length>TOL:
                clipped.append(BendInfo(e,b.angle,b.radius))
    return clipped

def add_reliefs(flat,bends,diameter):
    if diameter<=0:raise ValueError("Corner relief diameter must be positive.")
    clipped=clip_bend_lines(flat,bends)
    candidates=[]
    for bend in clipped:
        for p in (bend.line.valueAt(bend.line.FirstParameter),bend.line.valueAt(bend.line.LastParameter)):
            p=_xy(p)
            if _near_outline(flat,p) and not any(_near(p,q,.001) for q in candidates):
                candidates.append(p)
    cutters=[make_relief_cutter(flat,c,diameter/2)[0] for c in candidates]
    current=flat
    for c in cutters:
        if abs(current.common(c).Area-c.Area)>max(.001,c.Area*1e-5):
            raise ValueError("Reliefs overlap. Reduce the relief diameter.")
        current=current.cut(c)
        if not current.isValid() or not current.Faces or current.Area<=0:
            raise ValueError("Relief removed or invalidated the sheet.")
    return current,clip_bend_lines(current,bends),len(candidates)
