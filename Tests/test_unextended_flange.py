"""Regress selection of an exposed inner edge next to a flush cover."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import FreeCAD as App, Part
from FreeCAD import Vector as V
from campsmith_sheetmetal.flange import create_flange,upstream
from campsmith_sheetmetal.flange_solver import flange_native
from campsmith_sheetmetal.flange_offsets import flange_offset_endpoints
from campsmith_sheetmetal.projection import calculate
try:sm=upstream()
except ValueError:
    print("SKIP: installed SheetMetal add-on required.")
    sys.exit(0)

d=App.newDocument('UnextendedFlange')
b=d.addObject('PartDesign::Body','Body')
base=b.newObject('PartDesign::FeaturePython','Plate')
base.Shape=Part.makeBox(80,60,2,V(-40,-30,50));d.recompute()
def select(o,pred):
    return ['Edge'+str(i) for i,e in enumerate(o.Shape.Edges,1) if pred(e.BoundBox)]
f=create_flange(d,base,select(base,lambda bb:bb.YLength>59.9 and bb.ZMax==50))
f.length=50.;f.LengthSpec='Outer Sharp';d.recompute()
g=create_flange(d,f,select(f,lambda bb:bb.XLength>79.9 and bb.YMin==30 and bb.ZMax==50))
g.length=10.;g.LengthSpec='Outer Sharp';g.extend1=g.extend2=2.;d.recompute()
g.extend1=g.extend2=0.;d.recompute()
names=select(g,lambda bb:bb.ZLength>20 and abs(abs(bb.XMin)-40)<.001 and abs(bb.YMin-30)<.001)
assert len(names)==2,names
local=flange_native(sm)
for name in names:
    assert not sm.SheetMetalTools.smGetFaceByEdge(name,g.Shape)[0]
    face,t,vec=local.SheetMetalTools.smGetFaceByEdge(name,g.Shape)
    assert face and abs(t-2)<1e-7 and abs(vec.x)>.9999
    assert abs(g.Shape.getElement(name).Length-40)<1e-6
h=create_flange(d,g,names)
h.length=10.;h.LengthSpec='Outer Sharp';d.recompute()
for align in (False,True):
    h.AlignABDirections=align;d.recompute()
    assert h.Shape.isValid() and len(h.Shape.Solids)==1
    ends=flange_offset_endpoints(h,False)
    assert len(ends)==2
    for name,a,z in ends:
        assert abs((z-a).Length-40)<1e-6
    for relief in (False,True):
        h.ReliefCuts=relief;d.recompute()
        assert h.Shape.isValid() and len(h.Shape.Solids)==1
        roots=[i for i,face in enumerate(h.Shape.Faces,1)
               if face.Surface.TypeId=='Part::GeomPlane' and face.Area>4700]
        assert len(roots)==2
        for root in roots:
            for apply in (False,True):
                flat,bends,t,n=calculate(h.Shape,root,automatic=True,apply_relief=apply,source=h)
                assert flat.isValid() and abs(t-2)<1e-7 and len(bends)==5
    h.ReliefCuts=False;d.recompute()
    h.gap1=1.;d.recompute()
    assert h.Shape.isValid() and len(h.Shape.Solids)==1
    h.gap1=0.;d.recompute()
App.closeDocument(d.Name)
print('Unextended contact edges: thickness, alignment, relief and nominal development passed.')
