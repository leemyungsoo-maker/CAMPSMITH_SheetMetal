########################################################################
#
#  SheetMetalNewUnfolder.py
#
#  Copyright 2025 Alex Neufeld <alex.d.neufeld@gmail.com>
#
#  This program is free software; you can redistribute it and/or
#  modify it under the terms of the GNU Lesser General Public
#  License as published by the Free Software Foundation; either
#  version 2 of the License, or (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU Lesser General Public
#  License along with this program; if not, write to the Free Software
#  Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston,
#  MA 02110-1301, USA.
#
#
########################################################################


# Adapted for CAMPSMITH Sheet Metal: independent geometric projection,
# nominal inside bend allowance and direct 2D output.
# Original upstream: https://github.com/shaise/FreeCAD_SheetMetal
from enum import Enum, auto
from itertools import combinations
from math import degrees, log10, pi, radians, sin, tan, sqrt, acos, atan2
from statistics import StatisticsError, mode
from collections import deque
from types import SimpleNamespace
import FreeCAD
import Part
from FreeCAD import Matrix, Placement, Rotation, Vector

eps = FreeCAD.Base.Precision.approximation()
eps_angular = FreeCAD.Base.Precision.angular()
tol = FreeCAD.Base.Precision.confusion()
fuzz = 1e-3
APPROX_TOL = 0.02  # mm, for non-circular curves only

def _parallel(a, b):
    return a.Length > tol and b.Length > tol and a.cross(b).Length <= 1e-7 * a.Length * b.Length

def _normal(a, b):
    return a.Length > tol and b.Length > tol and abs(a.dot(b)) <= 1e-7 * a.Length * b.Length

# Local replacements for the two helpers used by the original solver.
SheetMetalTools = SimpleNamespace(smIsParallel=_parallel, smIsNormal=_normal)


class EstimateThickness:
    """This class provides helper functions to determine the sheet
    thickness of a solid-modelled sheet metal part.
    """

    @staticmethod
    def from_normal_edges(shp: Part.Shape, selected_face: int) -> float:
        """Get the modal length of all straight edges that share
        a vertex with the selected root face, and are oriented in line
        with the root faces normal direction. Edges that meet these
        criteria usually correspond to the sheet thickness.
        """
        num_places = abs(int(log10(eps)))
        root_face = shp.Faces[selected_face]
        normal = root_face.Surface.Axis
        # Checking membership of an edge in a shape directly won't work.
        # We must compare via hashCodes instead.
        root_face_edge_hashes = [e.hashCode() for e in root_face.Edges]
        length_values = []
        for v in root_face.Vertexes:
            for e in shp.ancestorsOfType(v, Part.Edge):
                if (
                    e.hashCode() not in root_face_edge_hashes
                    and e.Curve.TypeId == "Part::GeomLine"
                    and SheetMetalTools.smIsParallel(e.Curve.Direction, normal)
                ):
                    length_values.append(round(e.Length, num_places))
        try:
            thickness_value = mode(length_values)
            return thickness_value
        except StatisticsError:
            return 0.0

    @staticmethod
    def from_cylinders(shp: Part.Shape) -> float:
        """In a typical sheet metal part, the solid model has lots of bends, each
        bend having 2 concentric cylindrical faces. If we take the modal
        difference between all possible combinations of radii present in the
        subset of shape faces which are cylindrical, we will usually get the
        exact thickness of the sheet metal part.
        """
        num_places = abs(int(log10(eps)))
        curv_map = {}
        for face in shp.Faces:
            if face.Surface.TypeId == "Part::GeomCylinder":
                # Normalize the axis and center-point.
                normalized_axis = face.Surface.Axis.normalize()
                if normalized_axis.dot(Vector(0, 0, -1)) < 0:
                    normalized_axis = normalized_axis.negative()
                cleaned_axis = Vector(*[round(d, num_places) for d in normalized_axis])
                adjusted_center = face.Surface.Center.projectToPlane(
                    Vector(), normalized_axis
                )
                cleaned_center = Vector(
                    *[round(d, num_places) for d in adjusted_center]
                )
                key = (*cleaned_axis, *cleaned_center)
                if key in curv_map:
                    curv_map[key].append(face.Surface.Radius)
                else:
                    curv_map[key] = [
                        face.Surface.Radius,
                    ]
        combined_list_of_thicknesses = [
            val
            for radset in curv_map.values()
            if len(radset) > 1
            for r1, r2 in combinations(radset, 2)
            if (val := abs(r1 - r2)) > eps
        ]
        try:
            thickness_value = mode(combined_list_of_thicknesses)
            return thickness_value
        except StatisticsError:
            return 0.0

    @staticmethod
    def from_face(shape: Part.Shape, selected_face: int) -> float:
        ref_face = shape.Faces[selected_face]
        # Find all planar faces that are parallel to the chosen face.
        candidates = [
            f
            for f in shape.Faces
            if f.hashCode() != ref_face.hashCode()
            and f.Surface.TypeId == "Part::GeomPlane"
            and SheetMetalTools.smIsParallel(ref_face.Surface.Axis, f.Surface.Axis)
        ]
        if not candidates:
            return 0.0
        opposite_face = sorted(candidates, key=lambda x: abs(x.Area - ref_face.Area))[0]
        return abs(
            opposite_face.valueAt(0, 0).distanceToPlane(
                ref_face.Surface.Position, ref_face.Surface.Axis
            )
        )

    @staticmethod
    def from_verified_opposite_plane(shape: Part.Shape, selected_face: int) -> float:
        """Prefer a nearby matching planar skin over a normal flange edge.

        On R0 inner corners, the normal edge can measure flange height,
        rather than the material thickness.
        """
        ref = shape.Faces[selected_face]
        if ref.Surface.TypeId != "Part::GeomPlane":
            return 0.0
        n = ref.normalAt(0,0).normalize()
        candidates=[]
        for i,other in enumerate(shape.Faces):
            if i==selected_face or other.Surface.TypeId!="Part::GeomPlane":
                continue
            if n.dot(other.normalAt(0,0).normalize())>-1+1e-7:
                continue
            separation=-n.dot(other.CenterOfMass-ref.CenterOfMass)
            if separation<=tol:
                continue
            if min(ref.Area,other.Area)<.5*max(ref.Area,other.Area):
                continue
            try:
                overlap=ref.common(other.translated(n*separation)).Area
            except Exception:
                continue
            if overlap>=.9*min(ref.Area,other.Area):
                candidates.append(separation)
        return min(candidates) if candidates else 0.0

    @staticmethod
    def using_best_method(shape: Part.Shape, selected_face: int) -> float:
        thickness = EstimateThickness.from_verified_opposite_plane(shape, selected_face)
        if not thickness:
            thickness = EstimateThickness.from_normal_edges(shape, selected_face)
        if not thickness:
            thickness = EstimateThickness.from_face(shape, selected_face)
        if not thickness:
            thickness = EstimateThickness.from_cylinders(shape)
        if not thickness:
            errmsg = "Couldn't estimate thickness for shape!"
            raise RuntimeError(errmsg)
        return thickness

