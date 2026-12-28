"""A retained butt seam must not connect separately folded coplanar panels."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import FreeCAD as App,Part
from FreeCAD import Vector as V
from campsmith_sheetmetal.flange import create_flange,upstream
from campsmith_sheetmetal.engine import coplanar_flange_contacts,flatten
from campsmith_sheetmetal.projection import calculate
# A true closed section has no matching coplanar contact seam and must
# still fail rather than be arbitrarily cut.
outer=Part.makeBox(50,40,20)
vertical=[e for e in outer.Edges if e.BoundBox.ZLength>19.99]
closed=outer.makeFillet(2.,vertical).cut(Part.makeBox(46,36,20,V(2,2,0)))
assert closed.isValid() and not coplanar_flange_contacts(closed,2.)
face=next(i for i,f in enumerate(closed.Faces,1)
          if f.Surface.TypeId=='Part::GeomPlane' and abs(f.normalAt(0,0).z)<1e-7)
try:
    flatten(closed,face)
except ValueError as e:
    assert 'Closed/cyclic' in str(e),str(e)
else:
    raise AssertionError('Closed section was incorrectly developed')
try:
    upstream()
except ValueError:
    print('Closed section rejected; SKIP flange test without native SheetMetal.')
    sys.exit(0)
d=App.newDocument('SyntheticContact')
b=d.addObject('PartDesign::Body','Body')
base=b.newObject('PartDesign::FeaturePython','Plate')
base.Shape=Part.makeBox(80,60,2,V(-40,-30,50))
d.recompute()
def select(o,pred):
    return ['Edge'+str(i) for i,e in enumerate(o.Shape.Edges,1) if pred(e.BoundBox)]
f=create_flange(d,base,select(base,lambda bb:bb.YLength>59.9 and bb.ZMax==50))
f.length=50.;d.recompute()
g=create_flange(d,f,select(f,lambda bb:bb.XLength>79.9 and bb.YMin==30 and bb.ZMax==50))
g.length=10.;g.extend1=2.;g.extend2=2.;d.recompute()
for x in (40,-40):
    o=b.Tip
    names=select(o,lambda bb:bb.ZLength>20 and abs(bb.XMin-x)<.001 and abs(bb.XMax-x)<.001 and abs(bb.YMin-30)<.001 and abs(bb.YMax-30)<.001)
    h=create_flange(d,o,names)
    h.length=10.
    if x==40:h.gap1=8.
    else:h.gap2=8.
    d.recompute()
s=b.Shape
assert len(coplanar_flange_contacts(s,2.))>=2
roots=[i for i,f in enumerate(s.Faces,1) if f.Surface.TypeId=='Part::GeomPlane' and f.Area>4799]
assert len(roots)==2
for i in roots:
    for apply in (False,True):
        q,bs,t,n=calculate(s,i,automatic=True,apply_relief=apply,source=b)
        assert q.isValid() and len(bs)==5 and n==(8 if apply else 0)
        assert abs(q.BoundBox.XLength-180)<1e-5
        assert abs(q.BoundBox.YLength-70)<1e-5
        if not apply:assert abs(q.Area-12276)<1e-5
App.closeDocument(d.Name)
print('Coplanar butt seam contact and true closed-section rejection passed.')
