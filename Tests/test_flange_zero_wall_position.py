"""R0 Thickness Outside regression and independent CAMPSMITH defaults."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import FreeCAD as App,Part
from campsmith_sheetmetal.flange import create_flange,upstream

try:
    sm=upstream()
except ValueError:
    print("SKIP: installed SheetMetal add-on required.")
    sys.exit(0)

# Simulate the troublesome saved native defaults without changing the
# user's real preference file. Our constructor must not call this loader.
original_restore=sm.SheetMetalTools.taskRestoreDefaults
calls=[]
def conflicting_defaults(obj,variables):
    calls.append(obj.Name)
    obj.BendType="Thickness Outside"
    obj.LengthSpec="Outer Sharp"
    obj.angle=60.
    obj.radius=4.
    obj.AutoMiter=True
    obj.kfactor=.2

def assert_solid(obj):
    assert "Invalid" not in obj.State, obj.State
    assert not obj.Shape.isNull() and obj.Shape.isValid() and len(obj.Shape.Solids)==1

def same_shape(a,b):
    assert abs(a.Volume-b.Volume)<1e-6
    assert abs(a.common(b).Volume-a.Volume)<1e-6

doc=App.newDocument("WallPositionRegression")
try:
    sm.SheetMetalTools.taskRestoreDefaults=conflicting_defaults
    body=doc.addObject("PartDesign::Body","Body")
    base=body.newObject("PartDesign::FeaturePython","Plate")
    base.Shape=Part.makeBox(100,80,2)
    doc.recompute()
    names=["Edge2","Edge6"]
    f=create_flange(doc,base,names)
    assert not calls
    assert sm.SheetMetalTools.taskRestoreDefaults is conflicting_defaults
    assert f.BendType=="Material Outside" and f.radius.Value==0.
    assert f.LengthSpec=="Leg" and f.angle.Value==90. and abs(f.kfactor-.4)<1e-9
    assert not f.AutoMiter and not f.ReliefCuts
finally:
    sm.SheetMetalTools.taskRestoreDefaults=original_restore

# Check R0 with normal and aligned multi-edge geometry, gaps and cuts.
for align in (False,True):
    f.AlignABDirections=align
    for relief in (False,True):
        f.ReliefCuts=relief
        f.gap1=3.;f.gap2=2.
        f.BendType="Material Outside"
        doc.recompute()
        assert_solid(f)
        outside=f.Shape.copy()
        f.BendType="Thickness Outside"
        doc.recompute()
        assert_solid(f)
        assert f.BendType=="Thickness Outside" and f.radius.Value==0.
        same_shape(outside,f.Shape)

# The selected setting stays stored and retains its positive-radius meaning.
f.ReliefCuts=False
f.radius=1.
doc.recompute()
assert_solid(f)
assert f.BendType=="Thickness Outside"
thickness_out=f.Shape.copy()
f.BendType="Material Outside"
doc.recompute()
assert_solid(f)
assert abs(thickness_out.common(f.Shape).Volume-thickness_out.Volume)>1.
f.BendType="Thickness Outside"
doc.recompute()
same_shape(thickness_out,f.Shape)
f.radius=0.
doc.recompute()
assert_solid(f)
r0=f.Shape.copy()

with TemporaryDirectory() as tmp:
    path=str(Path(tmp)/"WallPosition.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc=App.openDocument(path)
    f=doc.getObject("Flange")
    f.touch();doc.recompute()
    assert_solid(f)
    assert f.BendType=="Thickness Outside" and f.radius.Value==0.
    same_shape(r0,f.Shape)
    App.closeDocument(doc.Name)

print("PASS: independent defaults, R0 equivalent geometry, relief/alignment, positive radius and save/reopen.")
