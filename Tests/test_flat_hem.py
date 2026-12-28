"""Run with a Python interpreter that can import FreeCAD, Part and Sketcher.
Uses only synthetic sheet geometry; writes temporary DXF files outside the repository.
"""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import FreeCAD as App, Part, Sketcher
from FreeCAD import Vector as V
from campsmith_sheetmetal.engine import flatten
from campsmith_sheetmetal.feature import create_feature
from campsmith_sheetmetal.projection import export_group
def make_hem(l=100,flange=10,r=0,t=2,width=50):
 v=lambda x,y:V(x,y,0)
 ln=lambda a,b:Part.makeLine(v(*a),v(*b))
 arc=lambda a,m,b:Part.Arc(v(*a),v(*m),v(*b)).toShape()
 R=r+t
 es=[ln((0,0),(l,0)),arc((l,0),(l+R,R),(l,2*R)),ln((l,2*R),(l-flange,2*R)),ln((l-flange,2*R),(l-flange,t+2*r))]
 if r:
  es += [ln((l-flange,t+2*r),(l,t+2*r)),arc((l,t+2*r),(l+r,R),(l,t)),ln((l,t),(0,t))]
 else:es += [ln((l-flange,t),(0,t))]
 es += [ln((0,t),(0,0))]
 return Part.Face(Part.Wire(es)).extrude(V(0,0,width))
for flange in [10,60,80,95]:
 s=make_hem(flange=flange)
 for i in (1,3,5):
  f,b,t=flatten(s,i)
  size=sorted([f.BoundBox.XLength,f.BoundBox.YLength])
  assert abs(size[0]-50)<1e-6 and abs(size[1]-100-flange)<1e-6 and len(b)==1 and abs(b[0].angle)==180 and abs(t-2)<1e-6,(flange,i,size,t)
 print('R0 hem',flange,'passed')
s=make_hem(r=1)
for i in (1,3,5,7):
 try:flatten(s,i)
 except ValueError as err: assert 'Flat Hems' in str(err)
 else:raise AssertionError('Open Hem was silently accepted')
# Verify a rounded cut outline in a plain 2T sheet is not a Hem.
e=[Part.makeLine(V(0,0,0),V(100,0,0)),Part.Arc(V(100,0,0),V(125,25,0),V(100,50,0)).toShape(),Part.makeLine(V(100,50,0),V(0,50,0)),Part.makeLine(V(0,50,0),V(0,0,0))]
s=Part.Face(Part.Wire(e)).extrude(V(0,0,2))
for i,face in enumerate(s.Faces,1):
 if face.Area>4000:
  f,b,t=flatten(s,i)
  assert not b and abs(f.Area-face.Area)<1e-6 and abs(t-2)<1e-6
# Parametric Sketch and DXF for both signs; relief on and off.
tmp=TemporaryDirectory()
doc=App.newDocument('TestHem')
source=doc.addObject('Part::Feature','Source')
source.Shape=make_hem()
for face_idx,sign in [(1,-1),(5,1)]:
 p=create_feature(doc,source,'Face'+str(face_idx),False,2,2)
 doc.recompute()
 assert p.UpdateStatus=='Up to date',p.UpdateStatus
 assert list(p.UpAngles if sign==1 else p.DownAngles)==[180*sign]
 assert p.CutSketch.GeometryCount
 export_group(p,str(Path(tmp.name)/('flat_hem_%s.dxf'% sign)))
 p.ApplyRelief=True
 doc.recompute()
 assert p.UpdateStatus=='Up to date' and p.ReliefCount==2
 export_group(p,str(Path(tmp.name)/('flat_hem_relief_%s.dxf'% sign)))
doc.saveAs(str(Path(tmp.name)/'TestHem.FCStd'))
App.closeDocument(doc.Name)
tmp.cleanup()
print('Open hem rejection, cut wall and parametric DXF tests passed.')