class TangentFaces:
    """This class provides functions to check if brep faces are tangent
    to each other. each compare_x_x function accepts two surfaces of a
    particular type, and returns a boolean value indicating tangency.
    The compare function accepts two faces and selects the correct
    compare_x_x function automatically.
    """

    @staticmethod
    def compare_plane_plane(p1: Part.Plane, p2: Part.Plane) -> bool:
        # Returns True if the two planes have similar normals and
        # the base point of the first plane is (nearly) coincident with
        # the second plane.
        return (
            SheetMetalTools.smIsParallel(p1.Axis, p2.Axis)
            and p1.Position.distanceToPlane(p2.Position, p2.Axis) < eps
        )

    @staticmethod
    def compare_plane_cylinder(p: Part.Plane, c: Part.Cylinder) -> bool:
        # Returns True if the cylinder is tangent to the plane
        # (there is 'line contact' between the surfaces).
        return (
            SheetMetalTools.smIsNormal(p.Axis, c.Axis)
            and abs(abs(c.Center.distanceToPlane(p.Position, p.Axis)) - c.Radius) < eps
        )

    @staticmethod
    def compare_cylinder_cylinder(c1: Part.Cylinder, c2: Part.Cylinder) -> bool:
        # Returns True if the two cylinders have parallel axis' and
        # those axis' are separated by a distance of
        # approximately r1 + r2.
        return (
            SheetMetalTools.smIsParallel(c1.Axis, c2.Axis)
            and (
                abs(
                    c1.Center.distanceToLine(c2.Center, c2.Axis)
                    - (c1.Radius + c2.Radius)
                )
                < eps
            )
            # alternative condition: 2 coaxial cylinders with the same radius
            or (
                abs(c1.Center.distanceToLine(c2.Center, c2.Axis) < eps)
                and SheetMetalTools.smIsParallel(c1.Axis, c2.Axis)
                and (abs(c1.Radius - c2.Radius) < eps)
            )
        )

    @staticmethod
    def compare_plane_torus(p: Part.Plane, t: Part.Toroid) -> bool:
        # Imagine a donut sitting flat on a table.
        # That's our tangency condition for a plane and a toroid.
        return (
            SheetMetalTools.smIsParallel(p.Axis, t.Axis)
            and abs(abs(t.Center.distanceToPlane(p.Position, p.Axis)) - t.MinorRadius)
            < eps
        )

    @staticmethod
    def compare_cylinder_torus(c: Part.Cylinder, t: Part.Toroid) -> bool:
        # If the surfaces are tangent, either we have:
        # - a donut inside a circular container, with no gap at the
        #     container perimeter;
        # - a donut shoved onto a shaft with no wiggle room;
        # - a cylinder with an axis tangent to the central circle of
        #     the donut.
        return (
            SheetMetalTools.smIsParallel(c.Axis, t.Axis)
            and c.Center.distanceToLine(t.Center, t.Axis) < eps
            and (
                abs(c.Radius - abs(t.MajorRadius - t.MinorRadius)) < eps
                or abs(c.Radius - abs(t.MajorRadius + t.MinorRadius)) < eps
            )
        ) or (
            SheetMetalTools.smIsNormal(c.Axis, t.Axis)
            and abs(abs(t.Center.distanceToLine(c.Center, c.Axis)) - t.MajorRadius)
            < eps
            and abs(c.Radius - t.MinorRadius) < eps
        )

    @staticmethod
    def compare_sphere_sphere(s1: Part.Sphere, s2: Part.Sphere) -> bool:
        # Only segments of identical spheres are tangent to each other.
        return (
            s1.Center.distanceToPoint(s2.Center) < eps
            and abs(s1.Radius - s2.Radius) < eps
        )

    @staticmethod
    def compare_plane_sphere(p: Part.Plane, s: Part.Sphere) -> bool:
        # This function will probably never actually return True,
        # because a plane and a sphere only ever share a vertex if
        # they are tangent to each other.
        return abs(abs(s.Center.distanceToPlane(p.Position, p.Axis)) - s.Radius) < eps

    @staticmethod
    def compare_torus_sphere(t: Part.Toroid, s: Part.Sphere) -> bool:
        return (
            s.Center.distanceToPoint(t.Center) < eps
            and (
                abs(t.MajorRadius - t.MinorRadius - s.Radius) < eps
                or abs(t.MajorRadius + t.MinorRadius - s.Radius) < eps
            )
        ) or (
            abs(s.Radius - t.MinorRadius) < eps
            and SheetMetalTools.smIsNormal(t.Axis, s.Center - t.Center)
            and abs(t.Center.distanceToPoint(s.Center) - t.MajorRadius) < eps
        )

    @staticmethod
    def compare_torus_torus(t1: Part.Toroid, t2: Part.Toroid) -> bool:
        return (
            t1.Center.distanceToLine(t2.Center, t2.Axis) < eps
            and SheetMetalTools.smIsParallel(t1.Axis, t2.Axis)
            and abs(
                t1.Center.distanceToPoint(t2.Center) ** 2
                + (t1.MajorRadius - t2.MajorRadius) ** 2
                - (t1.MinorRadius + t2.MinorRadius) ** 2
            )
            < eps
        )

    @staticmethod
    def compare_cylinder_sphere(c: Part.Cylinder, s: Part.Sphere) -> bool:
        # The sphere must be sized/positioned like a ball sliding down
        # a tube with no wiggle room.
        return (
            (
                s.Center.distanceToLine(c.Center, c.Axis) < eps
                and abs(s.Radius - c.Radius) < eps
            )
            # Point contact case.
            or (
                abs(s.Center.distanceToLine(c.Center, c.Axis) - s.Radius - c.Radius)
                < eps
            )
        )

    @staticmethod
    def compare_plane_cone(p: Part.Plane, cn: Part.Cone) -> bool:
        return abs(cn.Apex.distanceToPlane(p.Position, p.Axis)) < eps and (
            abs(cn.Axis.getAngle(p.Axis) - abs(cn.SemiAngle) - pi / 2) < eps_angular
            or abs(cn.Axis.getAngle(p.Axis) + abs(cn.SemiAngle) - pi / 2) < eps_angular
        )

    @staticmethod
    def compare_cone_cone(cn1: Part.Cone, cn2: Part.Cone) -> bool:
        return (
            cn1.Apex.distanceToPoint(cn2.Apex) < eps
            and abs(cn1.Axis.getAngle(cn2.Axis) - cn1.SemiAngle - cn2.SemiAngle)
            < eps_angular
        )

    @staticmethod
    def compare_sphere_cone(s: Part.Sphere, cn: Part.Cone) -> bool:
        return (
            s.Center.distanceToLine(cn.Apex, cn.Axis) < eps
            and (cn.Apex.distanceToPoint(s.Center) * sin(cn.SemiAngle) - s.Radius) < eps
        )

    @staticmethod
    def compare_cylinder_cone(c: Part.Cylinder, cn: Part.Cone) -> bool:
        return abs(cn.Apex.distanceToLine(c.Center, c.Axis) - c.Radius) < eps and (
            abs(c.Axis.getAngle(cn.Axis) - cn.SemiAngle) < eps_angular
            or abs(pi - c.Axis.getAngle(cn.Axis) - abs(cn.SemiAngle)) < eps_angular
        )

    @staticmethod
    def compare_torus_cone(t: Part.Toroid, cn: Part.Cone) -> bool:
        return (
            SheetMetalTools.smIsParallel(t.Axis, cn.Axis)
            and cn.Apex.distanceToLine(t.Center, t.Axis) < eps
            and (
                abs(
                    t.MajorRadius / tan(cn.SemiAngle)
                    - t.MinorRadius / sin(cn.SemiAngle)
                    - cn.Apex.distanceToPoint(t.Center)
                )
                < eps
                or abs(
                    t.MajorRadius / tan(cn.SemiAngle)
                    + t.MinorRadius / sin(cn.SemiAngle)
                    - cn.Apex.distanceToPoint(t.Center)
                )
                < eps
            )
        )

    @staticmethod
    def compare_surfaces_via_sample(s1, s2, shared_edge: Part.Edge) -> bool:
        # compare surface tangency by sampling at the centerpoint of a linear edge
        if shared_edge.Curve.TypeId != "Part::GeomLine":
            return False
        test_point = shared_edge.CenterOfMass
        value_1 = s1.projectPoint(test_point, "LowerDistanceParameters")
        value_2 = s2.projectPoint(test_point, "LowerDistanceParameters")
        normal_1 = s1.normal(*value_1)
        normal_2 = s2.normal(*value_2)
        return SheetMetalTools.smIsParallel(normal_1, normal_2)

    @staticmethod
    def compare_plane_extrusion(
        p: Part.Plane, ex: Part.SurfaceOfExtrusion, shared_edge: Part.Edge
    ) -> bool:
        return TangentFaces.compare_surfaces_via_sample(p, ex, shared_edge)

    @staticmethod
    def compare_cylinder_extrusion(
        c: Part.Cylinder, ex: Part.SurfaceOfExtrusion, shared_edge: Part.Edge
    ) -> bool:
        return TangentFaces.compare_surfaces_via_sample(c, ex, shared_edge)

    @staticmethod
    def compare_torus_extrusion(t: Part.Toroid, ex: Part.SurfaceOfExtrusion) -> bool:
        # a toroid and surface of revolution are only ever tangent at individial points, not across a line.
        # Threefore, just return false
        return False

    @staticmethod
    def compare_sphere_extrusion(s: Part.Sphere, ex: Part.SurfaceOfExtrusion) -> bool:
        # these 2 surface types are never tangent across a line
        return False

    @staticmethod
    def compare_extrusion_extrusion(
        ex1: Part.SurfaceOfExtrusion,
        ex2: Part.SurfaceOfExtrusion,
        shared_edge: Part.Edge,
    ) -> bool:
        return TangentFaces.compare_surfaces_via_sample(ex1, ex2, shared_edge)

    @staticmethod
    def compare_extrusion_cone(
        ex: Part.SurfaceOfExtrusion, cn: Part.Cone, shared_edge: Part.Edge
    ) -> bool:
        return TangentFaces.compare_surfaces_via_sample(ex, cn, shared_edge)

    @staticmethod
    def compare(
        face1: Part.Face, face2: Part.Face, shared_edge: Part.Edge
    ) -> tuple[bool, bool]:
        # determine tangency of two faces, checking as many surface geometry
        # combinations as possible
        s1 = face1.Surface
        s2 = face2.Surface
        type1 = s1.TypeId
        type2 = s2.TypeId
        order = [
            "Part::GeomPlane",
            "Part::GeomCylinder",
            "Part::GeomToroid",
            "Part::GeomSphere",
            "Part::GeomSurfaceOfExtrusion",
            "Part::GeomCone",
        ]
        needs_swap = (
            type1 in order
            and type2 in order
            and order.index(type1) > order.index(type2)
        )
        if needs_swap:
            s2, s1 = s1, s2
        cls = TangentFaces
        res = False
        if s1.TypeId == "Part::GeomPlane":
            # Plane.
            if s2.TypeId == "Part::GeomPlane":
                res = cls.compare_plane_plane(s1, s2)
            elif s2.TypeId == "Part::GeomCylinder":
                res = cls.compare_plane_cylinder(s1, s2)
            elif s2.TypeId == "Part::GeomToroid":
                res = cls.compare_plane_torus(s1, s2)
            elif s2.TypeId == "Part::GeomSphere":
                res = cls.compare_plane_sphere(s1, s2)
            elif s2.TypeId == "Part::GeomSurfaceOfExtrusion":
                res = cls.compare_plane_extrusion(s1, s2, shared_edge)
            elif s2.TypeId == "Part::GeomCone":
                res = cls.compare_plane_cone(s1, s2)
        elif s1.TypeId == "Part::GeomCylinder":
            # Cylinder.
            if s2.TypeId == "Part::GeomCylinder":
                res = cls.compare_cylinder_cylinder(s1, s2)
            elif s2.TypeId == "Part::GeomToroid":
                res = cls.compare_cylinder_torus(s1, s2)
            elif s2.TypeId == "Part::GeomSphere":
                res = cls.compare_cylinder_sphere(s1, s2)
            elif s2.TypeId == "Part::GeomSurfaceOfExtrusion":
                res = cls.compare_cylinder_extrusion(s1, s2, shared_edge)
            elif s2.TypeId == "Part::GeomCone":
                res = cls.compare_cylinder_cone(s1, s2)
        elif s1.TypeId == "Part::GeomToroid":
            # Torus.
            if s2.TypeId == "Part::GeomToroid":
                res = cls.compare_torus_torus(s1, s2)
            elif s2.TypeId == "Part::GeomSphere":
                res = cls.compare_torus_sphere(s1, s2)
            elif s2.TypeId == "Part::GeomSurfaceOfExtrusion":
                res = cls.compare_torus_extrusion(s1, s2)
            elif s2.TypeId == "Part::GeomCone":
                res = cls.compare_torus_cone(s1, s2)
        elif s1.TypeId == "Part::GeomSphere":
            # Sphere.
            if s2.TypeId == "Part::GeomSphere":
                res = cls.compare_sphere_sphere(s1, s2)
            elif s2.TypeId == "Part::GeomSurfaceOfExtrusion":
                res = cls.compare_sphere_extrusion(s1, s2)
            elif s2.TypeId == "Part::GeomCone":
                res = cls.compare_sphere_cone(s1, s2)
        elif s1.TypeId == "Part::GeomSurfaceOfExtrusion":
            # Extrusion.
            if s2.TypeId == "Part::GeomSurfaceOfExtrusion":
                res = cls.compare_extrusion_extrusion(s1, s2, shared_edge)
            elif s2.TypeId == "Part::GeomCone":
                res = cls.compare_extrusion_cone(s1, s2, shared_edge)
        elif s1.TypeId == "Part::GeomCone":
            # Cone.
            if s2.TypeId == "Part::GeomCone":
                res = cls.compare_cone_cone(s1, s2)
        # emit a warning if there are bends across unsupported geometry types
        well_supported_types = {"Part::GeomPlane", "Part::GeomCylinder"}
        warn = res and not set([type1, type2]) <= well_supported_types
        return res, warn

