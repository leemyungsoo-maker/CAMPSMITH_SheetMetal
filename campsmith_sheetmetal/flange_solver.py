"""CAMPSMITH-specific flange input preparation and independent end reliefs.

Invoke the installed SheetMetal solver in an isolated function namespace.
There are no monkey patches to the installed module or global preferences.
Native Make Wall is GPL-licensed; this adapter calls its existing functions
and ships our own code only.
"""
from types import FunctionType
import Part

TOL=1e-7


def _direction(edge):
    if edge.Curve.TypeId!="Part::GeomLine":
        raise ValueError("Align A/B requires straight selected edges.")
    v=edge.valueAt(edge.LastParameter)-edge.valueAt(edge.FirstParameter)
    if v.Length<TOL:raise ValueError("Selected flange edge is too short.")
    return v.normalize()


def _orient(edge,direction):
    if _direction(edge).dot(direction)>0:
        return edge
    rev=Part.makeLine(edge.valueAt(edge.LastParameter),edge.valueAt(edge.FirstParameter))
    if hasattr(rev,"mapShapes"):
        rev.mapShapes([(edge,rev)],[])
    return rev


def aligned_bend_details(sm,names,shape,radius,angle,flipped,offset,gap1,gap2):
    """Use the first original edge of each parallel family as its A->B axis.

    The physical revolve vector is deliberately NOT reversed: only the
    edge parameterization and trimming order change. Thus the fold direction
    itself stays the same. Do zero-gap preparation per edge so native
    offset-slice parameterization never swaps A/B as a gap is edited.
    """
    main,trimmed,untrimmed=[],[],[]
    families=[]
    for name in names:
        details,_,no_gap=sm.getBendetail([name],shape,radius,angle,flipped,offset,0.,0.)
        if len(details)!=1 or len(no_gap)!=1:
            raise ValueError("Could not resolve the flange reference edge.")
        item=list(details[0])
        raw=item[3]
        axis=_direction(raw)
        representative=next((d for d in families if abs(d.dot(axis))>1.-TOL),None)
        if representative is None:
            representative=axis
            families.append(axis)
        # Align the original reference segment as well as its offset edge.
        # This keeps native inside-cut/extension distances in the same order.
        item[3]=_orient(raw,representative)
        ref=_orient(no_gap[0],representative)
        if ref.Length-gap1-gap2<=TOL:
            raise ValueError("Gap A and Gap B exceed the selected flange edge length.")
        main.append(item)
        untrimmed.append(ref)
        trimmed.append(sm.LineExtend(ref,-gap1,-gap2))
    return main,sm.InsideEdge(trimmed),sm.InsideEdge(untrimmed)


def _isolated(function,**overrides):
    env=dict(function.__globals__)
    env.update(overrides)
    result=FunctionType(function.__code__,env,function.__name__,
                        function.__defaults__,function.__closure__)
    result.__kwdefaults__=function.__kwdefaults__
    return result


def _partial_parallel_face(tools, selected, shape):
    """Recognize a sheet edge truncated by contact with an adjacent flange.

    An unequal opposite edge is accepted only if the paired planar skins
    and their thickness direction agree, and it covers the selected span.
    Never enlarge the selected span into the adjacent flange.
    """
    native=tools.smGetFaceByEdge(selected,shape)
    edge=shape.getElement(tools.getElementFromTNP(selected)) if isinstance(selected,str) else selected
    if not isinstance(edge,Part.Edge) or edge.Curve.TypeId!="Part::GeomLine":
        return native
    faces=shape.ancestorsOfType(edge,Part.Face)
    if len(faces)!=2 or any(f.Surface.TypeId!="Part::GeomPlane" for f in faces):
        return native
    tol=1e-5
    axis=_direction(edge)
    origin=edge.valueAt(edge.FirstParameter)
    candidates=[]
    for side,skin in (faces,faces[::-1]):
        side_normal=side.normalAt(0,0)
        skin_normal=skin.normalAt(0,0)
        if abs(side_normal.dot(skin_normal))>tol:continue
        for opposite in side.Edges:
            if opposite.isSame(edge) or opposite.Curve.TypeId!="Part::GeomLine":continue
            if abs(_direction(opposite).dot(axis))<1-tol:continue
            q=opposite.valueAt(opposite.FirstParameter)-origin
            shift=q-axis*q.dot(axis)
            thickness=shift.Length
            if thickness<tol or (shift / thickness).dot(skin_normal)>-1+tol:continue
            if native[0] is not None and native[1]<=thickness+tol:continue
            # The paired line must terminate in the opposite sheet skin,
            # not a coplanar seam, perpendicular wall or arbitrary edge.
            others=[f for f in shape.ancestorsOfType(opposite,Part.Face) if not f.isSame(side)]
            if len(others)!=1 or others[0].Surface.TypeId!="Part::GeomPlane":continue
            if others[0].normalAt(0,0).dot(skin_normal)>-1+tol:continue
            lo,hi=sorted((q.dot(axis),(opposite.valueAt(opposite.LastParameter)-origin).dot(axis)))
            if min(hi,edge.Length)-max(lo,0.)<tol:continue
            # A translated skin must coincide with the other skin over an
            # appreciable area, independently confirming local thickness.
            translated=skin.copy()
            translated.translate(shift)
            if translated.common(others[0]).Area<min(skin.Area,others[0].Area)*.8:continue
            candidates.append((thickness,side,shift,lo<=tol and hi>=edge.Length-tol))
    if not candidates:return native
    thickness,side,shift,covers=min(candidates,key=lambda c:(c[0],not c[3]))
    if not covers:
        raise ValueError("Selected edge extends into a contacting flange. Select the exposed shorter sheet edge.")
    return side,thickness,shift.normalize()


