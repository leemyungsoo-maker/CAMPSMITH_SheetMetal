"""Exact orthographic HLR in the selected unfold reference frame.

The drawing is third-angle arranged about the flat pattern. Only sharp
edges and apparent contours are kept; tangent, seam and iso edges are
excluded. A visible edge always takes priority over coincident hidden
linework. Non-line/circle projections are approximated to 0.02 mm.
"""
import math
import FreeCAD as App
import Part
from FreeCAD import Vector as V
from .projection import _edge_geometry

TOL=1e-6
DEFLECTION=.02
TAU=2*math.pi

def _xy(p):
    return V(p.x,p.y,0.)

def _merge(intervals,tol=TOL):
    out=[]
    for a,b in sorted(intervals):
        if b-a<=tol: continue
        if out and a<=out[-1][1]+tol:
            out[-1]=(out[-1][0],max(b,out[-1][1]))
        else:
            out.append((a,b))
    return out

def _subtract(intervals,covered,tol=TOL):
    out=[]
    for a,b in _merge(intervals,tol):
        for c,d in covered:
            if d<=a+tol: continue
            if c>=b-tol: break
            if c>a+tol: out.append((a,min(c,b)))
            a=max(a,d)
            if a>=b-tol: break
        if a<b-tol: out.append((a,b))
    return out

def _line_group(groups,a,b,hidden):
    a,b=_xy(a),_xy(b)
    delta=b-a
    if delta.Length<=TOL: return
    u=delta.normalize()
    if u.x < -TOL or (abs(u.x)<=TOL and u.y<0):u=-u
    # Round only the grouping key, not the original coordinates.
    n=V(-u.y,u.x,0)
    offset=n.dot(a)
    key=('L',round(u.x,7),round(u.y,7),round(offset,5))
    if key not in groups:groups[key]=((u,n,offset),[],[])
    base,vis,hid=groups[key]
    direction=base[0]
    (hid if hidden else vis).append(tuple(sorted((direction.dot(a),direction.dot(b)))))

def _angle(p,c):
    return math.atan2(p.y-c.y,p.x-c.x)%TAU

def _circle_group(groups,e,hidden):
    c=_xy(e.Curve.Center); r=e.Curve.Radius
    if r<=TOL:return
    key=('C',round(c.x,5),round(c.y,5),round(r,5))
    if key not in groups:groups[key]=((c,r),[],[])
    _,vis,hid=groups[key]; dest=hid if hidden else vis
    if abs(e.Length-TAU*r)<=TOL:
        dest.append((0.,TAU));return
    a=_angle(e.valueAt(e.FirstParameter),c)
    b=_angle(e.valueAt(e.LastParameter),c)
    m=_angle(e.valueAt((e.FirstParameter+e.LastParameter)/2),c)
    if (m-a)%TAU>(b-a)%TAU+1e-8: a,b=b,a
    sweep=(b-a)%TAU
    if sweep*r<=TOL:return
    end=a+sweep
    dest.append((a,min(end,TAU)))
    if end>TAU:dest.append((0.,end-TAU))

def _collect(groups,edges,hidden):
    for e in edges:
        if e.Length<=TOL:continue
        kind=e.Curve.TypeId
        if kind=='Part::GeomLine':
            _line_group(groups,e.valueAt(e.FirstParameter),e.valueAt(e.LastParameter),hidden)
        elif kind=='Part::GeomCircle':
            _circle_group(groups,e,hidden)
        else:
            # OCC sometimes returns a projected circular edge viewed on edge
            # as a collinear BSpline; these segments are merged below.
            points=e.discretize(Deflection=DEFLECTION)
            for a,b in zip(points,points[1:]):_line_group(groups,a,b,hidden)

def clean_edges(visible,hidden):
    groups={}
    _collect(groups,visible,False)
    _collect(groups,hidden,True)
    result=([],[])
    for key,(data,vis,hid) in groups.items():
        tol=TOL if key[0]=='L' else TOL/data[1]
        covered=_merge(vis,tol)
        for items,dst in ((covered,result[0]),(_subtract(hid,covered,tol),result[1])):
            if key[0]=='L':
                u,n,offset=data
                for a,b in items:
                    dst.append(Part.makeLine(u*a+n*offset,u*b+n*offset))
            else:
                c,r=data
                if len(items)>1 and items[0][0]<tol and items[-1][1]>TAU-tol:
                    items=items[1:-1]+[(items[-1][0],TAU+items[0][1])]
                for a,b in items:
                    if b-a>=TAU-tol:
                        dst.append(Part.Circle(c,V(0,0,1),r).toShape())
                    else:
                        def p(t):return c+V(r*math.cos(t),r*math.sin(t),0)
                        dst.append(Part.Arc(p(a),p((a+b)/2),p(b)).toShape())
    return result

