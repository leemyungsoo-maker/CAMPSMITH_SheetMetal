"""Native Sketcher solver regressions for the three hole-pattern modes."""
import math,sys
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import FreeCAD as App, Part, Sketcher
from campsmith_sheetmetal.hole_pattern import create_hole_pattern, classify, allocate_segments
from campsmith_sheetmetal.multi_pocket import create_multi_pocket
V=App.Vector
C=Sketcher.Constraint
TOL=1e-5

def near(a,b):assert abs(a-b)<TOL,(a,b)
def good(sk):
    assert sk.solve()==0 and not sk.ConflictingConstraints and not sk.RedundantConstraints
    assert not getattr(sk,"PartiallyRedundantConstraints",[])
def circle_centers(sk,ids):return [sk.Geometry[i].Center for i in ids]
def make_doc(name):
    doc=App.newDocument(name);doc.UndoMode=1
    return doc,doc.addObject("Sketcher::SketchObject","Guide")
def line(sk,p,q):
    return sk.addGeometry(Part.LineSegment(V(*p,0),V(*q,0)),False)
def close(doc):App.closeDocument(doc.Name)

# Fixed start and direction, dimension on original guide retained; changing
# it updates every equal segment. Changing diameter updates every hole.
doc,sk=make_doc("Linear")
i=line(sk,(10,20),(110,20))
sk.addConstraint([C("DistanceX",i,1,10.),C("DistanceY",i,1,20.),
                  C("Horizontal",i),C("Distance",i,100.)])
doc.recompute()
ids,dia=create_hole_pattern(sk,[i],6,3.)
good(sk)
assert sk.getConstruction(i) and len(sk.Shape.Edges)==6
for j,p in enumerate(circle_centers(sk,ids)):
    near(p.x,10+j*20);near(p.y,20)
sk.setDatum(3,App.Units.Quantity("150 mm"))
sk.setDatum(dia,App.Units.Quantity("4 mm"));doc.recompute();good(sk)
for j,p in enumerate(circle_centers(sk,ids)):
    near(p.x,10+j*30)
    near(sk.Geometry[ids[j]].Radius,2.)
doc.undo();doc.recompute()
# Geometry and constraints remain native; no scripted proxy needed.
close(doc)

doc,sk=make_doc("ExcludeEnds")
i=line(sk,(10,10),(110,10))
ids,_=create_hole_pattern(sk,[0],6,3.,True)
assert len(ids)==4 and all(sk.getConstruction(i) for i in range(ids[0]))
for j,p in enumerate(circle_centers(sk,ids)):near(p.x,30+20*j)
good(sk);doc.undo();doc.recompute();assert sk.GeometryCount==1 and not sk.getConstruction(0)
doc.redo();doc.recompute();assert sk.GeometryCount>1 and sk.getConstruction(0);good(sk)
close(doc)

# Set one pitch on a generated construction segment instead of the total
# length, then save/reopen; all native constraints must remain editable.
doc,sk=make_doc("Pitch")
line(sk,(10,10),(110,10))
sk.addConstraint([C("DistanceX",0,1,10.),C("DistanceY",0,1,10.),C("Horizontal",0)])
ids,dia=create_hole_pattern(sk,[0],6,3.)
sk.addConstraint(C("Distance",1,30.));doc.recompute();good(sk)
near(sk.Geometry[0].length(),150.)
for j,p in enumerate(circle_centers(sk,ids)):near(p.x,10+j*30)
with TemporaryDirectory() as folder:
    path=str(Path(folder)/"HolePattern.FCStd")
    doc.saveAs(path);close(doc)
    doc=App.openDocument(path);sk=doc.getObject("Guide");good(sk)
    sk.setDatum(dia,App.Units.Quantity("5 mm"));doc.recompute();good(sk)
    assert all(abs(sk.Geometry[i].Radius-2.5)<TOL for i in ids)
    close(doc)

# Closed guide with native rectangle constraints, unordered selection,
# independent width/height changes, shared corners only once.
doc,sk=make_doc("Rectangle")
pts=[(10,10),(110,10),(110,70),(10,70)]
for p,q in zip(pts,pts[1:]+pts[:1]):line(sk,p,q)
cs=[C("Coincident",i,2,(i+1)%4,1) for i in range(4)]
cs+=[C("Horizontal",0),C("Vertical",1),C("Horizontal",2),C("Vertical",3),
     C("DistanceX",0,1,10.),C("DistanceY",0,1,10.),
     C("Distance",0,100.),C("Distance",1,60.)]
