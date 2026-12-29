"""Multi-Body Pocket using independent native Part Design features.

A shared source sketch is referenced by one native ShapeBinder in each
target Body, then pocketed through all in both directions. The construction
stays parametric and does not merge the Bodies.
"""
import FreeCAD as App
import Part


def _parent(obj):
    try:return obj.getParentGeoFeatureGroup()
    except AttributeError:return None


def _path(obj):
    """From an object up to its outermost geometric container."""
    path=[]
    while obj is not None and obj not in path:
        path.append(obj)
        obj=_parent(obj)
    return path


def _shape_in_world(obj):
    # Shape includes object's Placement, but not its containing Body/Part.
    parent_placement=obj.getGlobalPlacement().multiply(obj.Placement.inverse())
    return obj.Shape.transformed(parent_placement.toMatrix(),True)


def _valid_profile(sketch):
    if sketch is None or sketch.TypeId!="Sketcher::SketchObject":
        raise ValueError("Select exactly one closed-profile master sketch.")
    if 'Invalid' in sketch.State or sketch.Shape.isNull() or not sketch.Shape.Edges:
        raise ValueError("The master sketch is empty or invalid.")
    try:
        wires=[Part.Wire(es) for es in Part.sortEdges(sketch.Shape.Edges)]
        if not wires or any(not w.isClosed() for w in wires):
            raise ValueError("All master-sketch profiles must be closed.")
        profile=Part.makeFace(wires,"Part::FaceMakerBullseye")
        if not profile.isValid() or profile.Area<=1e-8:
            raise ValueError("Master-sketch profiles must form valid nonzero faces.")
    except Exception as exc:
        raise ValueError("Master sketch requires valid closed profiles: "+str(exc)) from exc


def _get_tip(body):
    if getattr(body,"TypeId",None)!="PartDesign::Body":
        raise ValueError("Select Part Design Bodies as the targets.")
    tip=body.Tip
    if tip is None or not hasattr(tip,"Shape") or tip.Shape.isNull():
        raise ValueError("Target "+body.Label+" has no solid Tip.")
    if 'Invalid' in tip.State or 'Invalid' in body.State or len(tip.Shape.Solids)!=1 or not tip.Shape.isValid():
        raise ValueError("Target "+body.Label+" must contain one valid solid.")
    return tip


def _check_binding(sketch,binder):
    if binder.Shape.isNull() or not binder.Shape.isValid() or 'Invalid' in binder.State:
        raise ValueError("Could not bind master sketch in the target Body.")
    a=_shape_in_world(sketch)
    b=_shape_in_world(binder)
    pa,pb=a.BoundBox,b.BoundBox
    vals=lambda p:(p.XMin,p.XMax,p.YMin,p.YMax,p.ZMin,p.ZMax)
    if max(abs(x-y) for x,y in zip(vals(pa),vals(pb)))>1e-4:
        raise ValueError("The linked profile does not match the world placement of the master sketch.")
    # A binder should preserve all profile boundary lengths.
    le1=sum(e.Length for e in a.Edges)
    le2=sum(e.Length for e in b.Edges)
    if abs(le1-le2)>max(1e-5,le1*1e-7):
        raise ValueError("The linked profile does not match the master sketch geometry.")


def _through_all(pocket):
    options=pocket.getEnumerationsOfProperty("Type")
    name=next((opt for opt in options if "".join(c for c in opt.lower() if c.isalnum())=="throughall"),None)
    if name is None:raise ValueError("This FreeCAD version has no Through all Pocket mode.")
    pocket.Type=name
    if "SideType" in pocket.PropertiesList:
        sides=pocket.getEnumerationsOfProperty("SideType")
        side=next((opt for opt in sides if "symmetr" in opt.lower()),None)
        if side is None:raise ValueError("This FreeCAD version has no symmetric Pocket mode.")
        pocket.SideType=side
    elif "Midplane" in pocket.PropertiesList:
        pocket.Midplane=True
    else:
        raise ValueError("This FreeCAD version has no symmetric Pocket option.")
    if "Reversed" in pocket.PropertiesList:pocket.Reversed=False


def _remember_visibility(objects):
    if not App.GuiUp:return {}
    return {obj.Name:bool(obj.ViewObject.Visibility) for obj in objects if obj.ViewObject is not None}


def _restore_visibility(doc,snapshot):
    if not App.GuiUp:return
    # Restore Body/Part parent flags before feature flags.
    names=sorted(snapshot,key=lambda n:0 if getattr(doc.getObject(n),'TypeId',None) in ('PartDesign::Body','App::Part') else 1)
    for n in names:
        obj=doc.getObject(n)
        if obj is not None and obj.ViewObject is not None:
            obj.ViewObject.Visibility=snapshot[n]


