"""Read SheetMetal's actual first-bend A/B parameter direction, for display only.

No model edits, trial features, global solver patches or saved marker objects.
"""
import math
from .flange import upstream, _parent_matrix


def _reference_offset(obj, sm, thickness):
    # Match the offset calculation in SheetMetal 0.8.31 SMBendWall.execute.
    # It does not store the effective offset when a reference face is used.
    source,names=obj.baseObject
    sm_face,ref_edge,thk_face=sm.GetSMComparisonFace(source,names[0])
    ref_obj,ref_names=obj.OffsetFaceReference
    if "Plane" in ref_obj.TypeId:
        ref_face=sm.SheetMetalTools.smConvertPlaneToFace(ref_obj.Shape)
    else:
        ref_face=ref_obj.Shape.getElement(ref_names[0])
    angle=sm.relatAngleCalc(thk_face,ref_edge,ref_face,sm_face)
    if obj.invert:angle=180-angle
    if obj.SupplAngleRef:angle=180-angle
    try:angle=angle[0]
    except (TypeError,IndexError):pass
    rad=math.radians(angle)
    half=math.radians((180-angle)/2)
    radius=obj.radius.Value
    mode=obj.OffsetType
    if mode=="Material Outside":
        dist=0.
    else:
        dist=(radius+thickness)*math.sqrt(2-2*math.cos(rad))/2/math.sin(half)
        comp=math.radians(90-angle)
        if mode=="Thickness Outside":dist-=thickness/math.cos(comp)
        elif mode=="Offset":dist-=(thickness+obj.OffsetTypeOffset.Value)/math.cos(comp)
        if obj.invert:dist+=math.sin(comp)*thickness/math.cos(comp)
    return sm.offsetFaceDistance(sm_face,ref_face,ref_edge,thk_face)-dist


def _bend_offset(obj,sm,shape,names):
    kind=obj.BendType
    if kind=="Material Outside":return 0.
    if kind=="Thickness Outside":return -obj.radius.Value
    _,thickness,_=sm.SheetMetalTools.smGetFaceByEdge(names[0],shape)
    if kind=="Material Inside":return -(thickness+obj.radius.Value)
    if kind=="Offset":
        if obj.OffsetFaceReference:
            return _reference_offset(obj,sm,thickness)
        return obj.offset.Value
    raise ValueError("Unsupported flange bend type.")


def flange_offset_endpoints(obj,world=True,purpose="current"):
    """Return [(subelement, A, B)] on untrimmed reference edges.

    Using first/last *parameter* rather than Vertexes order is critical:
    reversed OCC edges can enumerate their vertices in a different order.
    Read the native prepared edges (including inside-offset slice orientation
    and multi-edge trimming) used by smMakeFace, where gap1/extend1 are A.
    """
    from .flange_solver import flange_native
    sm=flange_native(upstream())
    base,names=obj.baseObject
    if base is None or not names:return []
    shape=base.Shape.copy()
    offset=_bend_offset(obj,sm,shape,names)
    gap1,gap2=obj.gap1.Value,obj.gap2.Value
    # Native negative-offset slices only align their direction to the
    # selected edge when the two gaps differ. For Gap controls, anticipate
    # that asymmetric branch, even before the user changes a zero gap.
    # nextafter is passed to a read-only geometric query, never the model.
    if purpose=="gap" and offset<0 and gap1==gap2:
        gap1=math.nextafter(gap1,math.inf)
    if bool(getattr(obj,"AlignABDirections",False)):
        from .flange_solver import aligned_bend_details
        main,trimmed,_=aligned_bend_details(sm,names,shape,obj.radius.Value,obj.angle.Value,
                                         obj.invert,offset,obj.gap1.Value,obj.gap2.Value)
    else:
        main,trimmed,_=sm.getBendetail(names,shape,obj.radius.Value,obj.angle.Value,
                                     obj.invert,offset,gap1,gap2)
    if len(main)!=len(names) or len(trimmed)!=len(names):
        raise ValueError("Flange edge direction could not be resolved.")
    transform=_parent_matrix(base) if world else None
    result=[]
    for name,details,edge in zip(names,main,trimmed):
        raw=details[3]  # original length edge, before any offset/gap
        if raw.Curve.TypeId!="Part::GeomLine" or edge.Curve.TypeId!="Part::GeomLine":
            continue
        a=raw.valueAt(raw.FirstParameter)
        b=raw.valueAt(raw.LastParameter)
        direction=edge.valueAt(edge.LastParameter)-edge.valueAt(edge.FirstParameter)
        original=b-a
        if original.Length<1e-7 or direction.Length<1e-7:
            continue
        if abs(original.normalize().dot(direction.normalize()))<1.-1e-7:
            continue
        if original.dot(direction)<0:a,b=b,a
        if transform is not None:
            a,b=transform.multVec(a),transform.multVec(b)
        result.append((name,a,b))
    return result
