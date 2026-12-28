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

def _offset_corner(flat, center, directions, thickness):
    """Find the displaced reentrant perimeter corner at a bend intersection.

    Require two orthogonal bend rays, a sheet-thickness step opposite one
    of them, and two actual outward perimeter rays opposite the bend rays.
    An ordinary interior bend crossing is NOT a relief candidate.
    """
    if thickness is None or thickness<=TOL or len(directions)!=2:
        return None
    a,b=directions
    if abs(a.dot(b))>1e-6:
        return None
    matches=[]
    for d1,d2 in ((a,b),(b,a)):
        u,v=-d1,-d2
        q=center+u*thickness
        rays=_boundary_lines(flat,q)
        if len(rays)!=2:
            continue
        first=next((length for d,length in rays if d.dot(u)>1-1e-7),None)
        second=next((length for d,length in rays if d.dot(v)>1-1e-7),None)
        if first is None or second is None:
            continue
        probe=min(.01,thickness*.05)
        # Three material quadrants and one open quadrant at the actual
        # concave contour corner. The center must lie within the sheet.
        if (not flat.isInside(center,1e-7,False) or
            flat.isInside(q+(u+v)*probe,1e-7,False) or
            not all(flat.isInside(q+d*probe,1e-7,False) for d in
                    (u-v,-u+v,-u-v))):
            continue
        matches.append((q,u,v,first,second))
    return matches[0] if len(matches)==1 else None


def make_offset_gap_cutter(flat, center, radius, corner):
    """Square clearance: remove only the extended flap strip, D/2 deep."""
    q,u,v,_,l2=corner
    if radius>=l2-TOL:
        raise ValueError("Corner gap is too large for the extended flange.")
    points=[center,q,q+v*radius,center+v*radius,center]
    cutter=Part.Face(Part.makePolygon(points))
    if abs(flat.common(cutter).Area-cutter.Area)>max(.001,cutter.Area*1e-5):
        raise ValueError("Corner gap intersects another cut.")
    return cutter


def make_offset_relief_cutter(flat, center, radius, corner):
    """Central and ordinary blend R=D/2; extended-side blend R=D.

    If the extension is wider than D, maintain a straight tangent D/2
    from the bend line. Otherwise solve external circle-circle tangency.
    """
    q,u,v,l1,l2=corner
    d=(q-center).Length
    R=2*radius
    a1=center+u*(sqrt(3)*radius)
    f1=a1-v*radius
    t1=center+(f1-center)*.5
    if d>=R-TOL:
        t2=center+v*radius
        end_parallel=center+u*max(0.,d-R)+v*radius
        height=radius+R
        f2=end_parallel+v*R
    else:
        dx=d-R
        height=sqrt((radius+R)**2-dx**2)
        f2=center+u*dx+v*height
        t2=center+(f2-center)*(radius/(radius+R))
        end_parallel=t2
    a2=q+v*height
    if sqrt(3)*radius-d>l1-TOL or height>l2-TOL:
        raise ValueError("Relief diameter too large for extended flange corner.")
    s1=_minor_sign(f1,a1,t1)
    s2=_minor_sign(f2,end_parallel,a2)
    if s1!=s2:
        raise ValueError("Unsupported extended flange relief orientation.")
    edges=[_arc(f1,a1,t1,s1),_arc(center,t1,t2,-s1)]
    if (end_parallel-t2).Length>TOL:
        edges.append(Part.makeLine(t2,end_parallel))
    edges.append(_arc(f2,end_parallel,a2,s2))
    edges.extend(Part.makeLine(a,b) for a,b in ((a2,q),(q,a1)) if not _near(a,b))
    wire=Part.Wire(edges)
    if not wire.isClosed():
        raise ValueError("Extended flange relief cutter is open.")
    cutter=Part.Face(wire)
    if not cutter.isValid() or cutter.Area<TOL:
        raise ValueError("Invalid extended flange relief.")
    if abs(flat.common(cutter).Area-cutter.Area)>max(.001,cutter.Area*1e-5):
        raise ValueError("Extended flange relief intersects another cut or leaves the plate; reduce diameter.")
    return cutter


def clip_bend_lines(flat,bends):
    from .engine import BendInfo
    clipped=[]
    for b in bends:
        for e in flat.common(b.line).Edges:
            if e.Length>TOL:
                segment=BendInfo(e,b.angle,b.radius)
                segment.native_relief=getattr(b,'native_relief',False)
                clipped.append(segment)
    return clipped

def add_reliefs(flat,bends,diameter,thickness=None,apply_relief=True):
    if diameter<=0:raise ValueError("Corner relief diameter must be positive.")
    clipped=clip_bend_lines(flat,bends)
    endpoints=[]
    for bend in clipped:
        a=_xy(bend.line.valueAt(bend.line.FirstParameter))
        b=_xy(bend.line.valueAt(bend.line.LastParameter))
        if (b-a).Length<=TOL:
            continue
        for p,q in ((a,b),(b,a)):
            record=next((item for item in endpoints if _near(p,item[0],.001)),None)
            if record is None:
                record=(p,[],[])
                endpoints.append(record)
            direction=_unit(q-p)
            if not any(direction.dot(old)>1-1e-7 for old in record[1]):
                record[1].append(direction)
            record[2].append(getattr(bend,"native_relief",False))
    cutters=[]
    count=0
    for center,directions,excluded in endpoints:
        use_arcs=bool(apply_relief and not any(excluded))
        if _near_outline(flat,center):
            if use_arcs:
                cutters.append(make_relief_cutter(flat,center,diameter/2)[0])
                count+=1
        else:
            corner=_offset_corner(flat,center,directions,thickness)
            if corner is not None:
                if use_arcs:
                    cutters.append(make_offset_relief_cutter(flat,center,diameter/2,corner))
                    count+=1
                else:
                    cutters.append(make_offset_gap_cutter(flat,center,diameter/2,corner))
    current=flat
    for c in cutters:
        if abs(current.common(c).Area-c.Area)>max(.001,c.Area*1e-5):
            raise ValueError("Reliefs overlap. Reduce the relief diameter.")
        current=current.cut(c)
        if not current.isValid() or not current.Faces or current.Area<=0:
            raise ValueError("Relief removed or invalidated the sheet.")
    return current,clip_bend_lines(current,bends),count
