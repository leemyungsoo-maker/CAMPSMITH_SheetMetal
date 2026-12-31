"""Adjacent Material Inside flange regression: select the actual split-edge span."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import FreeCAD as App, Part
from FreeCAD import Vector as V
from campsmith_sheetmetal.flange import create_flange,upstream
from campsmith_sheetmetal.flange_offsets import flange_offset_endpoints
from campsmith_sheetmetal.projection import calculate
try:upstream()
except ValueError:
    print("SKIP: installed SheetMetal add-on required.")
    sys.exit(0)
for radius in (0.,1.):
 for relief in (False,True):
  for align in (False,True):
   d=App.newDocument('Inside')
   b=d.addObject('PartDesign::Body','Body')
   base=b.newObject('PartDesign::FeaturePython','Plate')
   base.Shape=Part.makeBox(100,140,2)
   d.recompute()
   names=['Edge'+str(i) for i,e in enumerate(base.Shape.Edges,1) if e.BoundBox.YLength>139 and e.BoundBox.ZMin==2]
   f=create_flange(d,base,names)
   f.BendType='Material Inside';f.radius=radius;f.gap1=20;f.gap2=90;f.ReliefCuts=relief;d.recompute()
   assert f.Shape.isValid() and 'Invalid' not in f.State
   names=['Edge'+str(i) for i,e in enumerate(f.Shape.Edges,1) if e.Curve.TypeId=="Part::GeomLine" and e.BoundBox.YLength>80 and abs(e.BoundBox.ZMin-2)<1e-5 and e.BoundBox.XLength<1e-5 and abs(e.BoundBox.XMin-50)>49.99]
   assert len(names)==2,names
   g=create_flange(d,f,names)
   g.AlignABDirections=align;g.gap1=20;g.gap2=30;g.radius=radius;g.ReliefCuts=relief;g.BendType="Material Inside";d.recompute()
   print(radius,relief,align,names,g.State, g.Shape.Volume, 'solids',len(g.Shape.Solids),flush=True)
   assert g.Shape.isValid() and len(g.Shape.Solids)==1 and 'Invalid' not in g.State
   ends=flange_offset_endpoints(g,False)
   assert len(ends)==2
   from campsmith_sheetmetal.engine import _outer_bend_faces,_tangent_graph
   bends=[g.Shape.Faces[i] for i in _outer_bend_faces(g.Shape.Faces,_tangent_graph(g.Shape))]
   spans=sorted((round(p.BoundBox.YMin,5),round(p.BoundBox.YMax,5)) for p in bends)
   print('bend spans',spans)
   # Both new tabs must be located on the 89/90 mm selected span, not
   # the unrelated 19/20 mm span at the opposite end.
   expected=[(20.,50.)]*2+[(71. if relief else 70.,110.)]*2
   assert spans==expected,(radius,relief,align,spans)
   roots=[i for i,face in enumerate(g.Shape.Faces,1) if face.Surface.TypeId=='Part::GeomPlane' and face.Area>8000]
   for i in roots:
     flat,bs,t,n=calculate(g.Shape,i,automatic=True,apply_relief=relief,source=g)
     assert flat.isValid() and len(bs)==4,(i,len(bs),flat.isValid())
   # Genuine excessive gap should still be rejected.
   g.gap1=100
   d.recompute()
   assert 'Invalid' in g.State,g.State
   App.closeDocument(d.Name)

print("Adjacent Material Inside flanges, both reference skins, relief, alignment and invalid gaps passed.")
