"""Constrained, native Sketcher hole patterns on selected guide geometry."""
from dataclasses import dataclass
from itertools import combinations
import math
import FreeCAD as App
import Part
import Sketcher

V = App.Vector
MAX_QUANTITY = 200
TOL = 1e-6


@dataclass(frozen=True)
class Guide:
    mode: str
    # (geometry index, start point number, end point number)
    edges: tuple = ()
    circle: int = -1


def _point(sketch, index, pos):
    return sketch.getPoint(index, pos)


def _same(p, q):
    return (p - q).Length <= TOL


def classify(sketch, indices):
    """Classify one line, one circle or four joined, simple straight edges."""
    ids = tuple(dict.fromkeys(indices))
    if not ids or any(i < 0 or i >= sketch.GeometryCount for i in ids):
        raise ValueError("Select internal sketch geometry, not external geometry.")
    geoms = [sketch.Geometry[i] for i in ids]
    if len(ids) == 1:
        if isinstance(geoms[0], Part.LineSegment) and geoms[0].length() > TOL:
            return Guide("linear", ((ids[0], 1, 2),))
        if isinstance(geoms[0], Part.Circle) and geoms[0].Radius > TOL:
            return Guide("circular", circle=ids[0])
    if len(ids) != 4 or not all(isinstance(g, Part.LineSegment) and g.length() > TOL for g in geoms):
        raise ValueError("Select one straight line, one full circle, or four sides of a closed quadrilateral.")
    edges = [(ids[0], 1, 2)]
    remaining = list(ids[1:])
    while remaining:
        i, _, end = edges[-1]
        p = _point(sketch, i, end)
        matches = [(j,a,b) for j in remaining for a,b in ((1,2),(2,1))
                   if _same(p, _point(sketch,j,a))]
        if len(matches) != 1:
            raise ValueError("The four selected sides must form one closed, unbranched quadrilateral.")
        j,a,b = matches[0]
        edges.append((j,a,b))
        remaining.remove(j)
    i, a, b = edges[-1]
    j, c, _ = edges[0]
    if not _same(_point(sketch,i,b),_point(sketch,j,c)):
        raise ValueError("The quadrilateral is not closed.")
    points = [_point(sketch,i,a) for i,a,_ in edges]
    if any(_same(p,q) for p,q in combinations(points,2)):
        raise ValueError("The quadrilateral must have four distinct corners.")
    # Reject degenerate straight angles and crossed sides, but allow concave
    # and rotated quadrilaterals (if the proposed holes do not overlap).
    for k in range(4):
        u = points[k] - points[k-1]
        v = points[(k+1)%4] - points[k]
        if abs(u.cross(v).z) <= TOL*u.Length*v.Length:
            raise ValueError("The quadrilateral must have four non-collinear corners.")
    try:
        face = Part.Face(Part.makePolygon(points+[points[0]]))
        if not face.isValid() or face.Area <= TOL:
            raise ValueError("Invalid face")
    except Exception as exc:
        raise ValueError("The quadrilateral must not intersect itself.") from exc
    return Guide("quadrilateral", tuple(edges))


def lengths(sketch, guide):
    return [(_point(sketch,i,b)-_point(sketch,i,a)).Length for i,a,b in guide.edges]


def equal_groups(values):
    groups = []
    for i, value in enumerate(values):
        for group in groups:
            if abs(value-values[group[0]]) <= max(TOL, abs(value)*1e-8):
                group.append(i)
                break
        else:
            groups.append([i])
    return groups


