"""Verify A/B against actual native flange edits, not just vertex order."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import FreeCAD as App,Part
from FreeCAD import Vector as V
from campsmith_sheetmetal.flange import create_flange,upstream
from campsmith_sheetmetal.flange_offsets import flange_offset_endpoints
try:upstream()
except ValueError:
    print("SKIP: installed SheetMetal add-on required.")
    sys.exit(0)

def bounds(shape,axis):
    vals=[v.Point.dot(axis) for v in shape.Vertexes]
    return min(vals),max(vals)

def cyl(shape):
    return next(f for f in shape.Faces if f.Surface.TypeId=="Part::GeomCylinder" and abs(f.Surface.Radius-2)<1e-6)

# All four XY boundary directions, top and bottom selection, and both
# inside/outside bend options. Native gap1 and extend1 must touch A.
for edge_id in (2,4,6,8,9,10,11,12):
    for mode in ("Material Outside","Material Inside"):
        d=App.newDocument("OffsetDirection")
        b=d.addObject("PartDesign::Body","Body")
        p=b.newObject("PartDesign::FeaturePython","Plate")
        p.Shape=Part.makeBox(80,60,2,V(-40,-30,0))
        d.recompute()
        f=create_flange(d,p,["Edge"+str(edge_id)])
        f.BendType=mode
        d.recompute()
        assert f.Shape.isValid()
        _,a,bp=flange_offset_endpoints(f,False,purpose="gap")[0]
        axis=(bp-a).normalize()
        lo,hi=bounds(cyl(f.Shape),axis)
        f.gap1=3.;d.recompute()
        _,ga,gb=flange_offset_endpoints(f,False)[0]
        gaxis=(gb-ga).normalize()
        # Predict the asymmetric Gap branch before the first edit.
        assert axis.dot(gaxis)>.999999,(edge_id,mode)
        glo,ghi=bounds(cyl(f.Shape),axis)
        assert abs(glo-lo-3)<1e-5 and abs(ghi-hi)<1e-5,(edge_id,mode,glo,lo,ghi,hi)
        f.gap1=0.;f.gap2=3.;d.recompute()
        _,ga,gb=flange_offset_endpoints(f,False)[0]
        assert (gb-ga).normalize().dot(axis)>.999999
        glo,ghi=bounds(cyl(f.Shape),axis)
        assert abs(glo-lo)<1e-5 and abs(hi-ghi-3)<1e-5
        f.gap2=0.;d.recompute()
        _,a,bp=flange_offset_endpoints(f,False)[0]
        axis=(bp-a).normalize()
        lo,hi=bounds(f.Shape,axis)
        f.extend1=3.;d.recompute()
        elo,ehi=bounds(f.Shape,axis)
        assert abs(lo-elo-3)<1e-5 and abs(hi-ehi)<1e-5,(edge_id,mode,elo,lo,ehi,hi)
        f.extend1=0.;f.extend2=3.;d.recompute()
        elo,ehi=bounds(f.Shape,axis)
        assert abs(elo-lo)<1e-5 and abs(ehi-hi-3)<1e-5
        App.closeDocument(d.Name)
# Several edges in one feature, with a rotated/transformed parent body.
d=App.newDocument("MultipleOffsets")
b=d.addObject("PartDesign::Body","Body")
p=b.newObject("PartDesign::FeaturePython","Plate")
p.Shape=Part.makeBox(80,60,2,V(-40,-30,0))
d.recompute()
f=create_flange(d,p,["Edge2","Edge6"])
b.Placement=App.Placement(V(21,30,5),App.Rotation(V(1,2,3),35))
d.recompute()
local=flange_offset_endpoints(f,False)
world=flange_offset_endpoints(f,True)
assert len(local)==len(world)==2
for (n,a,c),(n2,aa,cc) in zip(local,world):
    assert n==n2 and (b.Placement.multVec(a)-aa).Length<1e-7
    assert (b.Placement.multVec(c)-cc).Length<1e-7
App.closeDocument(d.Name)
print("Native Gap/Extend A/B direction and world-coordinate placement passed.")