class _NativeAdapter:
    def __init__(self, original, **overrides):
        self._original=original
        self.__dict__.update(overrides)
    def __getattr__(self,name):
        return getattr(self._original,name)


def _inside_slice_edge(item,offset):
    """Find the actual offset segment of the selected edge, not slice[0].

    A partial Material Inside flange splits the parent skin's slice into
    several disconnected (or touching) straight edges. The native first
    segment may be on a different part of the same sheet. Match collinearity
    and positive axial overlap in sheet coordinates instead.
    """
    face,_,_,raw,_,_,_,normal,_,_=item
    start=raw.valueAt(raw.FirstParameter)
    distance=start.dot(normal)
    wires=face.slice(normal,distance+offset)
    # Preserve the native approach for nonplanar skins (e.g. cylindrical
    # tangent faces). In the planar case the translated reference is exact.
    if face.Surface.TypeId!="Part::GeomPlane" or raw.Curve.TypeId!="Part::GeomLine":
        if not wires or not wires[0].Edges:
            raise ValueError("Inside offset does not intersect the selected sheet face.")
        return wires[0].Edges[0]
    axis=_direction(raw)
    origin=start+normal*offset
    tol=1e-5
    matches=[]
    for wire in wires:
        for edge in wire.Edges:
            if edge.Curve.TypeId!="Part::GeomLine" or edge.Length<=TOL:continue
            if abs(_direction(edge).dot(axis))<1-TOL:continue
            a=edge.valueAt(edge.FirstParameter)-origin
            b=edge.valueAt(edge.LastParameter)-origin
            if max((a-axis*a.dot(axis)).Length,(b-axis*b.dot(axis)).Length)>tol:continue
            lo,hi=sorted((a.dot(axis),b.dot(axis)))
            overlap=min(hi,raw.Length)-max(lo,0.)
            if overlap>tol:matches.append((edge,lo,hi))
    if not matches:
        raise ValueError("Inside offset does not intersect the selected flange edge span.")
    if len(matches)>1:
        # A real cutout or interruption across the bend cannot safely be
        # treated as a continuous bend. Do not use an unrelated segment.
        raise ValueError("Inside offset crosses multiple segments of the selected flange edge. Select an uninterrupted edge or adjust the offset.")
    return matches[0][0]


def _bend_details_with_inside_slice(sm,native,names,shape,radius,angle,flipped,offset,gap1,gap2):
    if offset>=0:return native(names,shape,radius,angle,flipped,offset,gap1,gap2)
    main,trimmed,untrimmed=[],[],[]
    for name in names:
        # Resolve the real selected edge and physical bend orientation using
        # native preparation, before asking for an inward offset slice.
        details,_,_=native([name],shape,radius,angle,flipped,0.,0.,0.)
        if len(details)!=1:raise ValueError("Could not resolve the selected flange edge.")
        item=details[0]
        ref=_inside_slice_edge(item,offset)
        if gap1!=gap2:ref=sm.CheckEdgeFlip(ref,item[3])
        if ref.Length-gap1-gap2<=TOL:
            raise ValueError("Gap A and Gap B exceed the selected flange edge length.")
        main.append(item)
        untrimmed.append(ref)
        trimmed.append(sm.LineExtend(ref,-gap1,-gap2))
    return main,sm.InsideEdge(trimmed),sm.InsideEdge(untrimmed)


def flange_native(sm):
    """Isolate the additional edge recognition from installed SheetMetal."""
    tools=sm.SheetMetalTools
    local_tools=_NativeAdapter(tools,smGetFaceByEdge=lambda edge,shape:_partial_parallel_face(tools,edge,shape))
    local_edge=_isolated(sm.smEdge,SheetMetalTools=local_tools)
    local_details=_isolated(sm.getBendetail,smEdge=local_edge)
    return _NativeAdapter(sm,SheetMetalTools=local_tools,
                          getBendetail=lambda *args:_bend_details_with_inside_slice(sm,local_details,*args))