def _tangent_edges(shape, retain=()):
    """Detect G1 even on imported/generated BReps missing OCC regularity tags."""
    smooth=[]
    for i,e in enumerate(shape.Edges):
        if i in retain:continue
        faces=shape.ancestorsOfType(e,Part.Face)
        if len(faces)!=2 or e.Length<=TOL:continue
        try:
            def normals_at(fraction):
                p=e.valueAt(e.FirstParameter+(e.LastParameter-e.FirstParameter)*fraction)
                return [f.normalAt(*f.Surface.parameter(p)).normalize() for f in faces]
            normals=[normals_at(t) for t in (.2,.5,.8)]
            # An edge-on tangent seam may be the actual projected silhouette
            # (e.g. the bottom of an R0 bend seen from its side). Preserve
            # that contour, not a seam on a face looking toward the viewer.
            if (all(a.dot(b)>1.-1e-7 for a,b in normals)
                    and not all(abs(a.z)<1e-6 and abs(b.z)<1e-6 for a,b in normals)):
                smooth.append((e,e.BoundBox))
        except Exception:
            continue
    return smooth


def _on_tangent(e,tangents):
    b=e.BoundBox
    tol=1e-5
    for original,box in tangents:
        if (b.XMin<box.XMin-tol or b.XMax>box.XMax+tol or
            b.YMin<box.YMin-tol or b.YMax>box.YMax+tol or
            b.ZMin<box.ZMin-tol or b.ZMax>box.ZMax+tol):continue
        if all(original.distToShape(Part.Vertex(e.valueAt(e.FirstParameter+
                  (e.LastParameter-e.FirstParameter)*t)))[0]<=tol
               for t in (0.,.25,.5,.75,1.)):
            return True
    return False


def _project_sharp_edges(edges):
    """Project lines and circles on/end-on exactly; use HLR for other curves."""
    import TechDraw
    projected=[]; other=[]
    for e in edges:
        first,last=e.FirstParameter,e.LastParameter
        curve=e.Curve
        if curve.TypeId=='Part::GeomLine':
            a,b=_xy(e.valueAt(first)),_xy(e.valueAt(last))
            if (b-a).Length>TOL:projected.append(Part.makeLine(a,b))
        elif curve.TypeId=='Part::GeomCircle' and abs(curve.Axis.z)>1.-1e-9:
            projected.append(e.translated(V(0,0,-curve.Center.z)))
        elif curve.TypeId=='Part::GeomCircle' and abs(curve.Axis.z)<1e-9:
            # An edge-on arc collapses to a finite line. Include the exact
            # extrema; OCC's projected BSpline can miss a circular extremum.
            u=curve.Axis.cross(V(0,0,1)).normalize()
            phase=math.atan2(u.dot(curve.YAxis),u.dot(curve.XAxis))
            params=[first,last]
            for t in (phase,phase+math.pi):
                t+=TAU*math.ceil((first-t)/TAU)
                if first<=t<=last:params.append(t)
            points=sorted((_xy(e.valueAt(t)) for t in params),key=lambda p:u.dot(p))
            if (points[-1]-points[0]).Length>TOL:
                projected.append(Part.makeLine(points[0],points[-1]))
        else:
            other.append(e)
    if other:
        parts=TechDraw.projectEx(Part.Compound(other),V(0,0,1))
        if len(parts)!=10:raise ValueError('Unsupported TechDraw projection API.')
        projected.extend(e for p in parts[:5] for e in p.Edges)
    return projected


