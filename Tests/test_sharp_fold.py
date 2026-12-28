"""Regressions with a FreeCAD-enabled Python interpreter.
All models are synthetic. No user files or external dependencies are needed.
"""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import FreeCAD as App, Part, Sketcher
from FreeCAD import Vector as V
from campsmith_sheetmetal.sharp_fold import fold_shape
from campsmith_sheetmetal.sharp_feature import create_sharp_fold
from campsmith_sheetmetal.engine import flatten

TOL=1e-5

def dimensions(s):
    return sorted([s.BoundBox.XLength,s.BoundBox.YLength])

plate=Part.makeBox(100,50,2)
line=Part.makeLine(V(80,-5,2),V(80,55,2))
for angle in (30.,90.,135.,180.):
    for flip in (False, True):
        for side in (False,True):
            result=fold_shape(plate,6,line,angle,flip,side)
            assert result.isValid() and len(result.Solids)==1
            cylinders=[f for f in result.Faces if f.Surface.TypeId=="Part::GeomCylinder"]
            assert len(cylinders)==1 and abs(cylinders[0].Surface.Radius-2)<TOL
            face=next(i for i,f in enumerate(result.Faces,1)
                      if f.Surface.TypeId=="Part::GeomPlane"
                      and abs(f.normalAt(0,0).z)>.9999 and f.Area>100)
            flat,bends,t=flatten(result,face)
            assert all(abs(n-v)<TOL for n,v in zip(dimensions(flat),(50.,100.)))
            assert len(bends)==1 and abs(t-2)<TOL

# A fold line through a hole produces multiple material spans, without
# filling the cutout. Nominal Unfold currently may reject such split bends.
for x in (60,80):
    solid=plate.cut(Part.makeCylinder(5,2,V(x,25,0)))
    i=next(i for i,f in enumerate(solid.Faces,1)
           if f.Surface.TypeId=="Part::GeomPlane" and f.CenterOfMass.z>1.99 and f.Area>1000)
    result=fold_shape(solid,i,line,90,False,True)
    assert result.isValid() and len(result.Solids)==1

# A sketch line that stops inside the plate must not produce a partial fold.
try:
    fold_shape(plate,6,Part.makeLine(V(80,5,2),V(80,45,2)))
except ValueError:
    pass
else:
    raise AssertionError("short bend line was accepted")

# Actual parametric Body feature, double linkage, editing and FCStd reload.
doc=App.newDocument("CSMSharpFoldTest")
body=doc.addObject("PartDesign::Body","Body")
profile=body.newObject("Sketcher::SketchObject","Profile")
pts=[V(0,0,0),V(100,0,0),V(100,50,0),V(0,50,0),V(0,0,0)]
profile.addGeometry([Part.LineSegment(a,b) for a,b in zip(pts,pts[1:])],False)
doc.recompute()
pad=body.newObject("PartDesign::Pad","Pad")
pad.Profile=profile
pad.Length=2.
doc.recompute()
sketch=body.newObject("Sketcher::SketchObject","BendSketch")
sketch.Placement.Base=V(0,0,2)
sketch.addGeometry(Part.LineSegment(V(80,-5,0),V(80,55,0)),False)
doc.recompute()
i=next(i for i,f in enumerate(body.Shape.Faces,1)
       if f.Surface.TypeId=="Part::GeomPlane" and f.CenterOfMass.z>1.99 and f.Area>1000)
feature=create_sharp_fold(doc,body,"Face"+str(i),sketch,90,False,True)
assert body.Tip==feature and feature.ReferenceFace[0]==pad
assert feature.UpdateStatus=="Up to date" and abs(feature.Shape.BoundBox.ZMax-22)<TOL
sketch.delGeometry(0)
sketch.addGeometry(Part.LineSegment(V(75,-5,0),V(75,55,0)),False)
doc.recompute()
assert feature.UpdateStatus=="Up to date" and abs(feature.Shape.BoundBox.ZMax-27)<TOL
feature.Unbend=True
doc.recompute()
assert abs(feature.Shape.common(pad.Shape).Volume-pad.Shape.Volume)<TOL
feature.Unbend=False
feature.BendAngle=90
doc.recompute()
assert feature.UpdateStatus=="Up to date"
with TemporaryDirectory() as temp:
    path=str(Path(temp)/"SharpFold.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc=App.openDocument(path)
    feature=doc.getObject("CSMSharpFold")
    feature.FlipDirection=True
    doc.recompute()
    assert feature.UpdateStatus=="Up to date"
    assert feature.Shape.isValid() and feature.Shape.BoundBox.ZMin < -24
    App.closeDocument(doc.Name)

# Top-level transformed source: Unbend must restore its original position.
doc=App.newDocument("CSMPlacedFoldTest")
src=doc.addObject("Part::Feature","Plate")
src.Shape=plate
placement=App.Placement(V(123,200,34),App.Rotation(V(0,0,1),30))
src.Placement=placement
sketch=doc.addObject("Sketcher::SketchObject","Sketch")
sketch.Placement=placement.multiply(App.Placement(V(0,0,2),App.Rotation()))
sketch.addGeometry(Part.LineSegment(V(80,-5,0),V(80,55,0)),False)
doc.recompute()
feature=create_sharp_fold(doc,src,"Face6",sketch,90,False,True)
feature.Unbend=True
doc.recompute()
assert abs(feature.Shape.common(src.Shape).Volume-src.Shape.Volume)<TOL
App.closeDocument(doc.Name)
print("Sharp Fold geometry, Nominal Unfold, linked Body, sketch updates, Unbend and save/reopen passed.")