class UVRef(Enum):
    """Describes reference corner for a rectangular-ish surface patch."""

    BOTTOM_LEFT = auto()
    BOTTOM_RIGHT = auto()
    TOP_LEFT = auto()
    TOP_RIGHT = auto()

class BendDirection(Enum):
    """Up is like a tray with a raised lip, down is like the rolled
    over edges of a table.
    """

    UP = auto()
    DOWN = auto()

    @staticmethod
    def from_face(bent_face: Part.Face):
        """Cylindrical faces may be convex or concave, and the boundary
        representation can be forward or reversed. The bend direction
        may be determined according to these values.
        """
        curv_a, curv_b = bent_face.curvatureAt(0, 0)
        if curv_a < 0 and abs(curv_b) < eps:
            if bent_face.Orientation == "Forward":
                return BendDirection.DOWN
            else:
                return BendDirection.UP
        elif curv_b > 0 and abs(curv_a) < eps:
            if bent_face.Orientation == "Forward":
                return BendDirection.UP
            else:
                return BendDirection.DOWN
        else:
            errmsg = "Unable to determine bend direction from cylindrical face"
            raise RuntimeError(errmsg)

class BendInfo:
    def __init__(self, bend_line: Part.Edge, bend_angle: float, bend_radius: float):
        self.line = bend_line
        self.angle = bend_angle
        self.radius = bend_radius

    def getLabelLocation(self, sketch_normal: Vector, distance: float) -> tuple[Vector, Vector]:
        center_parameter = 0.5 * (self.line.FirstParameter + self.line.LastParameter)
        center = self.line.valueAt(center_parameter)
        label_direction = self.line.tangentAt(center_parameter)
        perp_direction = sketch_normal.cross(label_direction).normalize()
        if perp_direction.y < 0:
            perp_direction =  perp_direction.negative()
            label_direction = label_direction.negative()
        label_position = center + perp_direction * distance

        return label_position, label_direction
    
    def getLineLength(self) -> float:
        return self.line.Length

HEM_ANGLE_TOL = 1e-6  # radians; accommodates CAD roundoff at exactly 180 degrees

def _is_half_turn(theta):
    return abs(theta - pi) <= HEM_ANGLE_TOL


class NominalInsideBendAllowanceCalculator:
    """Geometric development using the theoretical inside sharp corner.

    The two straight portions lose one inside setback each at a rounded
    bend. Replace exactly that length, so their nominal inside dimensions
    add up in the flat pattern. This is not a material/fabrication model.
    """

    def get_bend_allowance(self, bend_direction, radius, thickness, bend_angle):
        # UP traverses the inside cylinder; DOWN the outside cylinder.
        inner_radius = radius - thickness if bend_direction == BendDirection.DOWN else radius
        if _is_half_turn(bend_angle):
            # A closed flat hem has no inside cylinder or inside virtual
            # sharp. Its nominal length is the sum of the two straight legs.
            if bend_direction == BendDirection.DOWN and abs(inner_radius) <= tol:
                return 0.0
            raise ValueError("Only zero-inner-radius Flat Hems (180 degrees) "
                             "are supported; open and rounded hems are not supported.")
        if not 0.0 < bend_angle < pi - eps_angular:
            raise ValueError("Nominal Unfold supports bends below 180 degrees "
                             "and R0 Flat Hems only; rolled/teardrop hems are not supported.")
        if inner_radius < -tol:
            raise ValueError(
                "Zero bend deduction (inside): inferred inner radius is negative."
            )
        # A sharp inner corner has no inside cylinder, but its corresponding
        # outside cylinder has radius equal to the sheet thickness.
        if abs(inner_radius) <= tol:
            if bend_direction != BendDirection.DOWN:
                raise ValueError(
                    "For a zero inner radius, select the outer planar face."
                )
            return 0.0
        return 2.0 * inner_radius * tan(bend_angle / 2.0)

