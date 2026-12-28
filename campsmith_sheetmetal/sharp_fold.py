"""Zero-inner-radius, straight-line sheet folding.

The selected sheet plane and sketch line define the inner virtual hinge.
Split the actual solid at that line, rotate one side about the inner hinge,
then fill the exposed exterior corner with radius=thickness sectors.
This is nominal CAD geometry, not a material forming simulation.
"""
import math
import FreeCAD as App
import Part
from FreeCAD import Vector as V, Placement, Rotation
from .engine import EstimateThickness

TOL = 1e-6


def _rectangle(xmin, xmax, zmin, zmax):
    p = [V(xmin, 0, zmin), V(xmax, 0, zmin), V(xmax, 0, zmax),
         V(xmin, 0, zmax), V(xmin, 0, zmin)]
    return Part.Face(Part.makePolygon(p))


def _box(xmin, xmax, ymin, ymax, zmin, zmax):
    return Part.makeBox(xmax-xmin, ymax-ymin, zmax-zmin, V(xmin,ymin,zmin))


def _one_solid(s, which):
    if len(s.Solids) != 1 or not s.isValid() or s.Volume <= TOL:
        raise ValueError(which + " must be one connected, valid solid. "
                         "Move or extend the bend line across the sheet.")
    return s.Solids[0]


def _section_faces(shape, x_min, x_max, z_min, z_max, thickness):
    """Only uniform full-thickness rectangular material spans are unfolded.

    A through cutout can separate the section into several rectangular spans;
    ends must be known exactly, not extrapolated across missing material.
    """
    cut = shape.common(_rectangle(x_min,x_max,z_min,z_max))
    eps = max(1e-5, thickness*1e-5)
    spans = []
    for f in cut.Faces:
        b = f.BoundBox
        w = b.XLength
        if w < eps:
            continue
        if (f.Surface.TypeId != "Part::GeomPlane" or b.YLength > eps
                or abs(b.ZMin+thickness) > eps or abs(b.ZMax) > eps
                or abs(f.Area - w*thickness) > max(eps, w*thickness*1e-6)):
            raise ValueError("The fold crosses non-uniform thickness, a sloped cut, "
                             "or an existing bend. Use a straight uniform sheet region.")
        spans.append((b.XMin, b.XMax))
    if not spans:
        raise ValueError("The bend line must cross material through the selected face.")
    # Adjacent coplanar faces may be split by modeling seams. Merge only
    # touching spans; preserve actual gaps/cutouts.
    merged = []
    for a,b in sorted(spans):
        if merged and a <= merged[-1][1]+eps:
            merged[-1] = (merged[-1][0], max(merged[-1][1],b))
        else:
            merged.append((a,b))
    return merged


def fold_shape(shape, face_index, line, angle=90., flip_direction=False,
               flip_side=False, unbend=False):
    """Return a valid solid, retaining the source shape coordinate frame.

    face_index is one-based; line is a single Part straight edge in the same
    coordinate frame. For positive rotation, fold toward the selected face;
    reverse rotation folds away and uses the opposite inner hinge.
    """
    original = _one_solid(shape, "Input sheet")
    if not 1 <= face_index <= len(shape.Faces):
        raise ValueError("Select a planar sheet face.")
    face = shape.Faces[face_index-1]
    if face.Surface.TypeId != "Part::GeomPlane":
        raise ValueError("The selected face must be planar.")
    if line.Curve.TypeId != "Part::GeomLine" or line.Length <= TOL:
        raise ValueError("The bend sketch must contain one straight line.")
    a = line.valueAt(line.FirstParameter)
    b = line.valueAt(line.LastParameter)
    n = face.normalAt(0,0).normalize()
    p = face.CenterOfMass
    if max(abs(n.dot(a-p)), abs(n.dot(b-p))) > 1e-5:
        raise ValueError("The bend sketch must lie on the selected planar face.")
    axis_in = (b-a).normalize()
    if abs(axis_in.dot(n)) > 1e-6:
        raise ValueError("The bend line must lie in the selected plane.")
    if unbend:
        # A FeaturePython's recompute can replace a Shape's top-level
        # Placement with the feature's own Placement. Bake the source
        # rigid transform into its geometry, without changing surface types.
        result = original.copy()
        location = result.Placement
        result.Placement = App.Placement()
        return result.transformed(location.toMatrix(), True)
    angle = float(angle)
    if not math.isfinite(angle) or not 0 < angle <= 180:
        raise ValueError("Sharp Fold supports angles greater than 0° and up to 180°.")
    # Projection ensures the local z=0 plane coincides exactly with the face.
    a = a - n * n.dot(a-p)
    side = n.cross(axis_in).normalize()
    if flip_side:
        side = -side
    xaxis = side.cross(n).normalize()
    placement = Placement(a, Rotation(xaxis, side, n, "ZXY"))
    to_local = placement.toMatrix().inverse()
    local = original.transformed(to_local)
    ref = face.transformed(to_local)
    refbox = ref.BoundBox
    if refbox.YMin >= -TOL or refbox.YMax <= TOL:
        raise ValueError("The bend line must cross the selected face, not just touch its edge.")
    if ref.common(line.transformed(to_local)).Length <= TOL:
        raise ValueError("The bend line must cross the selected face.")
    thk = EstimateThickness.using_best_method(shape,face_index-1)
    if not math.isfinite(thk) or thk <= TOL:
        raise ValueError("Cannot determine the sheet thickness.")
    bounds = local.BoundBox
    pad = max(bounds.DiagonalLength, thk, 1.)
    xmin,xmax = bounds.XMin-pad,bounds.XMax+pad
    ymin,ymax = bounds.YMin-pad,bounds.YMax+pad
    zmin,zmax = bounds.ZMin-pad,bounds.ZMax+pad
    spans = _section_faces(local,xmin,xmax,zmin,zmax,thk)
    line_bounds = line.transformed(to_local).BoundBox
    if (min(a for a,b in spans) < line_bounds.XMin-1e-5
            or max(b for a,b in spans) > line_bounds.XMax+1e-5):
        raise ValueError("Extend both ends of the bend sketch across the full sheet.")
    fixed = _one_solid(local.common(_box(xmin,xmax,ymin,0,zmin,zmax)), "Fixed side")
    moving = _one_solid(local.common(_box(xmin,xmax,0,ymax,zmin,zmax)), "Moving side")
    volume_tol = max(1e-5, local.Volume*1e-7)
    if abs(fixed.Volume+moving.Volume-local.Volume) > volume_tol:
        raise ValueError("The sheet could not be split exactly along the sketch.")
    hinge = V(0,0,-thk if flip_direction else 0)
    axis = V(-1 if flip_direction else 1,0,0)
    moving.rotate(hinge,axis,angle)
    if fixed.common(moving).Volume > volume_tol:
        raise ValueError("The folded side intersects the fixed side. Change the angle or direction.")
    sectors = []
    for start,end in spans:
        section = _rectangle(start,end,-thk,0)
        sector = _one_solid(section.revolve(hinge,axis,angle), "Bend sector")
        if (fixed.common(sector).Volume > volume_tol
                or moving.common(sector).Volume > volume_tol):
            raise ValueError("The bend corner intersects existing material.")
        sectors.append(sector)
    total = fixed.Volume+moving.Volume+sum(s.Volume for s in sectors)
    folded = _one_solid(fixed.multiFuse([moving]+sectors).removeSplitter(), "Folded result")
    if abs(folded.Volume-total) > volume_tol:
        raise ValueError("The folded corner overlaps existing geometry.")
    return folded.transformed(placement.toMatrix(), True)
