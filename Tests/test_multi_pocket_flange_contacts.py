"""Pocket must not merge coplanar flange-contact seams needed for unfolding."""
import math,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import FreeCAD as App, Part, Sketcher
from FreeCAD import Vector as V
from campsmith_sheetmetal.engine import flatten,flange_corner_contacts
from campsmith_sheetmetal.multi_pocket import create_multi_pocket
from campsmith_sheetmetal.projection import calculate

TOL=1e-5

def tray(t=2.,w=100.,height=8.):
    # Zero inner radius; two wall pairs touch and two cover the other
    # pair by one sheet thickness at each end.
    a,b,c=V(0,0,0),V(-t,0,t),V(0,0,t)
    m=V(-t/math.sqrt(2),0,t-t/math.sqrt(2))
    bend=Part.Face(Part.Wire([Part.Arc(a,m,b).toShape(),Part.makeLine(b,c),
                              Part.makeLine(c,a)])).extrude(V(0,w,0))
    shape=Part.makeBox(w,w,t)
    for angle,origin in [(0,V()),(90,V(w,0,0)),(180,V(w,w,0)),(270,V(0,w,0))]:
        shape=shape.fuse(bend.transformed(App.Placement(origin,App.Rotation(V(0,0,1),angle)).toMatrix(),True))
    for x in (-t,w):shape=shape.fuse(Part.makeBox(t,w,height,V(x,0,t)))
    for y in (-t,w):shape=shape.fuse(Part.makeBox(w+2*t,t,height,V(-t,y,t)))
    return shape

doc=App.newDocument("PocketFlangeContact")
body=doc.addObject("PartDesign::Body","Tray")
base=body.newObject("PartDesign::Feature","Base")
base.Shape=tray()
doc.recompute()
assert len(flange_corner_contacts(base.Shape,2.))==4

def master(name,rotation):
    sk=doc.addObject("Sketcher::SketchObject",name)
    sk.Placement=App.Placement(V(),rotation)
    sk.addGeometry(Part.Circle(V(50,6,0),V(0,0,1),1),False)
    doc.recompute()
    return sk

def check(pocket,num_holes):
    assert not pocket.Refine and pocket.Shape.isValid() and len(pocket.Shape.Solids)==1
    assert len(flange_corner_contacts(pocket.Shape,2.))==4
    expected=13264-num_holes*math.pi
    roots=[i for i,f in enumerate(pocket.Shape.Faces,1)
           if f.Surface.TypeId=="Part::GeomPlane" and abs(f.Area-10000)<TOL]
    assert len(roots)==2
    for i in roots:
        flat,bends,t=flatten(pocket.Shape,i)
        assert len(bends)==4 and abs(t-2.)<TOL
        assert abs(flat.Area-expected)<TOL,(flat.Area,expected)
        # The two extended walls must remain 104 mm, other two 100 mm,
        # regardless of whether the inside or outside face is the root.
        assert sorted(round(e.Length,5) for e in flat.Edges if e.Length>90)==[100.,100.,104.,104.]
        assert sum(e.isClosed() and e.Curve.TypeId=="Part::GeomCircle" for e in flat.Edges)==num_holes
        cut,_,_,n=calculate(pocket.Shape,i,2.,apply_relief=False)
        assert n==0 and abs(cut.Area-(expected-8))<TOL
        cut,_,_,n=calculate(pocket.Shape,i,2.,apply_relief=True)
        assert n==4 and cut.isValid()
        assert sum(e.isClosed() and e.Curve.TypeId=="Part::GeomCircle" for e in cut.Edges)==num_holes

# First cut through opposing Y walls; then a linked pocket through X walls.
s=master("Holes1",App.Rotation(V(1,0,0),90))
p,=create_multi_pocket(s,[body])
check(p,2)
# Reproduce the reported failure and verify an existing pocket can be restored.
p.Refine=True;doc.recompute()
assert len(flange_corner_contacts(p.Shape,2.))==0
p.Refine=False;doc.recompute();check(p,2)
rotation=App.Rotation(V(0,0,1),90).multiply(App.Rotation(V(1,0,0),90))
s2=master("Holes2",rotation)
q,=create_multi_pocket(s2,[body])
check(q,4)
assert body.Tip==q and q.BaseFeature==p
App.closeDocument(doc.Name)
print("Multi-Body Pocket: preserved four flush-contact seams and 2 mm flange extensions after two successive cuts.")