def compute_unbend_transform(
    bent_face: Part.Face,
    base_edge: Part.Edge,
    thickness: float,
    bac: NominalInsideBendAllowanceCalculator,
) -> tuple[Matrix, Matrix, UVRef]:
    """Computes the position and orientation of a reference corner on a
    bent surface, as well as a transformation to flatten out subsequent
    faces to align with the pre-bend part of the shape.
    """
    # for cylindrical surfaces, the u-parameter corresponds to the radial
    # direction, and the u-period is the radial boundary of the cylindrical
    # patch. The v-period corresponds to the axial direction.
    umin, umax, vmin, vmax = bent_face.ParameterRange
    # The u period is always positive: 0.0 <= umin < umax <= 2*pi.
    bend_angle = umax - umin
    radius = bent_face.Surface.Radius
    # Disallow fully cylindrical bends. These can't be formed because
    # the opposite edge of the sheet will intersect the previous face.
    if bend_angle > radians(359.9):
        errmsg = "Bend angle must be less that 359.9 degrees"
        raise RuntimeError(errmsg)
    bend_direction = BendDirection.from_face(bent_face)
    # The reference edge should intersect with the bent cylindrical
    # surface at either opposite corner of surface's uv-parameter range.
    # We need to determine which of these possibilities is correct.
    first_corner_point = bent_face.valueAt(umin, vmin)
    second_corner_point = bent_face.valueAt(umax, vmin)
    # At least one of these points should be on the starting edge.
    dist1 = first_corner_point.distanceToLine(
        base_edge.Curve.Location, base_edge.Curve.Direction
    )
    dist2 = second_corner_point.distanceToLine(
        base_edge.Curve.Location, base_edge.Curve.Direction
    )
    # The x-axis of our desired reference is the tangent vector to a
    # radial line on the cylindrical surface, oriented away from the
    # previous face. We can compute candidates to choose from with
    # the .tangent() method.
    if dist1 < eps:  # "Forward" orientation.
        tangent_vector, binormal_vector = bent_face.Surface.tangent(umin, vmin)
        y_axis = tangent_vector
        # Use the normal of the face and not the surface here.
        # If the face is reverse oriented, the surface normal will be
        # flipped relative to the face normal.
        z_axis = bent_face.normalAt(umin, vmin)
        # Place the reference point such that the cylindrical face lies
        # in the (+x, +y) quadrant of the xy-plane of the reference
        # coordinate system.
        x_axis = y_axis.cross(z_axis)
        if x_axis.dot(corner_1 := bent_face.valueAt(umin, vmin)) < x_axis.dot(
            corner_2 := bent_face.valueAt(umin, vmax)
        ):
            lcs_base_point = corner_1
            uvref = UVRef.BOTTOM_LEFT
        else:
            lcs_base_point = corner_2
            uvref = UVRef.TOP_LEFT
    elif dist2 < eps:  # "Reverse" orientation.
        tangent_vector, binormal_vector = bent_face.Surface.tangent(umax, vmin)
        y_axis = tangent_vector.negative()
        z_axis = bent_face.normalAt(umax, vmin)
        x_axis = y_axis.cross(z_axis)
        if x_axis.dot(corner_3 := bent_face.valueAt(umax, vmin)) < x_axis.dot(
            corner_4 := bent_face.valueAt(umax, vmax)
        ):
            lcs_base_point = corner_3
            uvref = UVRef.BOTTOM_RIGHT
        else:
            lcs_base_point = corner_4
            uvref = UVRef.TOP_RIGHT
    else:
        errmsg = "No point on reference edge"
        raise RuntimeError(errmsg)
    # Note that the x-axis is ignored here based on the priority string.
    lcs_rotation = Rotation(x_axis, y_axis, z_axis, "ZYX")
    alignment_transform = Placement(lcs_base_point, lcs_rotation).toMatrix()
    # The actual unbend transformation is found by reversing the
    # rotation of a flat face after the bend due to the bending
    # operation, then pushing it forward according to the bend
    # allowance.
    bend_allowance = bac.get_bend_allowance(
        bend_direction, radius, thickness, bend_angle
    )
    # fmt: off
    allowance_transform = Matrix(
        1, 0, 0, 0,
        0, 1, 0, bend_allowance,
        0, 0, 1, 0,
        0, 0, 0, 1
    )
    rot = Rotation(
        Vector(1, 0, 0),
        (-1 if bend_direction == BendDirection.UP else 1) * degrees(bend_angle)
    ).toMatrix()
    translate = Matrix(
        1, 0, 0, 0,
        0, 1, 0, 0,
        0, 0, 1, (1 if bend_direction == BendDirection.UP else -1) * radius,
        0, 0, 0, 1
    )
    # fmt: on
    # Compose transformations to get the final matrix.
    overall_transform = Matrix()
    overall_transform.transform(Vector(), alignment_transform.inverse())
    overall_transform.transform(Vector(), translate * rot * translate.inverse())
    overall_transform.transform(Vector(), allowance_transform)
    overall_transform.transform(Vector(), alignment_transform)
    return alignment_transform, overall_transform, uvref

def resolve_nominal_inside_root(shape, chosen_index):
    """Use the opposite skin if a sharp inside corner interrupts traversal.

    The result still belongs to the user's selected face: getUnfold maps the
    computed flat pattern back to that face afterwards. Only switch when the
    corresponding skin is geometrically verified and exposes additional
    zero-radius bends and flat faces.
    """
    faces = shape.Faces
    chosen = faces[chosen_index]
    if chosen.Surface.TypeId != "Part::GeomPlane":
        return chosen_index
    normal = chosen.normalAt(0, 0).normalize()
    origin = chosen.CenterOfMass
    cylinders = [(i, f) for i, f in enumerate(faces)
                 if f.Surface.TypeId == "Part::GeomCylinder"]
    if not cylinders:
        return chosen_index

    candidates = []
    for i, other in enumerate(faces):
        if i == chosen_index or other.Surface.TypeId != "Part::GeomPlane":
            continue
        if normal.dot(other.normalAt(0, 0).normalize()) > -1.0 + eps_angular:
            continue
        separation = -normal.dot(other.CenterOfMass - origin)
        if separation <= tol:
            continue
        # A sharp inside corner leaves an exterior cylinder of radius equal
        # to the sheet thickness. Ignore ordinary positive-radius bends.
        possible_zero = {
            j for j, cylinder in cylinders
            if abs(cylinder.Surface.Radius - separation) <= tol
            and 0.0 < cylinder.ParameterRange[1] - cylinder.ParameterRange[0] < pi - eps_angular
            and BendDirection.from_face(cylinder) == BendDirection.DOWN
        }
        if not possible_zero:
            continue
        try:
            if abs(EstimateThickness.using_best_method(shape, i) - separation) > tol:
                continue
            # Verify correspondence by projection, not just by parallelism.
            overlap = chosen.common(other.translated(normal * separation)).Area
            if overlap < 0.95 * max(chosen.Area, other.Area):
                continue
        except Exception:
            continue
        candidates.append((separation, i, possible_zero))

    if not candidates:
        return chosen_index
    original = set(build_graph_of_tangent_faces(shape, chosen_index))
    original_planars = sum(faces[j].Surface.TypeId == "Part::GeomPlane" for j in original)
    for _, i, possible_zero in sorted(candidates, key=lambda c: c[0]):
        opposite = set(build_graph_of_tangent_faces(shape, i))
        opposite_planars = sum(faces[j].Surface.TypeId == "Part::GeomPlane" for j in opposite)
        # Do not switch away from an existing sharp bend to a different
        # incomplete skin (e.g. alternating sharp bend directions).
        if (not (original & possible_zero)
                and opposite & possible_zero
                and opposite_planars > original_planars):
            return i
    return chosen_index

def rebase_nominal_inside_outline(sketch_lines, bend_lines_info, chosen, outside, thickness):
    """Return the computed outline and bend annotations to the chosen skin."""
    normal = chosen.normalAt(0, 0).normalize()
    delta = normal * normal.dot(chosen.CenterOfMass - outside.CenterOfMass)
    sketch_lines = [e.translated(delta) for e in sketch_lines]
    for bend_info in bend_lines_info:
        bend_info.line = bend_info.line.translated(delta)
        bend_info.radius = max(0.0, bend_info.radius +
                               (thickness if bend_info.angle > 0 else -thickness))
        bend_info.angle = -bend_info.angle
    return sketch_lines, bend_lines_info


def _tangent_graph(shape):
    """All actual tangent connections of the solid, indexed by face/edge."""
    faces = shape.Faces
    index = {f.hashCode(): i for i, f in enumerate(faces)}
    graph = {i: {} for i in range(len(faces))}
    for j, edge in enumerate(shape.Edges):
        related = shape.ancestorsOfType(edge, Part.Face)
        if len(related) != 2:
            continue
        a, b = related
        i, k = index[a.hashCode()], index[b.hashCode()]
        if i != k and TangentFaces.compare(a, b, edge)[0]:
            graph[i][k] = j
            graph[k][i] = j
    return graph


