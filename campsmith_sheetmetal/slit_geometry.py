"""Preserve zero-width cuts independently from the closed nominal outline."""
import Part
from FreeCAD import Vector
TOL=1e-6

def points(edge):
    return edge.valueAt(edge.FirstParameter),edge.valueAt(edge.LastParameter)

def merge(intervals):
    out=[]
    for a,b in sorted(intervals):
        if b-a<=TOL:continue
        if out and a<=out[-1][1]+TOL:out[-1]=(out[-1][0],max(out[-1][1],b))
        else:out.append((a,b))
    return out

def subtract(intervals,covered):
    out=[]
    for a,b in merge(intervals):
        for c,d in merge(covered):
            if d<=a+TOL:continue
            if c>=b-TOL:break
            if c>a+TOL:out.append((a,min(c,b)))
            a=max(a,d)
            if a>=b-TOL:break
        if a<b-TOL:out.append((a,b))
    return out

def on_line(edge,origin,axis):
    if edge.Curve.TypeId!="Part::GeomLine":return None
    a,b=points(edge)
    if max((a-origin).cross(axis).Length,(b-origin).cross(axis).Length)>1e-5:return None
    return tuple(sorted(((a-origin).dot(axis),(b-origin).dot(axis))))

def interior_segments(flat,edge):
    # Intersect real material, excluding segments already on a cut boundary.
    a,b=points(edge)
    axis=(b-a).normalize();n=Vector(-axis.y,axis.x,0)
    for e in flat.common(edge).Edges:
        if e.Length<=TOL:continue
        x,y=points(e)
        mid=(x+y)*.5
        sample=min(.001,e.Length*.05)
        # OCC relief booleans can return a Compound containing planar
        # faces. Compound.isInside() does not classify 2D material reliably.
        # Test against the actual remaining material faces on both sides.
        if all(any(face.isInside(mid+n*(sample*side),1e-8,False) for face in flat.Faces)
               for side in (-1,1)):
            yield Part.makeLine(x,y)

def combine_lines(edges):
    groups=[]
    for e in edges:
        a,b=points(e)
        for origin,axis,intervals in groups:
            interval=on_line(e,origin,axis)
            if interval is not None:
                intervals.append(interval);break
        else:
            groups.append((a,(b-a).normalize(),[(0.,e.Length)]))
    return [Part.makeLine(origin+axis*a,origin+axis*b)
            for origin,axis,intervals in groups for a,b in merge(intervals)]

def seam_candidates(projected,bends):
    """Overlapping projected free boundaries on a bend axis are a cut,
    not a material joint. Ignore real bend intervals and existing outlines.
    This uses the actual geometry, not an assumed Gap/Extend property."""
    result=[]
    for bend in bends:
        a,b=points(bend.line);axis=(b-a).normalize()
        intervals=[interval for e in projected if (interval:=on_line(e,a,axis)) is not None]
        overlaps=[]
        for i,(lo,hi) in enumerate(intervals):
            for l,h in intervals[i+1:]:
                if min(hi,h)-max(lo,l)>TOL:overlaps.append((max(lo,l),min(hi,h)))
        occupied=[iv for other in bends if (iv:=on_line(other.line,a,axis)) is not None]
        for lo,hi in subtract(overlaps,occupied):
            result.append(Part.makeLine(a+axis*lo,a+axis*hi))
    return combine_lines(result)

def collapsed_seams(flat,projected,bends):
    return combine_lines([e for candidate in seam_candidates(projected,bends) for e in interior_segments(flat,candidate)])

def normalize_collapsed(projected,bends,make_face):
    # A closed wire containing two opposite, coincident slit edges can be
    # accepted by the kernel but classify one side as outside. Rebuild the
    # material outline without the doubly traversed sections; retain each
    # verified interior seam separately as a single manufacturing line.
    candidates=seam_candidates(projected,bends)
    if candidates:
        boundary=[]
        for e in projected:
            if e.Curve.TypeId!="Part::GeomLine" or e.Length<=TOL:
                boundary.append(e);continue
            a,b=points(e);axis=(b-a).normalize()
            covered=[iv for c in candidates if (iv:=on_line(c,a,axis)) is not None]
            if not covered:boundary.append(e);continue
            boundary.extend(Part.makeLine(a+axis*l,a+axis*h) for l,h in subtract([(0.,e.Length)],covered))
        try:
            flat=make_face(boundary)
            cuts=[e for c in candidates for e in interior_segments(flat,c)]
            if abs(sum(e.Length for e in cuts)-sum(c.Length for c in candidates))<1e-5:
                return flat,combine_lines(cuts)
        except (ValueError,RuntimeError,Part.OCCError):
            pass
    flat=make_face(projected)
    return flat,collapsed_seams(flat,projected,bends)

def split_bends(bends,cuts):
    from .engine import BendInfo
    out=[]
    for b in bends:
        a,z=points(b.line);u=(z-a).normalize()
        covered=[iv for edge in cuts if (iv:=on_line(edge,a,u)) is not None]
        remaining=subtract([(0.,b.line.Length)],covered)
        if covered and not remaining:
            raise ValueError("Bend Slits together must leave part of each bend connected.")
        for lo,hi in remaining:
            seg=BendInfo(Part.makeLine(a+u*lo,a+u*hi),b.angle,b.radius)
            seg.native_relief=getattr(b,"native_relief",False)
            out.append(seg)
    return out
