"""Synthetic regression tests for the linked native Multi-Body Pocket."""
import sys
import math
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import FreeCAD as App, Part, Sketcher
from FreeCAD import Vector as V
from campsmith_sheetmetal.multi_pocket import create_multi_pocket, _check_binding
from campsmith_sheetmetal.sharp_fold import fold_shape
from campsmith_sheetmetal.feature import create_feature

TOL=1e-5
def plate(doc,name,position=V(),parent=None,shape=None):
    body=doc.addObject("PartDesign::Body",name)
    if parent:parent.addObject(body)
    body.Placement.Base=position
    base=body.newObject("PartDesign::FeaturePython","Plate")
    base.Shape=shape if shape is not None else Part.makeBox(100,50,2)
    return body,base

def ok(p,volume,removed):
    assert p.Shape.isValid() and len(p.Shape.Solids)==1 and 'Invalid' not in p.State
    assert abs(p.Shape.Volume-(volume-removed))<TOL,(p.Shape.Volume,volume-removed)

doc=App.newDocument("MultiPocket")
doc.UndoMode=1
doc.openTransaction("Setup")
masterpart=doc.addObject("App::Part","MasterPart")
masterpart.Placement.Base=V(10,5,0)
master=doc.addObject("PartDesign::Body","Master")
masterpart.addObject(master)
master.Placement.Base=V(0,0,5)
sk=master.newObject("Sketcher::SketchObject","Holes")
sk.addGeometry(Part.Circle(V(20,20,0),V(0,0,1),2),False)
# A construction line must not become part of a Pocket profile.
sk.addGeometry(Part.LineSegment(V(0,0,0),V(4,0,0)),True)
b1,t1=plate(doc,"First")
parent=doc.addObject("App::Part","TargetPart")
parent.Placement.Base=V(100,50,0)
parent.Placement.Rotation=App.Rotation(V(0,0,1),180)
b2,t2=plate(doc,"Second",V(0,0,10),parent)
b3,t3=plate(doc,"Untouched",V(200,0,0))
doc.recompute();doc.commitTransaction()
p1,p2=create_multi_pocket(sk,[b1,b2,b1])
assert b1.Tip==p1 and b2.Tip==p2 and b3.Tip==t3
assert p1.BaseFeature==t1 and p2.BaseFeature==t2
assert p1.Profile[0].TypeId=="PartDesign::ShapeBinder"
for p in (p1,p2):
    _check_binding(sk,p.Profile[0]);ok(p,10000,math.pi*4*2)
names=[p.Name for p in (p1,p2)]
doc.undo();doc.recompute()
assert b1.Tip==t1 and b2.Tip==t2 and not any(doc.getObject(n) for n in names)
doc.redo();doc.recompute()
p1,p2=[doc.getObject(n) for n in names]
assert b1.Tip==p1 and b2.Tip==p2
# Original geometry and hierarchical placement updates all target features.
sk.delGeometry(0)
sk.addGeometry(Part.Circle(V(20,20,0),V(0,0,1),3),False)
master.Placement.Base=V(3,0,5)
parent.Placement.Base=V(105,50,0)
doc.recompute()
for p in (p1,p2):
    _check_binding(sk,p.Profile[0]);ok(p,10000,math.pi*9*2)
