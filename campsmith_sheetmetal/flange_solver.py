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
    if not align and not all_relief:
        return sm.SMBendWall.execute(obj.Proxy,target)
    # smBend's first positional argument is thickness; all remaining values
    # are supplied by native execute. Bind defaults to keep a clear API check.
    import inspect
    signature=inspect.signature(sm.smBend)
    required={"selFaceNames","MainObject","gap1","gap2","minReliefgap","reliefW",
              "reliefD","UseReliefFactor","ReliefFactor","reliefType","automiter"}
    if not required.issubset(signature.parameters):
        raise ValueError("Installed SheetMetal bend API is incompatible with CAMPSMITH Flange.")
    def controlled(*args,**kwargs):
        bound=signature.bind(*args,**kwargs);bound.apply_defaults()
        parameters=bound.arguments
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
        result,faces=native(*args,**kwargs)
        if all_relief:
            main=captured.get("main",[])
            edges=captured.get("edges",[])
            if len(main)!=len(edges) or not main:
                raise ValueError("Could not resolve native flange ends for relief.")
            auto_gaps=captured.get("auto_gaps",([0.]*len(main),[0.]*len(main)))
            result=_add_end_reliefs(sm,result,main,edges,auto_gaps,parameters)
        return result,faces
    execute=_isolated(sm.SMBendWall.execute,smBend=controlled)
    execute(obj.Proxy,target)