def _add_end_reliefs(sm,result,main,edges,auto_gaps,parameters):
    """Cut missing native reliefs at the bend-end with no change to its gap.

    The relief enters from the unbent part of the parent sheet. Intersect
    every cutter with the exact parent planar skin extruded by the sheet
    thickness: a touching cover flange on the other side is not removed.
    A true free edge outside the panel has no material to notch.
    """
    if not main:return result
    relief_width=parameters["reliefW"]
    relief_depth=parameters["reliefD"]
    if parameters["UseReliefFactor"]:
        # Thickness is uniform by the native solver's sheet-metal contract.
        relief_width=relief_depth=main[0][2]*parameters["ReliefFactor"]
    if relief_width<=TOL or relief_depth<=TOL:return result
    requested=(parameters["gap1"],parameters["gap2"])
    threshold=parameters["minReliefgap"]
    cutters=[]
    for i,(item,edge) in enumerate(zip(main,edges)):
        face,_,thickness,_,_,_,thickness_dir,face_dir,_,_=item
        # The already generated bend starts/ends at the prepared edge plus
        # any extra automatic miter gap. Native round/rectangular cutters
        # use the same shape, width and depth as an ordinary positive gap.
        extra_a,extra_b=auto_gaps[0][i],auto_gaps[1][i]
        parent=face.extrude(thickness_dir*thickness)
        for end,gap in enumerate(requested):
            if gap>threshold:continue  # the native solver already cut it
            position=extra_a-relief_width if end==0 else edge.Length-extra_b
            cutter=sm.smMakeReliefFace(edge,face_dir*-1,position,relief_width,
                                      relief_depth,parameters["reliefType"],op="CSMR")
            cutter=cutter.extrude(thickness_dir*thickness).common(parent)
            if cutter.isNull() or cutter.Volume<TOL:continue
            # Cut only real parent-panel material. Never remove a neighboring
            # touching flange or fill an existing cut.
            if result.common(cutter).Volume>TOL:
                cutters.append(cutter)
    for cutter in cutters:
        result=result.cut(cutter)
        if result.isNull() or not result.isValid() or len(result.Solids)!=1:
            raise ValueError("End relief would invalidate the flange. Reduce relief width or depth.")
    return result


def execute_flange(sm,obj,target):
    """Run the native feature while locally controlling bend preparation."""
    align=bool(getattr(obj,"AlignABDirections",False))
    all_relief=bool(getattr(obj,"ReliefAllEnds",False) and obj.ReliefCuts)
    sm=flange_native(sm)
    # smBend's first positional argument is thickness; all remaining values
    # are supplied by native execute. Bind defaults to keep a clear API check.
    import inspect
    signature=inspect.signature(sm.smBend)
    required={"bendR","BendType","selFaceNames","MainObject","gap1","gap2","minReliefgap","reliefW",
              "reliefD","UseReliefFactor","ReliefFactor","reliefType","automiter"}
    if not required.issubset(signature.parameters):
        raise ValueError("Installed SheetMetal bend API is incompatible with CAMPSMITH Flange.")
    def controlled(*args,**kwargs):
        bound=signature.bind(*args,**kwargs);bound.apply_defaults()
        parameters=bound.arguments
        # Zero radius makes Thickness Outside and Material Outside identical
        # geometrically. Native Thickness Outside nevertheless requests an
        # inward cut extruded by -offset=0, which OCC rejects. Normalize only
        # the effective solver argument; preserve the stored wall position
        # and restore its ordinary positive-radius meaning on recompute.
        if parameters["BendType"]=="Thickness Outside" and parameters["bendR"]==0.:
            parameters["BendType"]="Material Outside"
        captured={}
        def prepare(names,shape,radius,angle,flip,offset,g1,g2):
            if align:
                data=aligned_bend_details(sm,names,shape,radius,angle,flip,offset,g1,g2)
            else:
                data=sm.getBendetail(names,shape,radius,angle,flip,offset,g1,g2)
            captured["main"],captured["edges"],_=data
            return data
        def miter(*a,**kw):
            data=sm.smMiter(*a,**kw)
            captured["auto_gaps"]=(data[2],data[3])
            return data
        native=_isolated(sm.smBend,getBendetail=prepare,smMiter=miter)
        result,faces=native(*bound.args,**bound.kwargs)
        if all_relief:
            main=captured.get("main",[])
            edges=captured.get("edges",[])
            if len(main)!=len(edges) or not main:
                raise ValueError("Could not resolve native flange ends for relief.")
            auto_gaps=captured.get("auto_gaps",([0.]*len(main),[0.]*len(main)))
            result=_add_end_reliefs(sm,result,main,edges,auto_gaps,parameters)
        return result,faces
    execute=_isolated(sm.SMBendWall.execute,smBend=controlled,SheetMetalTools=sm.SheetMetalTools)
    execute(obj.Proxy,target)