with TemporaryDirectory() as folder:
    path=str(Path(folder)/"MultiPocket.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc=App.openDocument(path)
    sk=doc.getObject("Holes")
    p1,p2=[doc.getObject(n) for n in names]
    sk.delGeometry(1)
    sk.addGeometry(Part.Circle(V(20,20,0),V(0,0,1),4),False)
    doc.recompute()
    for p in (p1,p2):
        _check_binding(sk,p.Profile[0]);ok(p,10000,math.pi*16*2)
    App.closeDocument(doc.Name)

# Closed slot and rectangle: native Pocket works for noncircular profiles.
doc=App.newDocument("MixedProfiles")
sk=doc.addObject("Sketcher::SketchObject","Master")
sk.addGeometry([
    Part.LineSegment(V(20,18,0),V(30,18,0)),
    Part.Arc(V(30,18,0),V(32,20,0),V(30,22,0)),
    Part.LineSegment(V(30,22,0),V(20,22,0)),
    Part.Arc(V(20,22,0),V(18,20,0),V(20,18,0)),
    Part.LineSegment(V(40,10,0),V(45,10,0)),
    Part.LineSegment(V(45,10,0),V(45,15,0)),
    Part.LineSegment(V(45,15,0),V(40,15,0)),
    Part.LineSegment(V(40,15,0),V(40,10,0)),
],False)
b,t=plate(doc,"Plate")
doc.recompute()
p,=create_multi_pocket(sk,[b])
ok(p,10000,(40+math.pi*4+25)*2)
App.closeDocument(doc.Name)

# Batch rollback with or without undo recording.
for undo in (0,1):
    doc=App.newDocument("Rollback")
    doc.UndoMode=undo
    doc.openTransaction("Setup")
    sk=doc.addObject("Sketcher::SketchObject","Master")
    sk.addGeometry(Part.Circle(V(20,20,0),V(0,0,1),2),False)
    good,tip=plate(doc,"Good")
    bad,badtip=plate(doc,"Bad",V(300,0,0))
    doc.recompute();doc.commitTransaction()
    before={o.Name for o in doc.Objects}
    try:create_multi_pocket(sk,[good,bad])
    except ValueError:pass
    else:raise AssertionError("A non-intersecting target was accepted")
    assert {o.Name for o in doc.Objects}==before
    assert good.Tip==tip and bad.Tip==badtip
    sk.addGeometry(Part.LineSegment(V(0,0,0),V(10,0,0)),False)
    doc.recompute()
    try:create_multi_pocket(sk,[good])
    except ValueError:pass
    else:raise AssertionError("An open sketch was accepted")
    App.closeDocument(doc.Name)

# Folded plates: native Pocket feeds the existing Nominal Unfold feature.
doc=App.newDocument("FoldedPocket")
source=Part.makeBox(100,50,2)
folded=fold_shape(source,6,Part.makeLine(V(80,-5,2),V(80,55,2)),90,False,True)
b,t=plate(doc,"Folded",shape=folded)
b2,t2=plate(doc,"Flat",V(0,0,-5))
sk=doc.addObject("Sketcher::SketchObject","Master")
sk.Placement.Base=V(0,0,5)
sk.addGeometry(Part.Circle(V(30,20,0),V(0,0,1),2),False)
doc.recompute()
p,q=create_multi_pocket(sk,[b,b2])
i=next(i for i,f in enumerate(b.Shape.Faces,1)
       if f.Surface.TypeId=="Part::GeomPlane" and f.normalAt(0,0).z>.999 and f.Area>1000)
u=create_feature(doc,b,"Face"+str(i),False,2.,2.,True,20.)
assert u.UpdateStatus=="Up to date",u.UpdateStatus
def radii(u):
    return [g.Radius for g in u.CutSketch.Geometry if isinstance(g,Part.Circle)]
assert any(abs(r-2)<TOL for r in radii(u)),radii(u)
sk.delGeometry(0)
sk.addGeometry(Part.Circle(V(30,20,0),V(0,0,1),3),False)
doc.recompute()
assert u.UpdateStatus=="Up to date",u.UpdateStatus
assert any(abs(r-3)<TOL for r in radii(u)),radii(u)
assert u.ViewSketch.GeometryCount and u.HiddenViewSketch.GeometryCount
App.closeDocument(doc.Name)
print("Multi-Body Pocket regression tests passed.")

# Interactive preview: invalid one-side settings are recoverable and the same
# native features are reused. Cancel restores every original object and Tip.
from campsmith_sheetmetal.multi_pocket import MultiPocketSession
for undo in (0,1):
    doc=App.newDocument("PreviewOptions")
    doc.UndoMode=undo
    doc.openTransaction("Setup")
    sk=doc.addObject("Sketcher::SketchObject","Master")
    sk.Placement.Base=V(0,0,5)
    sk.addGeometry(Part.Circle(V(20,20,0),V(0,0,1),2),False)
    low,t1=plate(doc,"Low",V(0,0,3))
    high,t2=plate(doc,"High",V(0,0,5))
    doc.recompute();doc.commitTransaction()
    before={o.Name for o in doc.Objects}
    session=MultiPocketSession(sk,[low,high])
    ids=[p.Name for p in session.pockets]
    try:session.update(direction="One side")
    except ValueError:pass
    else:raise AssertionError("One-sided cut unexpectedly reached both plates")
    assert not session.valid
    session.update(direction="Symmetric")
    for p in session.pockets:ok(p,10000,math.pi*4*2)
    session.update(direction="Two sides",mode="Length",length=1.,length2=1.5)
    for p in session.pockets:assert 0<10000-p.Shape.Volume<math.pi*4*2
    assert sorted(round(10000-p.Shape.Volume,5) for p in session.pockets)==sorted([round(math.pi*4,5),round(math.pi*4*1.5,5)])
    assert [p.Name for p in session.pockets]==ids
    session.cancel()
    assert {o.Name for o in doc.Objects}==before and low.Tip==t1 and high.Tip==t2
    p,=create_multi_pocket(sk,[low],direction="One side",mode="Length",length=1.)
    ok(p,10000,math.pi*4)
    q,=create_multi_pocket(sk,[high],direction="One side",mode="Length",length=1.5,reversed=True)
    ok(q,10000,math.pi*4*1.5)
    assert not p.Refine and not q.Refine
    App.closeDocument(doc.Name)
print("Multi-Body Pocket preview/option regression tests passed.")
