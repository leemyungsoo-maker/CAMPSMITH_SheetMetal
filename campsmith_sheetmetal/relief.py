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

def _material_normal(flat, point, direction, radius):
    normal=Vector(-direction.y,direction.x,0)
    probe=min(radius*.05,.01)
    plus=flat.isInside(point+normal*probe,1e-7,False)
    minus=flat.isInside(point-normal*probe,1e-7,False)
    if plus==minus:raise ValueError("Cannot determine material side at connected relief.")
    return normal if plus else -normal


def _connected_relief_groups(flat,centers,radius):
    """Only combine nearby relief endpoints joined by a real straight
    perimeter segment. Never join points across a hole or free-space gap.
    """
    graph={i:[] for i in range(len(centers))}
    limit=2*sqrt(3)*radius
    for i,a in enumerate(centers):
        for j in range(i+1,len(centers)):
            b=centers[j];v=b-a;distance=v.Length
            if distance<=TOL or distance>=limit+TOL:continue
            direction=v/distance
            # Do not create a chord over an intervening relief center.
            if any(k not in (i,j) and TOL<(c-a).dot(direction)<distance-TOL
                   and (c-a-direction*(c-a).dot(direction)).Length<TOL
                   for k,c in enumerate(centers)):
                continue
            # Both centers must see the complete intervening straight ray.
            if not any(d.dot(direction)>1-1e-7 and length>=distance-TOL
                       for d,length in _boundary_lines(flat,a)):continue
            if not any(d.dot(-direction)>1-1e-7 and length>=distance-TOL
                       for d,length in _boundary_lines(flat,b)):continue
            graph[i].append(j);graph[j].append(i)
    visited=set()
    groups=[]
    for i in graph:
        if i in visited or not graph[i]:continue
        component=set();stack=[i]
        while stack:
            k=stack.pop()
            if k in component:continue
            component.add(k);stack.extend(graph[k])
        ends=[k for k in component if len(graph[k])==1]
        if len(ends)!=2 or any(len(graph[k])>2 for k in component):
            raise ValueError("Connected reliefs form an unsupported closed or branching chain.")
        ordered=[ends[0]]
        while len(ordered)<len(component):
            ordered.append(next(k for k in graph[ordered[-1]] if k not in ordered))
        visited.update(component)
        groups.append(ordered)
    return groups


def _connected_relief_cutter(flat,centers,radius):
    """Join overlapping ordinary bend-end reliefs with an exact tangent
    radius-R slot along their shared boundary. Keep R=D/2 and the bend
    centers; do not silently reduce the requested diameter or change gaps.
    """
    directions=[_unit(b-a) for a,b in zip(centers,centers[1:])]
    normals=[_material_normal(flat,(a+b)*.5,d,radius)
             for a,b,d in zip(centers,centers[1:],directions)]
    sign=1 if _cross(directions[0],normals[0])<0 else -1
    if any(sign*_cross(d,n)>-1+1e-7 for d,n in zip(directions,normals)):
        raise ValueError("Connected relief changes material side.")
    for i in range(1,len(centers)-1):
        # This radius-preserving join is for straight and concave
        # perimeter chains. A convex turn requires a different cutter.
        if sign*_cross(directions[i-1],directions[i])<-TOL:
            raise ValueError("Connected relief crosses a convex sheet corner.")
    def blend(center,toward):
        rays=_boundary_lines(flat,center)
        other=[(d,l) for d,l in rays if d.dot(toward)<1-1e-7]
        if len(rays)!=2 or len(other)!=1:
            raise ValueError("Connected relief has no unique outside boundary ray.")
        d,l=other[0]
        setback=sqrt(3)*radius
        if l<setback+TOL:raise ValueError("Relief diameter too large for adjacent straight segment.")
        a=center+d*setback
        n=_material_normal(flat,a,d,radius)
        f=a+n*radius
        t=(f+center)*.5
        return a,f,t
    a1,f1,t1=blend(centers[0],directions[0])
    a2,f2,t2=blend(centers[-1],-directions[-1])
    edges=[]
    def arc(center,a,b,orientation):
        if not _near(a,b):
            edges.append(_arc(center,a,b,orientation))
    def line(a,b):
        if not _near(a,b):edges.append(Part.makeLine(a,b))
    arc(f1,a1,t1,-sign)
    arc(centers[0],t1,centers[0]+normals[0]*radius,sign)
    for i,(a,b,n) in enumerate(zip(centers,centers[1:],normals)):
        end=b+n*radius
        line(a+n*radius,end)
        if i+1<len(normals):
            arc(b,end,b+normals[i+1]*radius,sign)
    arc(centers[-1],centers[-1]+normals[-1]*radius,t2,sign)
    arc(f2,t2,a2,-sign)
    boundary=[a2]+list(reversed(centers))+[a1]
    for a,b in zip(boundary,boundary[1:]):line(a,b)
    wire=Part.Wire(edges)
    if not wire.isClosed():raise ValueError("Connected relief cutter is open.")
    cutter=Part.Face(wire)
    if not cutter.isValid() or cutter.Area<=TOL:
        raise ValueError("Invalid connected relief cutter.")
    if abs(flat.common(cutter).Area-cutter.Area)>max(.001,cutter.Area*1e-5):
        raise ValueError("Connected relief leaves the plate or intersects an existing cut.")
    return cutter