def project_hlr(shape,thickness=None):
    # Get the original 3D segments of each sharp HLR category before
    # projection. Generated R0 bends can be geometrically tangent but lack
    # OCC continuity flags. Dropping their 2D lines alone would also drop
    # real sharp edges behind them at the same projected position.
    algo=Part.HLRBRep.Algo()
    algo.add(shape)
    algo.setProjector(V(),V(0,0,1),V(1,0,0))
    algo.update()
    algo.hide()
    hlr=Part.HLRBRep.HLRToShape(algo)
    contacts={}
    coplanar={}
    if thickness is not None:
        from .engine import flange_corner_contacts,coplanar_flange_contacts
        contacts=flange_corner_contacts(shape,thickness)
        coplanar=coplanar_flange_contacts(shape,thickness)
    seam_edges=[shape.Edges[i] for i in set(contacts)|set(coplanar)]
    # Include the thickness-wide seam across the top edge of the two
    # contacting panels, when it survives as a coplanar BRep edge.
    for i,edge in enumerate(shape.Edges):
        if i in contacts or edge.Curve.TypeId!='Part::GeomLine' or thickness is None:
            continue
        if abs(edge.Length-thickness)>1e-5:continue
        adjacent=shape.ancestorsOfType(edge,Part.Face)
        if len(adjacent)!=2 or any(f.Surface.TypeId!='Part::GeomPlane' for f in adjacent):
            continue
        if adjacent[0].normalAt(0,0).normalize().dot(adjacent[1].normalAt(0,0).normalize())<1-1e-7:
            continue
        for j,(wall,_,_) in contacts.items():
            seam=shape.Edges[j]
            n=shape.Faces[wall].normalAt(0,0).normalize()
            if abs(edge.Curve.Direction.normalize().dot(n))<1-1e-7:continue
            if any((a.Point-b.Point).Length<=1e-5 for a in edge.Vertexes for b in seam.Vertexes):
                seam_edges.append(edge)
                break
    retain={i for i,e in enumerate(shape.Edges) if any(e.isSame(s) for s in seam_edges)}
    tangents=_tangent_edges(shape,retain)
    seam_boxes=[(e,e.BoundBox) for e in seam_edges]
    def sharp(visible):
        # HLRBRep_Sharp = 5; extract in 3D to preserve occlusion category.
        edges=hlr.compoundOfEdges(5,visible,True).Edges
        kept=[e for e in edges if e.Length>TOL and not _on_tangent(e,tangents)]
        # Some BReps flag coplanar contact seams as regularity edges rather
        # than sharp. Include only verified contact seams of those categories.
        for category in (2,3):
            if seam_boxes:
                kept.extend(e for e in hlr.compoundOfEdges(category,visible,True).Edges
                            if e.Length>TOL and _on_tangent(e,seam_boxes))
        # Project retained edges alone so a hidden edge stays hidden even
        # when its tangent foreground counterpart has been removed.
        return _project_sharp_edges(kept)
    visible=sharp(True)+list(hlr.outLineVCompound().Edges)
    hidden=sharp(False)+list(hlr.outLineHCompound().Edges)
    visible,hidden=clean_edges(visible,hidden)
    if not visible:raise ValueError('Folded view has no visible outline.')
    return visible,hidden

def folded_view_geometry(shape,flat,frame,spacing,thickness=None,directions=None):
    if not math.isfinite(spacing) or spacing<=0:
        raise ValueError('View spacing must be positive.')
    aligned=shape.transformed(frame,True)
    flat_box=flat.BoundBox
    # Rotations turn view normal into +Z without changing scale or the
    # common coordinate along the projection alignment axis.
    specs=[('Top',V(1,0,0),90),('Bottom',V(1,0,0),-90),
           ('Left',V(0,1,0),90),('Right',V(0,1,0),-90)]
    out_v=[];out_h=[]
    for name,axis,angle in specs:
        if directions is not None and name not in directions:continue
        rotate=App.Placement(V(),App.Rotation(axis,angle)).toMatrix()
        visible,hidden=project_hlr(aligned.transformed(rotate,True),thickness)
        boxes=[e.BoundBox for e in visible+hidden]
        xmin=min(b.XMin for b in boxes); xmax=max(b.XMax for b in boxes)
        ymin=min(b.YMin for b in boxes); ymax=max(b.YMax for b in boxes)
        if name=='Top':shift=V(0,flat_box.YMax+spacing-ymin,0)
        elif name=='Bottom':shift=V(0,flat_box.YMin-spacing-ymax,0)
        elif name=='Left':shift=V(flat_box.XMin-spacing-xmax,0,0)
        else:shift=V(flat_box.XMax+spacing-xmin,0,0)
        out_v.extend(_edge_geometry(e.translated(shift)) for e in visible)
        out_h.extend(_edge_geometry(e.translated(shift)) for e in hidden)
    return out_v,out_h