def _connected_graph(graph, root):
    seen = {root}
    queue = deque([root])
    while queue:
        for j in graph[queue.popleft()]:
            if j not in seen:
                seen.add(j)
                queue.append(j)
    return {i: {j: n for j, n in graph[i].items() if j in seen} for i in seen}


def build_graph_of_tangent_faces(shape, root):
    return _connected_graph(_tangent_graph(shape), root)


def _same_axis(cylinder, point, direction):
    return (_parallel(cylinder.Axis, direction)
            and cylinder.Center.distanceToLine(point, direction) < fuzz)


def _axial_interval(shape, axis):
    values = [v.Point.dot(axis) for v in shape.Vertexes]
    if not values:
        return (0., 0.)
    return min(values), max(values)


def _axial_overlap(a, b, axis):
    l1, h1 = _axial_interval(a, axis)
    l2, h2 = _axial_interval(b, axis)
    return min(h1, h2) - max(l1, l2) > fuzz


def _opposite_planes(inner, outer, thickness):
    n = inner.normalAt(0, 0).normalize()
    m = outer.normalAt(0, 0).normalize()
    return (n.dot(m) < -1 + 1e-7
            and abs(n.dot(outer.CenterOfMass - inner.CenterOfMass) + thickness) < fuzz)


def _bend_theta(face):
    return face.ParameterRange[1] - face.ParameterRange[0]


def _outer_bend_faces(faces, graph):
    """Identify exterior bend cylinders by two actual planar tangencies.

    Exclude drill-hole walls, round cutout walls and edge caps.
    """
    out = {}
    for i, f in enumerate(faces):
        if f.Surface.TypeId != "Part::GeomCylinder":
            continue
        theta = _bend_theta(f)
        if not (eps_angular < theta < pi - eps_angular or _is_half_turn(theta)):
            continue
        try:
            if BendDirection.from_face(f) != BendDirection.DOWN:
                continue
        except RuntimeError:
            continue
        planar = [j for j in graph[i] if faces[j].Surface.TypeId == "Part::GeomPlane"]
        if _is_half_turn(theta):
            # The outer cylinder of a flat/open hem joins two planes with
            # opposite outward normals (not two non-parallel flange faces).
            if any(faces[a].normalAt(0,0).normalize().dot(
                   faces[b].normalAt(0,0).normalize()) < -1 + 1e-7
                   for a,b in combinations(planar,2)):
                out[i] = planar
        elif any(not _parallel(faces[a].normalAt(0,0), faces[b].normalAt(0,0))
                 for a,b in combinations(planar,2)):
            out[i] = planar
    return out



def _contact_bends(shape,thickness,graph):
    """Exclude extruded cut walls from the panel roles in contact detection.
    A profile corner can be tangent to two thickness walls, just like a
    bend. Its circular ends belong to opposed sheet surfaces instead.
    """
    faces=shape.Faces
    raw=_outer_bend_faces(faces,graph)
    index={f.hashCode():i for i,f in enumerate(faces)}
    panels={p for neighbors in raw.values() for p in neighbors}
    return {i:n for i,n in raw.items()
            if not _cut_wall_on_skin(shape,faces,index,i,panels,thickness)}


def flange_corner_contacts(shape, thickness, graph=None):
    """Recognize a flush lap/butt corner where the kernel fused touching walls.

    A narrow planar end cap of one bent wall continues the exterior surface of
    another bent wall. Its seam and opposite boundary are parallel, separated
    by exactly one sheet thickness. Unlike an ordinary coplanar split or a
    smooth fillet, the cap belongs to a different, perpendicular bent panel.
    Return {edge_index: (wall_face, cap_face, extended_wall_face)}.
    """
    if thickness <= tol:
        return {}
    faces, edges = shape.Faces, shape.Edges
    graph = _tangent_graph(shape) if graph is None else graph
    outer = _contact_bends(shape,thickness,graph)
    panels = {p for neighbors in outer.values() for p in neighbors}
    if len(panels) < 3:
        return {}
    index = {f.hashCode(): i for i, f in enumerate(faces)}
    contacts = {}
    for wall in panels:
        for cap, ei in graph[wall].items():
            if cap in panels or faces[cap].Surface.TypeId != "Part::GeomPlane":
                continue
            seam = edges[ei]
            if seam.Curve.TypeId != "Part::GeomLine" or seam.Length <= tol:
                continue
            normal = faces[wall].normalAt(0,0).normalize()
            if normal.dot(faces[cap].normalAt(0,0).normalize()) < 1-1e-7:
                continue
            side = seam.Curve.Direction.normalize().cross(normal).normalize()
            low, high = _axial_interval(faces[cap], side)
            # A relief may interrupt a wall/cap seam without shortening the
            # cover flap. The intact rectangular end cap still has full axial
            # span; its seam can be a proper subsegment of the opposite edge.
            axis=seam.Curve.Direction.normalize()
            zlow,zhigh=_axial_interval(faces[cap],axis)
            span=zhigh-zlow
            if abs(high-low-thickness)>fuzz or abs(faces[cap].Area-span*thickness)>fuzz*max(1.,span):
                continue
            for end in faces[cap].Edges:
                if end.Curve.TypeId!="Part::GeomLine" or not _parallel(end.Curve.Direction,seam.Curve.Direction):
                    continue
                dist=side.dot(end.CenterOfMass-seam.CenterOfMass)
                if abs(end.Length-span)>fuzz or abs(abs(dist)-thickness)>fuzz:
                    continue
                # Match the full cap boundary to the actual shared segment,
                # not merely its direction or its length.
                if end.common(seam.translated(side*dist)).Length<seam.Length-fuzz:
                    continue
                for adjacent in shape.ancestorsOfType(end,Part.Face):
                    owner=index[adjacent.hashCode()]
                    if owner==wall or owner not in panels:
                        continue
                    other=faces[owner].normalAt(0,0).normalize()
                    if abs(normal.dot(other))>1e-7 or abs(abs(other.dot(side))-1)>1e-7:
                        continue
                    # The physical panels have opposite skins one thickness
                    # away. These tests rule out arbitrary split faces.
                    def opposite_panel(i):
                        f=faces[i]
                        n=f.normalAt(0,0).normalize()
                        for g in faces:
                            if g.Surface.TypeId!="Part::GeomPlane" or not _opposite_planes(f,g,thickness):
                                continue
                            try:
                                if f.common(g.translated(n*thickness)).Area >= .9*min(f.Area,g.Area) and min(f.Area,g.Area)>tol:
                                    return True
                            except Exception:
                                pass
                        return False
                    if opposite_panel(wall) and opposite_panel(owner):
                        contacts[ei]=(wall,cap,owner)
    return contacts


def coplanar_flange_contacts(shape, thickness, graph=None):
    """Find retained butt seams between independently bent coplanar flanges.

    Two panels must each have their own perpendicular exterior bend,
    both be connected through *actual bends* by another path, and have
    the matching seam on the opposite sheet skin one thickness away.
    Never break a loop of actual cylindrical or sharp bends.
    """
    if thickness <= tol:
        return {}
    faces,edges=shape.Faces,shape.Edges
    graph=_tangent_graph(shape) if graph is None else graph
    outer=_contact_bends(shape,thickness,graph)
    panels={}
    physical={i:{} for i in range(len(faces))}
    for c,neighbors in outer.items():
        for i in neighbors:
            panels.setdefault(i,[]).append(c)
            physical[i][c]=graph[i][c]
            physical[c][i]=graph[c][i]
    contacts={}
    for i,hinges in panels.items():
        fi=faces[i]
        n=fi.normalAt(0,0).normalize()
        connected=None
        for j,eid in graph[i].items():
            if j<=i or j not in panels:
                continue
            fj=faces[j]
            if n.dot(fj.normalAt(0,0).normalize())<1-1e-7:
                continue
            edge=edges[eid]
            if edge.Curve.TypeId!="Part::GeomLine" or edge.Length<=tol:
                continue
            direction=edge.Curve.Direction.normalize()
            # Independent flanges whose bend axes are perpendicular.  A
            # coplanar split of one continuous wall does not meet this test.
            if not any(a!=b and _normal(faces[a].Surface.Axis,faces[b].Surface.Axis)
                       and ((_parallel(direction,faces[a].Surface.Axis) and _normal(direction,faces[b].Surface.Axis))
                            or (_parallel(direction,faces[b].Surface.Axis) and _normal(direction,faces[a].Surface.Axis)))
                       for a in hinges for b in panels[j]):
                continue
            if connected is None:
                connected=_connected_graph(physical,i)
            if j not in connected:
                continue
            # Require a matching edge across the thickness, with the actual
            # two opposed panel faces.  Use a shared seam, not proximity.
            opposite=edge.translated(-n*thickness)
            for k,fk in enumerate(faces):
                if fk.Surface.TypeId!="Part::GeomPlane" or not _opposite_planes(fi,fk,thickness):
                    continue
                for l,other_id in graph[k].items():
                    fl=faces[l]
                    if fl.Surface.TypeId!="Part::GeomPlane" or not _opposite_planes(fj,fl,thickness):
                        continue
                    other=edges[other_id]
                    if other.Curve.TypeId!="Part::GeomLine" or abs(other.Length-edge.Length)>fuzz:
                        continue
                    if other.common(opposite).Length<edge.Length-fuzz:
                        continue
                    if (fi.common(fk.translated(n*thickness)).Area<.95*min(fi.Area,fk.Area)
                            or fj.common(fl.translated(n*thickness)).Area<.95*min(fj.Area,fl.Area)):
                        continue
                    contacts[eid]=(i,j)
                    contacts[other_id]=(k,l)
    return contacts