def _stepped_relief_corner(flat,p,pdirs,q,qdirs,thickness):
    """Recognize the thickness-wide two-end step in a covered flange corner.

    In local coordinates: P=(0,0), Q=(t,0), shoulder=(t,t).
    The first bend extends along -u from P, the second along -w from Q;
    the outside contour runs up from both P and Q. Merely having nearby
    endpoints, or a single concave corner, is intentionally insufficient.
    """
    if thickness is None or thickness<=TOL or len(pdirs)!=1 or len(qdirs)!=1:
        return None
    distance=(q-p).Length
    if abs(distance-thickness)>1e-3:return None
    u=(q-p)/distance
    if pdirs[0].dot(-u)<1-1e-7:return None
    w=-qdirs[0]
    if abs(u.dot(w))>1e-7:return None
    def ray_length(point,direction):
        rays=_boundary_lines(flat,point)
        if len(rays)!=2:return None
        return next((length for d,length in rays if d.dot(direction)>1-1e-7),None)
    lp=ray_length(p,w)
    pq=ray_length(p,u)
    qp=ray_length(q,-u)
    lq=ray_length(q,w)
    if any(length is None for length in (lp,pq,qp,lq)):return None
    if abs(pq-distance)>1e-3 or abs(qp-distance)>1e-3 or abs(lq-thickness)>1e-3:
        return None
    shoulder=q+w*lq
    out=ray_length(shoulder,u)
    back=ray_length(shoulder,-w)
    if out is None or back is None or abs(back-lq)>1e-3:return None
    # Verify which side of the step is actually material, not just the
    # directions of three straight edges.
    probe=min(.01,thickness*.05)
    if any(not flat.isInside(point+inside*probe,1e-7,False)
           or flat.isInside(point-inside*probe,1e-7,False)
           for point,inside in ((p+w*lp*.5,-u),((p+q)*.5,-w),
                                (q+w*lq*.5,u),(shoulder+u*out*.5,-w))):
        return None
    return u,w,shoulder,lp,out


def _stepped_relief_cutter(flat,p,q,radius,corner):
    """Three equal-radius tangent arcs and a straight D/2 clearance.

    Keep the bend endpoints fixed. Instead of blending the right arc
    back to the old vertical boundary (a short hook), continue its tangent
    up to the next shoulder, displaced by D/2 from the second bend line.
    The remaining flange length and the OFF outline are not changed.
    """
    u,w,shoulder,lp,out=corner
    setback=sqrt(3)*radius
    if setback>=lp-TOL or radius>=out-TOL:
        raise ValueError("Relief diameter too large for stepped flange corner.")
    a=p+w*setback
    f=a-u*radius
    tangent=(p+f)*.5
    bottom_p=p-w*radius
    bottom_q=q-w*radius
    right_q=q+u*radius
    right_shoulder=shoulder+u*radius
    sign=1 if _cross(u,w)>0 else -1
    edges=[_arc(f,a,tangent,-sign),_arc(p,tangent,bottom_p,sign),
           Part.makeLine(bottom_p,bottom_q),_arc(q,bottom_q,right_q,sign),
           Part.makeLine(right_q,right_shoulder),Part.makeLine(right_shoulder,shoulder),
           Part.makeLine(shoulder,q),Part.makeLine(q,p),Part.makeLine(p,a)]
    wire=Part.Wire(edges)
    if not wire.isClosed():raise ValueError("Stepped corner relief cutter is open.")
    cutter=Part.Face(wire)
    if not cutter.isValid() or cutter.Area<=TOL:
        raise ValueError("Invalid stepped corner relief cutter.")
    if abs(flat.common(cutter).Area-cutter.Area)>max(.001,cutter.Area*1e-5):
        raise ValueError("Stepped corner relief intersects another cut or leaves the plate; reduce diameter.")
    return cutter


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
    grouped=set()
    if apply_relief:
        eligible=[(i,p) for i,(p,_,excluded) in enumerate(endpoints)
                  if not any(excluded) and _near_outline(flat,p)]
        # Recognize the covered, stepped corner before the ordinary close
        # endpoint grouping: its right-hand side must remain a full D/2
        # straight clearance, not turn back into a small relief hook.
        pairs=[]
        for i,p in eligible:
            for j,q in eligible:
                if i==j:continue
                corner=_stepped_relief_corner(flat,p,endpoints[i][1],q,endpoints[j][1],thickness)
                if corner is not None:pairs.append((i,j,corner))
        for i,j,corner in pairs:
            if i in grouped or j in grouped:continue
            if sum(i in (a,b) or j in (a,b) for a,b,_ in pairs)!=1:
                continue  # ambiguous chain: retain ordinary calculation
            p,q=endpoints[i][0],endpoints[j][0]
            cutter=_stepped_relief_cutter(flat,p,q,diameter/2,corner)
            if any(k not in (i,j) and cutter.distToShape(Part.Vertex(point))[0]<TOL
                   for k,(point,_,_) in enumerate(endpoints)):
                continue  # do not consume another bend (including native relief)
            cutters.append(cutter)
            grouped.update((i,j))
            count+=2
        eligible=[(i,p) for i,p in eligible if i not in grouped]
        centers=[p for _,p in eligible]
        for group in _connected_relief_groups(flat,centers,diameter/2):
            cutters.append(_connected_relief_cutter(flat,[centers[i] for i in group],diameter/2))
            grouped.update(eligible[i][0] for i in group)
            count+=len(group)
    for i,(center,directions,excluded) in enumerate(endpoints):
        if i in grouped:continue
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