def allocate_segments(values, quantity):
    """Even total; equal-length sides get equal integer division counts."""
    if len(values) != 4 or any(v<=TOL for v in values):
        raise ValueError("Four positive side lengths are required.")
    if quantity < 4 or quantity > MAX_QUANTITY or quantity % 2:
        raise ValueError("Enter an even quantity of at least 4.")
    groups = equal_groups(values)
    if len(groups) == 1 and quantity % 4:
        raise ValueError("For four equal sides, enter a multiple of 4.")
    total = sum(values)
    ideal = [quantity*v/total for v in values]
    # Dynamic programming: preserve total and symmetry, minimize squared
    # deviation from the proportional allocation. Each side has >=1 segment.
    dp = {0: (0., ())}
    for group in groups:
        next_dp = {}
        size = len(group)
        for consumed,(score,counts) in dp.items():
            for count in range(1,(quantity-consumed)//size+1):
                new = consumed+size*count
                cost = score+sum((count-ideal[idx])**2 for idx in group)
                if new not in next_dp or cost < next_dp[new][0]-1e-12:
                    next_dp[new] = (cost,counts+(count,))
        dp = next_dp
    if quantity not in dp:
        raise ValueError("This quantity cannot preserve equal side divisions.")
    out = [0]*4
    for group, count in zip(groups,dp[quantity][1]):
        for idx in group:
            out[idx] = count
    return out


def _plan(sketch, guide, quantity, diameter, exclude_ends=False, start_angle=0.):
    if not isinstance(quantity,int) or isinstance(quantity,bool) or not 2 <= quantity <= MAX_QUANTITY:
        raise ValueError("Enter a quantity from 2 to %d." % MAX_QUANTITY)
    if not math.isfinite(diameter) or diameter <= TOL:
        raise ValueError("Hole diameter must be positive.")
    if not math.isfinite(start_angle):
        raise ValueError("Invalid start angle.")
    if guide.mode == "circular":
        g = sketch.Geometry[guide.circle]
        points = [g.Center+V(g.Radius*math.cos(start_angle+2*math.pi*j/quantity),
                             g.Radius*math.sin(start_angle+2*math.pi*j/quantity),0)
                  for j in range(quantity)]
        count = []
    else:
        count = ([quantity-1] if guide.mode=="linear" else
                 allocate_segments(lengths(sketch,guide),quantity))
        points = []
        for (i,a,b),n in zip(guide.edges,count):
            p,q = _point(sketch,i,a),_point(sketch,i,b)
            # A closed ring emits only the start corner of each side.
            js = range(n) if guide.mode=="quadrilateral" else (
                range(1,n) if exclude_ends else range(n+1))
            points.extend(p+(q-p)*(j/n) for j in js)
    if not points:
        raise ValueError("No holes remain. Increase quantity or include the ends.")
    if any((a-b).Length <= diameter+TOL for a,b in combinations(points,2)):
        raise ValueError("The proposed holes overlap or touch. Reduce diameter or quantity.")
    # Existing circular cut profiles at the same location are not silently duplicated.
    for i,g in enumerate(sketch.Geometry):
        if i == guide.circle or sketch.getConstruction(i) or not isinstance(g,Part.Circle):
            continue
        if any((p-g.Center).Length <= diameter/2+g.Radius+TOL for p in points):
            raise ValueError("A proposed hole overlaps an existing circle. Change the selection or exclude the ends.")
    return count, points


def _check_solver(sketch):
    if (sketch.solve() != 0 or sketch.ConflictingConstraints or sketch.RedundantConstraints
            or getattr(sketch,"PartiallyRedundantConstraints",[])):
        raise ValueError("Sketch constraints conflict or are redundant. Check the existing sketch.")


def _try_join(sketch, constraint):
    """Add a relation only if the current solver does not already imply it."""
    n=sketch.ConstraintCount
    try:
        sketch.addConstraint(constraint)
        _check_solver(sketch)
    except Exception:
        while sketch.ConstraintCount>n:
            sketch.delConstraint(sketch.ConstraintCount-1)
        _check_solver(sketch)


def create_hole_pattern(sketch, indices, quantity, diameter, exclude_ends=False, start_angle=0.):
    """Add only native geometry/constraints. Save original guide and its references.

    start_angle is radians. Return the new circle indices and their one diameter
    constraint. Use the original guide for overall length, inner construction
    segments for pitch. Quantity is a creation-time value, not a feature.
    """
    guide=classify(sketch,indices)
    _check_solver(sketch)
    counts, points=_plan(sketch,guide,quantity,diameter,exclude_ends,start_angle)
    doc=sketch.Document
    g0,c0=sketch.GeometryCount,sketch.ConstraintCount
    original_ids=[e[0] for e in guide.edges] if guide.edges else [guide.circle]
    original={i:sketch.getConstruction(i) for i in original_ids}
    pending=getattr(doc,"HasPendingTransaction",False)
    pending=bool(pending() if callable(pending) else pending)
    own=not pending
    if own:doc.openTransaction("CAMPSMITH Hole Pattern")
    try:
        for i in original_ids:
            if not original[i]:sketch.setConstruction(i,True)
        C=Sketcher.Constraint
        if guide.mode=="quadrilateral":
            # Native rectangles/polylines already carry corner coincidence.
            # Only add missing relations; never duplicate existing constraints.
            for e,f in zip(guide.edges,guide.edges[1:]+guide.edges[:1]):
                _try_join(sketch,C("Coincident",e[0],e[2],f[0],f[1]))
            for group in equal_groups(lengths(sketch,guide)):
                for other in group[1:]:
                    _try_join(sketch,C("Equal",guide.edges[group[0]][0],guide.edges[other][0]))
        construction=[]
        constraints=[]
        anchors=[]
        if guide.mode=="circular":
            circle=sketch.Geometry[guide.circle]
            for j,p in enumerate(points):
                g=g0+len(construction)
                construction.append(Part.LineSegment(circle.Center,p))
                constraints.extend([C("Coincident",guide.circle,3,g,1),
                                    C("PointOnObject",g,2,guide.circle)])
                if j:
                    constraints.append(C("Angle",g-1,g,2*math.pi/quantity))
                else:
                    angle=math.atan2(math.sin(start_angle),math.cos(start_angle))
                    constraints.append(C("Angle",g,angle))
                anchors.append((g,2))
        else:
            for (i,a,b),n in zip(guide.edges,counts):
                p,q=_point(sketch,i,a),_point(sketch,i,b)
                if n == 1:
                    nodes=[(i,a),(i,b)]
                else:
                    first=g0+len(construction)
                    for j in range(n):
                        g=first+j
                        construction.append(Part.LineSegment(p+(q-p)*(j/n),p+(q-p)*((j+1)/n)))
                        if j == 0:
                            constraints.append(C("Coincident",i,a,g,1))
                        else:
                            constraints.extend([C("Coincident",g-1,2,g,1),
                                                C("PointOnObject",g,1,i),
                                                C("Equal",first,g)])
                        if j == n-1:
                            constraints.append(C("Coincident",g,2,i,b))
                    # Keep original line so its external links and dimensions
                    # survive. Its coincident equal segments control pitch.
                    nodes=[(i,a)]+[(first+j,2) for j in range(n-1)]+[(i,b)]
                if guide.mode=="quadrilateral":
                    anchors.extend(nodes[:-1])
                elif exclude_ends:
                    anchors.extend(nodes[1:-1])
                else:
                    anchors.extend(nodes)
        if construction:
            sketch.addGeometry(construction,True)
        first=g0+len(construction)
        circles=[Part.Circle(p,V(0,0,1),diameter/2) for p in points]
        sketch.addGeometry(circles,False)
        for j,(anchor,pos) in enumerate(anchors):
            g=first+j
            constraints.append(C("Coincident",anchor,pos,g,3))
            if j:constraints.append(C("Equal",first,g))
        constraints.append(C("Diameter",first,diameter))
        before=sketch.ConstraintCount
        added=sketch.addConstraint(constraints)
        _check_solver(sketch)
        doc.recompute()
        if 'Invalid' in sketch.State:
            raise ValueError("The resulting sketch is invalid.")
        circle_ids=list(range(first,first+len(circles)))
        if any(not _same(sketch.Geometry[i].Center,p) or
               abs(sketch.Geometry[i].Radius-diameter/2)>TOL for i,p in zip(circle_ids,points)):
            raise ValueError("The solver moved the pattern away from the requested placement.")
        if own:doc.commitTransaction()
        return circle_ids,before+len(constraints)-1
    except Exception:
        if own:
            doc.abortTransaction()
        # An active Sketcher edit transaction belongs to the editor. Do not
        # abort that transaction or erase earlier edits on our failure.
        while sketch.ConstraintCount>c0:
            sketch.delConstraint(sketch.ConstraintCount-1)
        while sketch.GeometryCount>g0:
            sketch.delGeometry(sketch.GeometryCount-1)
        for i,status in original.items():
            if sketch.getConstruction(i)!=status:
                sketch.setConstruction(i,status)
        sketch.solve()
        doc.recompute()
        raise
