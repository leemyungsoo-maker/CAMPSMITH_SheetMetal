"""Regression tests for exact HLR and linked four-view DXF output."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import FreeCAD as App,Part,Sketcher
from FreeCAD import Vector as V
from campsmith_sheetmetal.folded_views import project_hlr,folded_view_geometry
from campsmith_sheetmetal.projection import calculate,export_group
from campsmith_sheetmetal.feature import create_feature,ensure_view_options
from campsmith_sheetmetal.sharp_fold import fold_shape

# G1 seams of a filleted box must not appear in its orthographic side view.
box=Part.makeBox(30,20,10)
fillet=box.makeFillet(3,[e for e in box.Edges if abs(e.Vertexes[0].Point.z-e.Vertexes[-1].Point.z)>9])
side=fillet.transformed(App.Placement(V(),App.Rotation(V(1,0,0),90)).toMatrix(),True)
visible,hidden=project_hlr(side)
assert len(visible)==4 and not hidden
assert sorted(round(e.Length,5) for e in visible)==[10.,10.,30.,30.]
# A back-facing blind pocket must still generate a true hidden circle.
pocket=Part.makeBox(20,20,10).cut(Part.makeCylinder(4,4,V(10,10,6)))
back=pocket.transformed(App.Placement(V(),App.Rotation(V(1,0,0),180)).toMatrix(),True)
v,h=project_hlr(back)
assert len(v)==4 and len(h)==1 and h[0].Curve.TypeId=='Part::GeomCircle'
assert abs(h[0].Curve.Radius-4)<1e-5

def model(x=80.):
    plate=Part.makeBox(100,50,2)
    return fold_shape(plate,6,Part.makeLine(V(x,-5,2),V(x,55,2)),90,False,True)

def bbox(geometry):
    return Part.Compound([g.toShape() for g in geometry]).BoundBox

def signature(geometry):
    return sorted((round(g.toShape().Length,4),tuple(round(k,4) for k in
          (g.toShape().BoundBox.XMin,g.toShape().BoundBox.XMax,g.toShape().BoundBox.YMin,g.toShape().BoundBox.YMax))) for g in geometry)

s=model()
i=next(i for i,f in enumerate(s.Faces,1) if f.Surface.TypeId=='Part::GeomPlane' and f.normalAt(0,0).z>.999 and f.Area>1000)
flat,b,t,n,frame=calculate(s,i,None,True)
v,h=folded_view_geometry(s,flat,frame,20)
assert v and h and abs(flat.BoundBox.XLength-100)<1e-5 and abs(flat.BoundBox.YLength-50)<1e-5
# Each view lies outside the central cutting profile and is aligned in
# the unchanged common axis. A rigidly placed model develops identically.
for g in v+h:
    b=g.toShape().BoundBox
    assert (b.XMax<=flat.BoundBox.XMin-20+1e-5 or b.XMin>=flat.BoundBox.XMax+20-1e-5 or
            b.YMax<=flat.BoundBox.YMin-20+1e-5 or b.YMin>=flat.BoundBox.YMax+20-1e-5)
placed=s.transformed(App.Placement(V(10,20,30),App.Rotation(V(1,2,3),34)).toMatrix(),True)
flat2,b,t,n,frame2=calculate(placed,i,None,True)
v2,h2=folded_view_geometry(placed,flat2,frame2,20)
assert signature(v)==signature(v2) and signature(h)==signature(h2)

def dxf_entities(path):
    lines=Path(path).read_text().splitlines()
    pairs=[(k.strip(),v.strip()) for k,v in zip(lines[::2],lines[1::2])]
    n=pairs.index(('2','ENTITIES'))+1
    out=[]
    for k,val in pairs[n:]:
        if k=='0':
            if val=='ENDSEC':break
            out.append({'type':val})
        elif out:out[-1][k]=val
    return out

with TemporaryDirectory() as tmp:
    d=App.newDocument('TestFoldedViews')
    source=d.addObject('Part::Feature','Source')
    source.Shape=s;d.recompute()
    p=create_feature(d,source,'Face'+str(i),True,2.,2.,True,20.)
    assert p.UpdateStatus=='Up to date' and p.ViewSketch.GeometryCount and p.HiddenViewSketch.GeometryCount
    assert not p.ViewSketch.MakeInternals and not p.HiddenViewSketch.MakeInternals
    names=(p.ViewSketch.Name,p.HiddenViewSketch.Name)
    cut_signature=signature(p.CutSketch.Geometry)
    full=Path(tmp)/'full.dxf';export_group(p,str(full))
    entities=dxf_entities(full)
    hidden_entities=[e for e in entities if e.get('8')=='Cut' and e.get('6')=='HIDDEN2']
    assert hidden_entities and all(e.get('62')=='2' for e in hidden_entities)
    p.GenerateFoldedViews=False;d.recompute()
    assert not p.ViewSketch.GeometryCount and not p.HiddenViewSketch.GeometryCount
    assert signature(p.CutSketch.Geometry)==cut_signature
    only=Path(tmp)/'flat.dxf';export_group(p,str(only))
    assert not any(e.get('8')=='Cut' and e.get('6')=='HIDDEN2' for e in dxf_entities(only))
    assert len(dxf_entities(only))<len(entities)
    ensure_view_options(p,True,30.);d.recompute()
    assert names==(p.ViewSketch.Name,p.HiddenViewSketch.Name)
    assert signature(p.CutSketch.Geometry)==cut_signature
    oldview=signature(p.ViewSketch.Geometry)
    source.Shape=model(70.);d.recompute()
    assert p.UpdateStatus=='Up to date' and signature(p.ViewSketch.Geometry)!=oldview
    path=str(Path(tmp)/'Views.FCStd');d.saveAs(path);App.closeDocument(d.Name)
    d=App.openDocument(path);p=d.getObject('CSMNominalUnfold');d.recompute()
    assert p.GenerateFoldedViews and p.ViewSpacing.Value==30. and p.ViewSketch.GeometryCount
    App.closeDocument(d.Name)
print('Folded view HLR, tangent omission, alignment, rotation, DXF, toggle, source update and save/reopen passed.')