def _remember_appearance(obj):
    # Capture the actual visible Tip before newObject() changes the Body Tip.
    # Copy the uniform material rather than face-indexed colors, since Pocket
    # changes topology and the previous face indices no longer correspond.
    if not App.GuiUp:return {}
    view=obj.ViewObject
    if view is None:return {}
    result={}
    for prop in ("ShapeColor","ShapeAppearance","LineColor","PointColor","Transparency",
                 "DisplayMode","LineWidth","PointSize","DrawStyle","Lighting"):
        try:
            value=getattr(view,prop)
            if prop=="ShapeAppearance":
                if len(value)!=1:continue
                value=tuple(value)
            result[prop]=value
        except (AttributeError,RuntimeError):pass
    return result


def _restore_appearance(obj,appearance):
    if not App.GuiUp or obj.ViewObject is None:return
    for prop,value in appearance.items():
        try:setattr(obj.ViewObject,prop,value)
        except (AttributeError,RuntimeError,TypeError,ValueError):
            # Different FreeCAD versions expose different optional display
            # properties; an unavailable one must not prevent valid cutting.
            pass


def _pending_transaction(doc):
    value=getattr(doc,"HasPendingTransaction",False)
    return bool(value() if callable(value) else value)


def create_multi_pocket(sketch,targets):
    """Create one native binder and Pocket in each selected Body atomically.

    Returns the Pocket features, linked to the master sketch and independently
    editable in their respective Bodies. Any failure rolls back the whole set.
    """
    if sketch is None:raise ValueError("Select one master sketch and one or more target Bodies.")
    doc=sketch.Document
    if _pending_transaction(doc):
        raise ValueError("Finish the current document operation before running Multi-Body Pocket.")
    doc.recompute()
    _valid_profile(sketch)
    targets=list(dict.fromkeys(targets))
    if not targets:raise ValueError("Select at least one target Body.")
    plans=[]
    for body in targets:
        if body.Document!=doc:raise ValueError("All targets must be in the master's document.")
        if body in _path(sketch):
            raise ValueError("The master sketch must be outside target Body "+body.Label+".")
        tip=_get_tip(body)
        # A master linked to an entire target Body would depend on the new
        # Pocket via its Tip. Reject this cycle before editing the document.
        if body in sketch.OutListRecursive:
            raise ValueError("The master sketch/container depends on target Body "+body.Label+
                             ". Use an independent master sketch.")
        plans.append((body,tip,float(tip.Shape.Volume)))
    affected=[sketch]+targets+[p[1] for p in plans]
    visibility=_remember_visibility(affected)
    appearances={tip.Name:_remember_appearance(tip) for _,tip,_ in plans}
    created=[]
    result=[]
    begun=False
    try:
        doc.openTransaction("CAMPSMITH Multi-Body Pocket")
        begun=True
        for body,tip,volume in plans:
            # ShapeBinder.TraceSupport tracks nested global placements and,
            # unlike a SubShapeBinder in FreeCAD 1.0, supports undo/redo
            # of a batch of newly created native features in one transaction.
            binder=body.newObject("PartDesign::ShapeBinder","CSMMultiPocketBinder")
            created.append(binder.Name)
            binder.Label=sketch.Label+" (Pocket reference)"
            binder.Support=[(sketch,[""])]
            binder.TraceSupport=True
            doc.recompute()
            _check_binding(sketch,binder)
            pocket=body.newObject("PartDesign::Pocket","CSMMultiPocket")
            created.append(pocket.Name)
            pocket.Label=sketch.Label+" - Pocket"
            pocket.Profile=binder
            _through_all(pocket)
            # Refining a sheet-metal solid merges coincident planar faces
            # across flush flange contacts. Nominal Unfold needs those seams
            # to distinguish the covering and covered flange extensions.
            # Native Pocket remains parametric; do not change global settings.
            if "Refine" in pocket.PropertiesList:pocket.Refine=False
            doc.recompute()
            if pocket.BaseFeature!=tip or body.Tip!=pocket:
                raise ValueError("Pocket did not use the current solid Tip of "+body.Label+".")
            if ('Invalid' in pocket.State or pocket.Shape.isNull() or not pocket.Shape.isValid()
                    or len(pocket.Shape.Solids)!=1):
                raise ValueError("Pocket failed in "+body.Label+". Check the profile and resulting solid.")
            if volume-pocket.Shape.Volume<=max(1e-7,volume*1e-10):
                raise ValueError("The master sketch does not remove material from "+body.Label+". Check its position.")
            if App.GuiUp:
                # Native Pocket features remain independent; keep the target
                # Body's original show/hide flag, hide its inputs.
                _restore_appearance(pocket,appearances[tip.Name])
                tip.ViewObject.Visibility=False
                binder.ViewObject.Visibility=False
                pocket.ViewObject.Visibility=visibility.get(body.Name,True)
            result.append(pocket)
        if App.GuiUp:sketch.ViewObject.Visibility=False
        doc.commitTransaction()
        begun=False
        return result
    except Exception:
        if begun:
            doc.abortTransaction()
        # Undo may be disabled; ensure there is no partially created set.
        for name in reversed(created):
            if doc.getObject(name) is not None:
                doc.removeObject(name)
        for body,tip,*_ in plans:
            if body.Tip!=tip:body.Tip=tip
        doc.recompute()
        _restore_visibility(doc,visibility)
        raise