def _cut_wall_on_skin(shape, faces, index, cylinder_index, skin, thickness):
    """A round cut edge is an extrusion through the sheet thickness, not
    a bend. Verify both circular end edges meet opposite planar skins
    separated by thickness, at least one of which is in the developed skin.

    Unlike a size-only check, this still permits very narrow actual bends:
    their axial end caps are thickness walls, not the selected sheet skin.
    """
    cylinder=faces[cylinder_index]
    _,_,vmin,vmax=cylinder.ParameterRange
    if abs(abs(vmax-vmin)-thickness)>fuzz:
        return False
    axis=cylinder.Surface.Axis
    caps=set()
    for edge in cylinder.Edges:
        if edge.Curve.TypeId!="Part::GeomCircle" or not _parallel(edge.Curve.Axis,axis):
            continue
        for face in shape.ancestorsOfType(edge,Part.Face):
            if face.Surface.TypeId=="Part::GeomPlane" and _parallel(face.normalAt(0,0),axis):
                caps.add(index[face.hashCode()])
    return any(a in skin and _opposite_planes(faces[a],faces[b],thickness)
               for a in caps for b in caps if a!=b)


def _hidden_bend_panels(shape, thickness):
    """Recover an R0 flange skin hidden by exact face-to-face contact.

    Only a full rectangular exterior cylinder with one real tangent plane
    is considered. Its missing tangent plane must be independently defined
    by a visible opposite sheet face, translated by exactly the thickness.
    Require its complete axial seam and material on BOTH sides of the
    recovered plane. A profile round, hole, open seam or arbitrary inferred
    plane cannot satisfy these tests. No solid/model is altered.
    """
    graph=_tangent_graph(shape)
    faces,edges=shape.Faces,shape.Edges
    by_hash={e.hashCode():i for i,e in enumerate(edges)}
    recovered={}
    for i,f in enumerate(faces):
        if f.Surface.TypeId!="Part::GeomCylinder" or abs(f.Surface.Radius-thickness)>fuzz:
            continue
        theta=_bend_theta(f)
        if not eps_angular<theta<pi-HEM_ANGLE_TOL:
            continue
        try:
            if BendDirection.from_face(f)!=BendDirection.DOWN:continue
        except RuntimeError:
            continue
        planar=[j for j in graph[i] if faces[j].Surface.TypeId=="Part::GeomPlane"]
        if len(planar)!=1:continue
        u0,u1,v0,v1=f.ParameterRange
        width=abs(v1-v0)
        if width<=tol or abs(f.Area-thickness*theta*width)>fuzz*max(1.,width):
            continue
        axis=f.Surface.Axis
        axial=[e for e in f.Edges if e.Curve.TypeId=="Part::GeomLine"
               and _parallel(e.Curve.Direction,axis)]
        if len(axial)!=2 or any(abs(e.Length-width)>fuzz for e in axial):
            continue
        seams=set(graph[i].values())
        missing=[e for e in axial if by_hash[e.hashCode()] not in seams]
        if len(missing)!=1:continue
        edge=missing[0]
        point=edge.CenterOfMass
        u,v=f.Surface.parameter(point)
        n=f.normalAt(u,v).normalize()
        matches=[]
        for j,inner in enumerate(faces):
            if inner.Surface.TypeId!="Part::GeomPlane" or inner.normalAt(0,0).dot(n)>-1+1e-7:
                continue
            if abs((point-inner.CenterOfMass).dot(n)-thickness)>fuzz:continue
            patch=inner.translated(n*thickness)
            patch.reverse()
            if not any(e.Curve.TypeId=="Part::GeomLine" and abs(e.Length-edge.Length)<fuzz
                       and e.common(edge).Length>=edge.Length-fuzz for e in patch.Edges):
                continue
            # The panel is really present in the solid, and its surface
            # was eliminated by a touching panel, not by a missing flange.
            vol=patch.Area*thickness
            if vol<=tol:continue
            if any(abs(patch.extrude(n*direction*thickness).common(shape).Volume-vol)>max(fuzz,vol*1e-6)
                   for direction in (-1,1)):
                continue
            matches.append((patch,by_hash[edge.hashCode()]))
        if len(matches)==1:
            recovered[i]=matches[0]
    return recovered


class IncompleteDevelopmentError(ValueError):
    def __init__(self, missing):
        self.missing = set(missing)
        super().__init__("Incomplete sheet development: %d bend(s) could not be followed. "
                         "No partial pattern was created." % len(missing))


def development_graph(shape, root, thickness, recovered=None):
    """Traverse one physical sheet skin, including verified sharp R0 bends.

    A concave plane-plane joint is a bend only if the corresponding convex
    cylinder has radius equal to sheet thickness, lies on the joint axis,
    overlaps it axially, and has the two opposite tangent planar faces.
    This prevents connecting ordinary perpendicular thickness/end faces.
    """
    faces = shape.Faces
    edges = shape.Edges
    index = {f.hashCode():i for i,f in enumerate(faces)}
    graph = _tangent_graph(shape)
    contacts=flange_corner_contacts(shape,thickness,graph)
    for wall,cap,_ in contacts.values():
        graph[wall].pop(cap,None)
        graph[cap].pop(wall,None)
    for i,j in coplanar_flange_contacts(shape,thickness,graph).values():
        graph[i].pop(j,None)
        graph[j].pop(i,None)
    # Add virtual skin faces without changing the source BRep. The seam
    # uses the physical cylinder edge; its virtual counterpart is matched
    # geometrically when generating the planar contour.
    for ci,(patch,seam) in (recovered or {}).items():
        j=len(faces)
        faces.append(patch)
        graph[j]={ci:seam}
        graph[ci][j]=seam
    outer = _outer_bend_faces(faces, graph)
    initial_skin=_connected_graph(graph,root)
    # Rounded profile corners often have two tangent thickness-side planes.
    # Exclude verified cut walls before searching for sharp-bend partners.
    outer={i:n for i,n in outer.items()
           if not _cut_wall_on_skin(shape,faces,index,i,initial_skin,thickness)}
    zero = {i:n for i,n in outer.items()
            if abs(faces[i].Surface.Radius - thickness) < fuzz}
    sharp = {}
    if zero:
        for j,edge in enumerate(edges):
            if edge.Curve.TypeId != "Part::GeomLine":
                continue
            adj = shape.ancestorsOfType(edge, Part.Face)
            if len(adj) != 2 or any(f.Surface.TypeId != "Part::GeomPlane" for f in adj):
                continue
            a,b = adj
            i,k = index[a.hashCode()],index[b.hashCode()]
            if k in graph[i]:
                continue
            na,nb = a.normalAt(0,0).normalize(),b.normalAt(0,0).normalize()
            if _parallel(na,nb):
                continue
            theta = na.getAngle(nb)
            point = edge.valueAt(edge.FirstParameter)
            direction = edge.Curve.Direction.normalize()
            for ci,neighbors in zero.items():
                cylinder = faces[ci]
                if (abs(_bend_theta(cylinder)-theta)>1e-6
                    or not _same_axis(cylinder.Surface, point, direction)
                    or not _axial_overlap(edge,cylinder,direction)):
                    continue
                if not any(p!=q and _opposite_planes(a,faces[p],thickness)
                           and _opposite_planes(b,faces[q],thickness)
                           for p in neighbors for q in neighbors):
                    continue
                graph[i][k] = j
                graph[k][i] = j
                sharp[j] = ci
                break
    connected = _connected_graph(graph,root)
    # Check that every recognized physical bend is visited on one skin or
    # represented by its sharp concave seam. Do not silently export half a part.
    matched = set(connected) & set(outer)
    connected_edges = {j for links in connected.values() for j in links.values()}
    matched.update(ci for j,ci in sharp.items() if j in connected_edges)
    for i in connected:
        f=faces[i]
        if f.Surface.TypeId!="Part::GeomCylinder" or i in outer:
            continue
        c=f.Surface
        try:
            if BendDirection.from_face(f)!=BendDirection.UP:
                continue
        except RuntimeError:
            continue
        for j in outer:
            other=faces[j]
            if (abs(other.Surface.Radius-c.Radius-thickness)<fuzz
                and abs(_bend_theta(other)-_bend_theta(f))<1e-6
                and _same_axis(other.Surface,c.Center,c.Axis)
                and _axial_overlap(other,f,c.Axis)):
                matched.add(j)
    # R0 traversal may reach additional sheet planes after the initial
    # tangent component. Classify any remaining cut walls against that skin.
    missing={i for i in set(outer)-matched
             if not _cut_wall_on_skin(shape,faces,index,i,connected,thickness)}
    if missing:
        raise IncompleteDevelopmentError(missing)
    return connected,sharp


