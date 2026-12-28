"""Native Flange defaults, relief isolation, mixed provenance and FCStd persistence."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import FreeCAD as App,Part
from FreeCAD import Vector as V
from campsmith_sheetmetal.flange import create_flange,mark_native_relief_bends,upstream
from campsmith_sheetmetal.engine import flatten
from campsmith_sheetmetal.projection import calculate
try:
    upstream()
except ValueError:
    print("SKIP: installed SheetMetal add-on required (tested v0.8.31).")
    sys.exit(0)

def reference(body):
    normal=body.Placement.Rotation.multVec(V(0,0,1))
    return next(i for i,f in enumerate(body.Shape.Faces,1)
                if f.Surface.TypeId=='Part::GeomPlane' and f.normalAt(0,0).dot(normal)>.99 and f.Area>5000)

def verify_mixed(body):
    i=reference(body)
    flat,bends,t=flatten(body.Shape,i)
    mark_native_relief_bends(body,bends,t)
    assert len(bends)==4 and sum(b.native_relief for b in bends)==2
    flat,bends,t,n=calculate(body.Shape,i,2.,source=body)
    assert n==4 and flat.isValid()

doc=App.newDocument('FlangeTest')
body=doc.addObject('PartDesign::Body','Body')
base=body.newObject('PartDesign::FeaturePython','Plate')
base.Shape=Part.makeBox(100,100,2,V(-50,-50,0))
doc.recompute()
f=create_flange(doc,base,['Edge2','Edge6'])
assert f.radius.Value==0 and not f.AutoMiter and f.reliefType=='Round'
assert f.reliefw.Value==f.reliefd.Value==1 and not f.ReliefCuts
f.gap1=4.;f.gap2=4.;doc.recompute()
unrelieved=f.Shape.Volume
f.ReliefCuts=True;doc.recompute()
assert f.Shape.Volume<unrelieved
f.ReliefCuts=False;doc.recompute()
assert abs(f.Shape.Volume-unrelieved)<1e-6
assert f.reliefw.Value==f.reliefd.Value==1
f.ReliefCuts=True;doc.recompute()
i=reference(body)
flat,bends,t=flatten(body.Shape,i)
mark_native_relief_bends(body,bends,t)
assert len(bends)==2 and all(b.native_relief for b in bends)
cut,_,_,n=calculate(body.Shape,i,2.,source=body)
assert n==0 and abs(cut.Area-flat.Area)<1e-6
edges=[]
for k,e in enumerate(f.Shape.Edges,1):
    bb=e.BoundBox
    if abs(e.Length-100)<1e-6 and bb.YLength<1e-6 and abs(bb.ZMin-2)<1e-6:
        edges.append('Edge'+str(k))
assert len(edges)==2
g=create_flange(doc,f,edges)
g.gap1=4.;g.gap2=4.;doc.recompute()
verify_mixed(body)
body.Placement=App.Placement(V(100,20,50),App.Rotation(V(2,3,1),31))
doc.recompute()
verify_mixed(body)
with TemporaryDirectory() as tmp:
    path=str(Path(tmp)/'Flange.FCStd')
    doc.saveAs(path);App.closeDocument(doc.Name)
    doc=App.openDocument(path);doc.recompute()
    body=doc.getObject('Body')
    f=doc.getObject('Flange');g=doc.getObject('Flange001')
    assert f.ReliefCuts and not g.ReliefCuts and body.Tip==g
    verify_mixed(body)
    # Both native flange features become excluded, or both become eligible.
    g.ReliefCuts=True;doc.recompute()
    assert calculate(body.Shape,reference(body),2.,source=body)[3]==0
    f.ReliefCuts=False;g.ReliefCuts=False;doc.recompute()
    assert calculate(body.Shape,reference(body),2.,source=body)[3]==8
    App.closeDocument(doc.Name)
print('Flange defaults, native relief toggling, mixed bends, rotation, and save/reopen passed.')