sk.addConstraint(cs);doc.recompute();good(sk)
ids,dia=create_hole_pattern(sk,[2,0,3,1],16,3.)
assert len(ids)==16 and len(sk.Shape.Edges)==16;good(sk)
for p in pts:assert sum((c-V(*p,0)).Length<TOL for c in circle_centers(sk,ids))==1
sk.setDatum(10,App.Units.Quantity("120 mm"))
sk.setDatum(11,App.Units.Quantity("80 mm"))
sk.setDatum(dia,App.Units.Quantity("4 mm"));doc.recompute();good(sk)
assert all(abs(sk.Geometry[i].Radius-2)<TOL for i in ids)
assert sum(abs(p.x-130)<TOL for p in circle_centers(sk,ids))>=2
close(doc)

# Unequal trapezoid, equal diagonal sides, square, all-unequal cases.
assert allocate_segments([100,75,150,75],16)==[4,3,6,3]
assert allocate_segments([100,100,100,100],16)==[4]*4
for vals,n in [([100,80,60,70],14),([100,100,100,120],18),([100,75,150,75],14)]:
    digs=allocate_segments(vals,n);assert sum(digs)==n and min(digs)>=1
for vals,n in [([100,100,100,100],14),([100,80,60,70],15)]:
    try:allocate_segments(vals,n)
    except ValueError:pass
    else:raise AssertionError("Invalid quantity accepted")
doc,sk=make_doc("Trapezoid")
pts=[(25,0),(125,0),(150,70),(0,70)]
for p,q in zip(pts,pts[1:]+pts[:1]):line(sk,p,q)
# Geometrically joined unrestrained guide.
ids,_=create_hole_pattern(sk,[0,2,1,3],16,3.)
assert len(ids)==16;good(sk)
close(doc)

# Circle: native start angle and one diameter. Fully constrain the original
# PCD and center to verify we add no redundant constraints to existing data.
for n in (2,3,8,24):
    doc,sk=make_doc("Circular")
    sk.addGeometry(Part.Circle(V(50,50,0),V(0,0,1),30),False)
    sk.addConstraint([C("DistanceX",0,3,50.),C("DistanceY",0,3,50.),C("Diameter",0,60.)])
    doc.recompute()
    ids,dia=create_hole_pattern(sk,[0],n,3.,start_angle=math.radians(30))
    assert len(ids)==n and sk.FullyConstrained;good(sk)
    sk.setDatum(2,App.Units.Quantity("80 mm"))
    sk.setDatum(dia,App.Units.Quantity("5 mm"));doc.recompute();good(sk)
    for j,p in enumerate(circle_centers(sk,ids)):
        near(p.x,50+40*math.cos(math.radians(30)+2*math.pi*j/n))
        near(p.y,50+40*math.sin(math.radians(30)+2*math.pi*j/n))
    close(doc)

# A master sketch contains only native circular edges, not guide lines.
doc,sk=make_doc("Pocket")
line(sk,(20,20),(80,20))
ids,_=create_hole_pattern(sk,[0],6,3.)
targets=[]
for j in range(2):
    body=doc.addObject("PartDesign::Body","Plate")
    tip=body.newObject("PartDesign::Feature","Base")
    tip.Shape=Part.makeBox(100,50,2,V(0,0,j*5))
    targets.append(body)
doc.recompute()
pockets=create_multi_pocket(sk,targets)
for pocket in pockets:near(pocket.Shape.Volume,10000-6*math.pi*1.5**2*2)
close(doc)

# Invalid / overlapping pattern must leave the sketch unchanged.
doc,sk=make_doc("Reject")
line(sk,(0,0),(10,0))
try:create_hole_pattern(sk,[0],6,3.)
except ValueError:pass
else:raise AssertionError("Overlap accepted")
assert sk.GeometryCount==1 and not sk.getConstruction(0) and sk.ConstraintCount==0
close(doc)
print("Hole Pattern regression tests passed.")