def sharp_unbend_transform(parent, child, joint):
    """Flatten a verified R0 inside corner about the shared linear hinge."""
    pn=parent.normalAt(0,0).normalize()
    cn=child.normalAt(0,0).normalize()
    rot=Rotation(cn,pn)
    point=joint.valueAt(joint.FirstParameter)
    return Placement(point-rot.multVec(point),rot).toMatrix(), 180.0-degrees(cn.getAngle(pn))


def _points_on_edge(e, deflection=APPROX_TOL):
    if e.Curve.TypeId == "Part::GeomLine":
        return [e.valueAt(e.FirstParameter), e.valueAt(e.LastParameter)]
    try:
        return e.discretize(Deflection=deflection)
    except Exception:
        return e.discretize(Number=max(12, min(10000, int(e.Length / max(deflection, .01)) + 2)))


def _make_segments(points):
    return [Part.makeLine(a, b) for a, b in zip(points, points[1:]) if (b-a).Length > tol]


def unroll_cylinder(face, refpos, calculator, thickness, seams):
    """Develop straight bend strips. Curved trim edges are sampled in UV."""
    umin, umax, vmin, vmax = face.ParameterRange
    theta = umax - umin
    direction = BendDirection.from_face(face)
    radius = face.Surface.Radius
    ba = calculator.get_bend_allowance(direction, radius, thickness, theta)
    width = abs(vmax-vmin)
    boundary = [e for e in face.Edges if e.hashCode() not in seams]
    if ba == 0:
        # Adjacent corner cuts can split a bend's circular end cap into
        # multiple arcs without trimming the actual rectangular UV strip.
        # Check complete circular coverage at both axial ends and full area.
        axis=face.Surface.Axis.normalize()
        ends=sorted(face.valueAt(umin,v).dot(axis) for v in (vmin,vmax))
        totals=[0.,0.]
        valid=True
        for e in boundary:
            if (e.Curve.TypeId!="Part::GeomCircle" or not _parallel(e.Curve.Axis,axis)
                or abs(e.Curve.Radius-radius)>eps or not _same_axis(face.Surface,e.Curve.Center,axis)):
                valid=False;break
            pos=e.Curve.Center.dot(axis)
            j=min(range(2),key=lambda i:abs(pos-ends[i]))
            if abs(pos-ends[j])>eps:valid=False;break
            totals[j]+=e.Length
        if (not valid or len(face.Edges)-len(boundary)!=2 or width<=tol
            or any(abs(total-radius*theta)>eps for total in totals)
            or abs(face.Area-radius*theta*width)>eps*max(1.,radius*theta*width)):
            if _is_half_turn(theta):
                raise ValueError("Flat Hem requires a simple rectangular bend strip; "
                                 "trimmed or perforated hem bends are not supported.")
            raise ValueError("Zero-radius bend is not a simple rectangular strip. Use a positive radius.")
        # Ordinary bends retain the existing signed included-angle label.
        # A flat hem is explicitly marked -180°, not a signless 0°.
        angle = -180.0 if _is_half_turn(theta) else -(180.0-degrees(theta))
        return [], BendInfo(Part.makeLine(Vector(width,0,0),Vector(0,0,0)),
                            angle, radius)
    def project(point):
        u,v = face.Surface.parameter(point)
        u = min((u-2*pi,u,u+2*pi), key=lambda a: abs(a-min(max(a,umin),umax)))
        x=v-vmin; y=(u-umin)*ba/theta
        if refpos in (UVRef.BOTTOM_RIGHT, UVRef.TOP_RIGHT): x=width-x
        if refpos in (UVRef.TOP_LEFT, UVRef.TOP_RIGHT): y=ba-y
        return Vector(x,y,0)
    flattened=[]
    for edge in boundary:
        typ=edge.Curve.TypeId
        iso = (typ=="Part::GeomLine" or
               typ=="Part::GeomCircle" and _parallel(edge.Curve.Axis,face.Surface.Axis))
        if iso:
            pts=[edge.valueAt(edge.FirstParameter),edge.valueAt(edge.LastParameter)]
        else:
            pts=_points_on_edge(edge, APPROX_TOL / max(1.,ba/(radius*theta)))
        flattened += _make_segments([project(p) for p in pts])
    line=Part.makeLine(Vector(width,ba/2,0),Vector(0,ba/2,0))
    # Match SheetMetal Show Bend Angles: signed included angle.
    angle=(180.0-degrees(theta))*(1 if direction==BendDirection.UP else -1)
    return flattened,BendInfo(line,angle,radius)


def _flat_hem_faces(shape, thickness, root):
    if thickness <= tol:
        return set()
    faces = shape.Faces
    index = {f.hashCode(): i for i, f in enumerate(faces)}
    graph = _tangent_graph(shape)
    skin = _connected_graph(graph, root)
    return {i for i in _outer_bend_faces(faces, graph)
            if _is_half_turn(_bend_theta(faces[i]))
            and abs(faces[i].Surface.Radius - thickness) <= tol
            and not _cut_wall_on_skin(shape, faces, index, i, skin, thickness)}


def _development_thickness(shape, root):
    thickness = EstimateThickness.using_best_method(shape, root)
    # Opposite broad faces in the overlapping part of a closed hem can be
    # 2*t apart. A matching normal thickness edge plus an R=t semicircular
    # exterior bend is stronger evidence for the single sheet thickness.
    normal_edge_t = EstimateThickness.from_normal_edges(shape, root)
    if (normal_edge_t > tol and abs(normal_edge_t - thickness) > tol
            and _flat_hem_faces(shape, normal_edge_t, root)):
        return normal_edge_t
    return thickness


