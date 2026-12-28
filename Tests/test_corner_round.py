"""Corner Round geometry, linked features, and contacting-flange development."""
import sys,math
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import FreeCAD as App,Part,Sketcher
from FreeCAD import Vector as V
from campsmith_sheetmetal.corner_round import round_shape
from campsmith_sheetmetal.corner_feature import create_corner_round
from campsmith_sheetmetal.feature import create_feature
from campsmith_sheetmetal.projection import calculate,export_group
from campsmith_sheetmetal.flange import create_flange,upstream
from campsmith_sheetmetal.engine import flange_corner_contacts

def select(s,pred):
    return ['Edge'+str(i) for i,e in enumerate(s.Edges,1) if pred(e.BoundBox)]

def valid(s):
    assert s.isValid() and len(s.Solids)==1

def rejected(s,names,radius):
    try:round_shape(s,names,radius)
    except ValueError:return
    raise AssertionError("Invalid corner round accepted.")

d=App.newDocument('CornerPlain')
b=d.addObject('PartDesign::Body','Body')
p=b.newObject('PartDesign::FeaturePython','Plate')
p.Shape=Part.makeBox(40,30,2)
d.recompute()
names=select(p.Shape,lambda bb:bb.ZLength>1.99 and bb.XLength<1e-6 and bb.YLength<1e-6)
assert len(names)==4
long=select(p.Shape,lambda bb:bb.XLength>39.9)
rejected(p.Shape,long[:1],1.)
rejected(p.Shape,names,30.)
rejected(p.Shape,names,0.)
# Body placement and Body-edge mapping.
b.Placement=App.Placement(V(10,15,20),App.Rotation(V(1,2,3),31))
d.recompute()
obj=create_corner_round(d,b,names,1.)
assert b.Tip==obj and obj.baseObject[0]==p
valid(obj.Shape)
expected=4*2*(1-math.pi/4)
assert abs(p.Shape.Volume-obj.Shape.Volume-expected)<1e-6
obj.Radius=2.;d.recompute()
assert abs(p.Shape.Volume-obj.Shape.Volume-4*expected)<1e-6
with TemporaryDirectory() as tmp:
    path=str(Path(tmp)/'Round.FCStd')
    d.saveAs(path);App.closeDocument(d.Name)
    d=App.openDocument(path);d.recompute()
    obj=d.getObject('CSMCornerRound');p=d.getObject('Plate')
    assert obj.UpdateStatus=='Up to date' and obj.Radius.Value==2.
    obj.Radius=3.;d.recompute()
    assert abs(p.Shape.Volume-obj.Shape.Volume-9*expected)<1e-6
App.closeDocument(d.Name)
try:upstream()
except ValueError:
    print('Plain plate and persistence passed. SKIP native SheetMetal contact test.')
    sys.exit(0)

d=App.newDocument('RoundCover')
b=d.addObject('PartDesign::Body','Body')
p=b.newObject('PartDesign::FeaturePython','Plate')
p.Shape=Part.makeBox(80,60,2,V(-40,-30,50));d.recompute()
f=create_flange(d,p,select(p.Shape,lambda bb:bb.YLength>59.9 and bb.ZMax==50))
f.length=50.;f.LengthSpec='Outer Sharp';d.recompute()
g=create_flange(d,f,select(f.Shape,lambda bb:bb.XLength>79.9 and bb.YMin==30 and bb.ZMax==50))
g.length=10.;g.LengthSpec='Outer Sharp';g.extend1=2.;g.extend2=2.;d.recompute()
names=select(g.Shape,lambda bb:bb.ZLength>20 and abs(abs(bb.XMin)-40)<.001 and abs(bb.YMin-30)<.001)
assert len(names)==2
names.sort(key=lambda name:-g.Shape.getElement(name).BoundBox.XMin)
h=create_flange(d,g,names)
h.length=10.;h.LengthSpec='Outer Sharp';h.gap1=8.;h.gap2=0.;h.ReliefCuts=True;d.recompute()
valid(h.Shape)
names=select(h.Shape,lambda bb:abs(abs(bb.XMin)-42)<1e-5 and bb.XLength<1e-5 and abs(bb.YMin-30)<1e-5 and abs(bb.YMax-32)<1e-5 and abs(bb.ZMin-42)<1e-5 and bb.ZLength<1e-5)
assert len(names)==2,names
obj=create_corner_round(d,h,names,1.)
for radius in (1.,2.,3.):
    obj.Radius=radius;d.recompute()
    s=obj.Shape;valid(s)
    assert abs(h.Shape.Volume-s.Volume-2*2*radius**2*(1-math.pi/4))<1e-5
    # Exact clipping leaves the adjacent side panels and bend solids intact.
    neighbor=Part.makeBox(86,64,42,V(-43,-32,0))
    assert abs(h.Shape.common(neighbor).Volume-s.common(neighbor).Volume)<1e-5
    assert len(flange_corner_contacts(s,2.))==2
    results={}
    roots=[i for i,face in enumerate(s.Faces,1) if face.Surface.TypeId=='Part::GeomPlane' and face.Area>4799]
    assert len(roots)==2
    for i in roots:
        for apply in (False,True):
            flat,bends,t,n=calculate(s,i,automatic=True,apply_relief=apply,source=obj)
            assert flat.isValid() and len(flat.Wires)==1 and len(bends)==5
            radii=sorted(round(e.Curve.Radius,6) for e in flat.Edges if e.Curve.TypeId=='Part::GeomCircle')
            assert radii.count(.5)==4 and radii.count(radius)>=2,(radius,radii)
            if apply:assert n==4 and sum(b.native_relief for b in bends)==2
            else:assert n==0 and len(radii)==6
            if apply in results:assert abs(results[apply]-flat.Area)<1e-5
            results[apply]=flat.Area
    print('contact R',radius,'passed')
with TemporaryDirectory() as tmp:
    u=create_feature(d,b,'Face'+str(roots[0]),True,2.,2.,True)
    assert u.UpdateStatus=='Up to date'
    assert sum(isinstance(g,Part.ArcOfCircle) and abs(g.Radius-3.)<1e-5 for g in u.CutSketch.Geometry)==2
    path=Path(tmp)/'Rounded.dxf';export_group(u,str(path));assert path.stat().st_size>1000
    obj.Radius=1.5;d.recompute()
    assert u.UpdateStatus=='Up to date'
    assert sum(isinstance(g,Part.ArcOfCircle) and abs(g.Radius-1.5)<1e-5 for g in u.CutSketch.Geometry)==2
App.closeDocument(d.Name)
print('Corner Round geometry, saved feature, adjacent sheet, native relief provenance, live 2D and DXF passed.')
