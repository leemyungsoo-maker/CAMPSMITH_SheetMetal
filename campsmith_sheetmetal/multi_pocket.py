"""Multi-Body Pocket using independent native Part Design features.

A shared source sketch is referenced by one native ShapeBinder in each
target Body, then pocketed using shared native parameters. The construction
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


def _enum(obj,prop,value):
    """Resolve the native enum by spelling, allowing minor version variations."""
    normalize=lambda s:"".join(c for c in s.lower() if c.isalnum())
    wanted=normalize(value)
    options=obj.getEnumerationsOfProperty(prop)
    match=next((v for v in options if normalize(v)==wanted),None)
    if match is None:raise ValueError("This FreeCAD version does not support "+prop+": "+value+".")
    setattr(obj,prop,match)


def _apply_options(pocket,*,start="Profile plane",offset=0.,direction="Symmetric",
                   mode="ThroughAll",length=5.,mode2=None,length2=5.,reversed=False):
    import math
    if start not in ("Profile plane","Offset") or direction not in ("One side","Two sides","Symmetric"):
        raise ValueError("Unsupported Pocket start or direction.")
    mode2=mode if mode2 is None else mode2
    if mode not in ("Length","ThroughAll") or mode2 not in ("Length","ThroughAll"):
        raise ValueError("Unsupported Pocket type.")
    if not all(math.isfinite(x) for x in (offset,length,length2)) or min(length,length2)<=0:
        raise ValueError("Pocket lengths must be positive and finite.")
    props=pocket.PropertiesList
    if "StartType" in props and "StartOffset" in props:
        _enum(pocket,"StartType",start)
        pocket.StartOffset=offset if start=="Offset" else 0.
    elif start=="Offset" and abs(offset)>1e-9:
        raise ValueError("Start Offset requires a FreeCAD version with native Pocket start offsets.")
    # Native SideType replaces the deprecated Midplane property on newer builds.
    # Do not write Midplane on those builds: it can override SideType.
    if "SideType" in props:
        _enum(pocket,"SideType",direction)
        _enum(pocket,"Type",mode)
        if "Type2" in props:_enum(pocket,"Type2",mode2)
        elif direction=="Two sides" and mode!=mode2:
            raise ValueError("Independent side types require a newer FreeCAD version.")
    else:
        if direction=="Two sides":
            if mode==mode2=="Length":_enum(pocket,"Type","TwoLengths");pocket.Midplane=False
            elif mode==mode2=="ThroughAll":_enum(pocket,"Type","ThroughAll");pocket.Midplane=True
            else:raise ValueError("Independent side types require a newer FreeCAD version.")
        else:
            _enum(pocket,"Type",mode)
            pocket.Midplane=direction=="Symmetric"
    pocket.Length=length
    pocket.Length2=length2
    pocket.Reversed=bool(reversed) if direction!="Symmetric" else False
    if "Refine" in props:pocket.Refine=False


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


class MultiPocketSession:
    """A single native-feature transaction shared by the live preview and OK.

    An invalid setting is recoverable: update again or cancel. Cancel restores
    the original Tips, visibility and document even if UndoMode is disabled.
    """
    def __init__(self,sketch,targets):
        if sketch is None:raise ValueError("Select one master sketch and one or more target Bodies.")
        self.sketch=sketch
        self.doc=doc=sketch.Document
        if _pending_transaction(doc):
            raise ValueError("Finish the current document operation before running Multi-Body Pocket.")
        doc.recompute()
        _valid_profile(sketch)
        targets=list(dict.fromkeys(targets))
        if not targets:raise ValueError("Select at least one target Body.")
        self.plans=[]
        for body in targets:
            if body.Document!=doc:raise ValueError("All targets must be in the master's document.")
            if body in _path(sketch):
                raise ValueError("The master sketch must be outside target Body "+body.Label+".")
            tip=_get_tip(body)
            if body in sketch.OutListRecursive:
                raise ValueError("The master sketch/container depends on target Body "+body.Label+
                                 ". Use an independent master sketch.")
            self.plans.append((body,tip,float(tip.Shape.Volume)))
        affected=[sketch]+targets+[o for body,_,_ in self.plans for o in body.Group]
        self.visibility=_remember_visibility(affected)
        self.appearances={tip.Name:_remember_appearance(tip) for _,tip,_ in self.plans}
        self.created=[]
        self.pockets=[]
        self.binders=[]
        self.active=False
        self.valid=False
        try:
            doc.openTransaction("CAMPSMITH Multi-Body Pocket")
            self.active=True
            for body,tip,volume in self.plans:
                # TraceSupport tracks nested global placements and supports
                # undo/redo of a batch of new native features in one transaction.
                binder=body.newObject("PartDesign::ShapeBinder","CSMMultiPocketBinder")
                self.created.append(binder.Name)
                self.binders.append(binder)
                binder.Label=sketch.Label+" (Pocket reference)"
                binder.Support=[(sketch,[""])]
                binder.TraceSupport=True
                doc.recompute()
                _check_binding(sketch,binder)
                pocket=body.newObject("PartDesign::Pocket","CSMMultiPocket")
                self.created.append(pocket.Name)
                self.pockets.append(pocket)
                pocket.Label=sketch.Label+" - Pocket"
                pocket.Profile=binder
                # Establish a valid native baseline before creating another
                # binder: a distinct target may depend on a previous Body.
                _apply_options(pocket)
                doc.recompute()
                if pocket.BaseFeature!=tip or body.Tip!=pocket:
                    raise ValueError("Pocket did not use the current solid Tip of "+body.Label+".")
            self._show_preview(False)
        except Exception:
            self.cancel()
            raise

    def _show_preview(self,valid):
        if not App.GuiUp:return
        if not valid:_restore_visibility(self.doc,self.visibility)
        for (body,tip,_),binder,pocket in zip(self.plans,self.binders,self.pockets):
            binder.ViewObject.Visibility=False
            if valid:
                _restore_appearance(pocket,self.appearances[tip.Name])
                tip.ViewObject.Visibility=False
                pocket.ViewObject.Visibility=self.visibility.get(body.Name,True)
            else:pocket.ViewObject.Visibility=False
        if valid:self.sketch.ViewObject.Visibility=False

    def update(self,**options):
        if not self.active:raise RuntimeError("Multi-Body Pocket is no longer active.")
        self.valid=False
        try:
            for pocket in self.pockets:_apply_options(pocket,**options)
            self.doc.recompute()
            for (body,tip,volume),pocket in zip(self.plans,self.pockets):
                if pocket.BaseFeature!=tip or body.Tip!=pocket:
                    raise ValueError("Pocket did not use the current solid Tip of "+body.Label+".")
                if ('Invalid' in pocket.State or pocket.Shape.isNull() or not pocket.Shape.isValid()
                        or len(pocket.Shape.Solids)!=1):
                    raise ValueError("Pocket failed in "+body.Label+". Check the profile, direction and depth.")
                if volume-pocket.Shape.Volume<=max(1e-7,volume*1e-10):
                    raise ValueError("The master sketch does not remove material from "+body.Label+
                                     ". Check the start, direction and depth.")
            self._show_preview(True)
            self.valid=True
        except Exception:
            self._show_preview(False)
            raise

    def commit(self):
        if not self.active or not self.valid:raise ValueError("A valid preview is required.")
        self.doc.commitTransaction()
        self.active=False
        return list(self.pockets)

    def cancel(self):
        if not self.active:return
        self.active=False
        self.doc.abortTransaction()
        # Undo may be disabled; remove any partially created native features.
        for name in reversed(self.created):
            if self.doc.getObject(name) is not None:self.doc.removeObject(name)
        for body,tip,_ in self.plans:
            if body.Tip!=tip:body.Tip=tip
        self.doc.recompute()
        _restore_visibility(self.doc,self.visibility)


def create_multi_pocket(sketch,targets,**options):
    """Create linked native Pockets atomically; API default remains symmetric ThroughAll."""
    session=MultiPocketSession(sketch,targets)
    try:
        session.update(**options)
        return session.commit()
    except Exception:
        session.cancel()
        raise