def unfold_skin(shape, root, calculator, thickness=None, recovered=None):
    """Develop the selected skin and collect cut edges and signed bend lines."""
    faces=shape.Faces
    edges=shape.Edges
    if thickness is None:
        thickness = _development_thickness(shape, root)
    graph,sharp=development_graph(shape,root,thickness,recovered)
    physical_count=len(faces)
    faces.extend(patch for patch,_ in (recovered or {}).values())
    if sum(len(x) for x in graph.values())//2 != len(graph)-1:
        raise ValueError("Closed/cyclic sheet skin: create a seam or use a simpler model.")
    seams={edges[j].hashCode() for d in graph.values() for j in d.values()}
    seen={root}
    queue=deque([(root,None,Matrix())])
    projected=[]; bendinfos=[]
    while queue:
        i,parent,before=queue.popleft()
        face=faces[i]
        kind=face.Surface.TypeId
        after=before
        if kind=="Part::GeomCylinder":
            if parent is None:
                raise ValueError("Select a planar sheet face.")
            joint=edges[graph[i][parent]]
            if joint.Curve.TypeId!="Part::GeomLine": raise ValueError("Non-linear bend seam is unsupported.")
            alignment,transform,uv=compute_unbend_transform(face,joint,thickness,calculator)
            cut,bend=unroll_cylinder(face,uv,calculator,thickness,seams)
            projected.extend(e.transformed(before*alignment) for e in cut)
            # Store axial coordinates for a later zero-width slit annotation.
            axis=face.Surface.Axis.normalize()
            bend.axial_start=alignment.multVec(bend.line.valueAt(bend.line.FirstParameter)).dot(axis)
            bend.axial_end=alignment.multVec(bend.line.valueAt(bend.line.LastParameter)).dot(axis)
            bend.line=bend.line.transformed(before*alignment)
            bend.physical_face=face
            bendinfos.append(bend)
            after=before*transform
        elif kind=="Part::GeomPlane":
            if parent is not None:
                j=graph[i][parent]
                if j in sharp:
                    joint=edges[j]
                    transform,angle=sharp_unbend_transform(faces[parent],face,joint)
                    bend=BendInfo(joint.transformed(before),angle,0.0)
                    bend.physical_face=faces[sharp[j]]
                    axis=bend.physical_face.Surface.Axis.normalize()
                    bend.axial_start=joint.valueAt(joint.FirstParameter).dot(axis)
                    bend.axial_end=joint.valueAt(joint.LastParameter).dot(axis)
                    bendinfos.append(bend)
                    after=before*transform
            if i>=physical_count:
                joint=edges[graph[i][parent]]
                boundary=[e for e in face.Edges
                          if e.Curve.TypeId!="Part::GeomLine" or e.common(joint).Length<joint.Length-fuzz]
                if len(boundary)!=len(face.Edges)-1:
                    raise ValueError("Contacting flange: could not identify the recovered sheet seam.")
                projected.extend(e.transformed(after) for e in boundary)
            else:
                projected.extend(e.transformed(after) for e in face.Edges if e.hashCode() not in seams)
        else:
            raise ValueError("Unsupported surface in sheet skin: "+kind)
        for j,n in sorted(graph[i].items(),key=lambda pair:pair[1]):
            if j not in seen:
                seen.add(j); queue.append((j,i,after))
    return projected,bendinfos,thickness,graph


def _as_cut_edges(edges):
    out=[]
    for e in edges:
        if e.Length<=tol: continue
        if e.Curve.TypeId in ("Part::GeomLine","Part::GeomCircle"):
            out.append(e)
        else:
            out.extend(_make_segments(_points_on_edge(e)))
    return out


def make_planar_face(edges):
    """Keep actual circular arcs, and reject open output instead of bad DXF."""
    edges=_as_cut_edges(edges)
    if not edges: raise ValueError("The selected face has no unfoldable outline.")
    wires=[]
    for connected in Part.sortEdges(edges):
        wire=Part.Wire(connected)
        if not wire.isClosed():
            raise ValueError("Unfold outline is not closed. Check the bend/model geometry.")
        wires.append(wire)
    face=Part.makeFace(wires,"Part::FaceMakerBullseye")
    if not face.isValid() or not face.Faces or face.Area<=tol:
        raise ValueError("Invalid 2D projection.")
    return face


def flatten(shape, face_number, return_frame=False):
    if len(shape.Solids)!=1 or not shape.isValid():
        raise ValueError("Select a planar face of one valid sheet-metal solid.")
    faces=shape.Faces
    chosen_index=face_number-1
    if not 0<=chosen_index<len(faces) or faces[chosen_index].Surface.TypeId!="Part::GeomPlane":
        raise ValueError("Select a planar sheet face.")
    chosen=faces[chosen_index]
    # The selected skin is now continuous across both rounded and verified
    # sharp inside joints, even with alternating bend directions.
    calculator = NominalInsideBendAllowanceCalculator()
    thickness = _development_thickness(shape, chosen_index)
    recovered=_hidden_bend_panels(shape,thickness)
    required=set(range(len(faces),len(faces)+len(recovered)))
    try:
        lines,bends,thickness,graph = unfold_skin(shape, chosen_index, calculator, thickness,recovered)
        if required and not required.issubset(graph):
            raise IncompleteDevelopmentError(set(recovered))
        contacts=flange_corner_contacts(shape,thickness)
        owners={owner for _,_,owner in contacts.values()}
        if owners and not owners.issubset(graph):
            # Inside skins of contacting flanges omit the fused extensions.
            # Switch only to a geometrically matching opposite root whose
            # complete skin contains all verified extended outside panels.
            normal=chosen.normalAt(0,0).normalize()
            candidates=[]
            for i,other in enumerate(faces):
                if other.Surface.TypeId!="Part::GeomPlane" or not _opposite_planes(chosen,other,thickness):
                    continue
                try:
                    if chosen.common(other.translated(normal*thickness)).Area < .95*min(chosen.Area,other.Area):
                        continue
                    data=unfold_skin(shape,i,calculator,thickness,recovered)
                    if (owners|required).issubset(data[3]):
                        candidates.append((other,data))
                except (ValueError,RuntimeError):
                    continue
            if len(candidates)!=1:
                raise ValueError("Contacting flange corners: cannot uniquely recover the extended sheet skin. Select a different planar face.")
            other,(lines,bends,thickness,graph)=candidates[0]
            lines,bends=rebase_nominal_inside_outline(lines,bends,chosen,other,thickness)
    except IncompleteDevelopmentError as error:
        # When the folded legs touch, their hidden inner skins are fused.
        # A visible inner base face need not have the same area as its intact
        # opposite skin. Try only a geometrically matching opposite plane,
        # and accept it only if the *entire* sheet can be developed.
        # A recovered skin patch is on the exterior of the hidden panel.
        # An inside root may omit it and also have a missing area in the
        # contacting panel. Switch only to a full, verified opposite skin.
        if required and error.missing & set(recovered):
            normal=chosen.normalAt(0,0).normalize()
            candidates=[]
            for i,other in enumerate(faces):
                if i==chosen_index or other.Surface.TypeId!="Part::GeomPlane" or not _opposite_planes(chosen,other,thickness):
                    continue
                if chosen.common(other.translated(normal*thickness)).Area<.95*min(chosen.Area,other.Area):
                    continue
                try:
                    data=unfold_skin(shape,i,calculator,thickness,recovered)
                    if required.issubset(data[3]):candidates.append((other,data))
                except (ValueError,RuntimeError):continue
            if len(candidates)!=1:
                raise ValueError("Contacting flange: no unique complete opposite sheet skin.") from error
            other,(lines,bends,thickness,graph)=candidates[0]
            lines,bends=rebase_nominal_inside_outline(lines,bends,chosen,other,thickness)
        elif not (error.missing & _flat_hem_faces(shape, thickness, chosen_index)):
            raise
        else:
            normal = chosen.normalAt(0,0).normalize()
            candidates = []
            for i, other in enumerate(faces):
                if i == chosen_index or other.Surface.TypeId != "Part::GeomPlane":
                    continue
                if not _opposite_planes(chosen, other, thickness):
                    continue
                try:
                    if chosen.common(other.translated(normal * thickness)).Area >= .95 * chosen.Area:
                        candidates.append((i, other))
                except Exception:
                    continue
            if len(candidates) != 1:
                raise ValueError("Flat Hem: no unique matching continuous outside sheet face. "
                                 "Select an outside face; opposing or overlapping hems may "
                                 "require a different development method.") from error
            i, other = candidates[0]
            lines,bends,thickness,graph = unfold_skin(shape, i, calculator, thickness)
            if not any(abs(b.angle) == 180.0 for b in bends):
                raise error
            lines,bends = rebase_nominal_inside_outline(lines,bends,chosen,other,thickness)
    normal=chosen.normalAt(0,0).normalize()
    origin=chosen.valueAt(0,0)
    xaxis=chosen.valueAt(1,0)-origin
    align=Placement(origin,Rotation(xaxis,Vector(),normal,"ZXY")).toMatrix().inverse()
    aligned=[e.transformed(align) for e in lines]
    if not aligned: raise ValueError("Empty projection.")
    xmin=min(e.BoundBox.XMin for e in aligned)
    ymin=min(e.BoundBox.YMin for e in aligned)
    zmin=min(e.BoundBox.ZMin for e in aligned)
    shift=Vector(-xmin,-ymin,-zmin)
    transformed=[e.translated(shift) for e in aligned]
    for bend in bends:
        bend.line=bend.line.transformed(align).translated(shift)
    if bends:
        from .slit_geometry import normalize_collapsed
        flat,cuts=normalize_collapsed(transformed,bends,make_planar_face)
        bends[0].collapsed_cuts=cuts
    else:
        flat=make_planar_face(transformed)
    if return_frame:
        # Exactly the same rigid frame as the developed outline, including
        # its translation to the XY origin. Orthographic views share it.
        return flat,bends,thickness,Placement(shift,Rotation()).toMatrix()*align
    return flat,bends,thickness
