"""Full-area flange contact, connected tangent reliefs and mirrored skin."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import FreeCAD as App,Part
from FreeCAD import Vector as V
from campsmith_sheetmetal.flange import create_flange,upstream
from campsmith_sheetmetal.flange_offsets import flange_offset_endpoints
from campsmith_sheetmetal.engine import flatten,_hidden_bend_panels
from campsmith_sheetmetal.projection import calculate,export_group
from campsmith_sheetmetal.feature import create_feature
try:upstream()
except ValueError:
    print("SKIP: installed SheetMetal add-on required.");sys.exit(0)

d=App.newDocument('HiddenPanelContact')
b=d.addObject('PartDesign::Body','Body')
base=b.newObject('PartDesign::FeaturePython','Plate')
W,L,H,t=44.,24.,8.,2.
base.Shape=Part.makeBox(W,L,t,V(0,-L,0));d.recompute()
def select(o,predicate):
    names=['Edge'+str(i) for i,e in enumerate(o.Shape.Edges,1) if predicate(e.BoundBox)]
    assert len(names)==1,names
    return names
def gap_towards(obj,axis,value):
    _,a,z=flange_offset_endpoints(obj,False)[0]
    setattr(obj,'gap1' if a.dot(axis)>z.dot(axis) else 'gap2',value)
    d.recompute()
f=create_flange(d,base,select(base,lambda bb:abs(bb.XLength-W)<1e-6 and abs(bb.YMin+L)<1e-6 and abs(bb.ZMin)<1e-6))
f.length=H+t;f.LengthSpec='Outer Sharp'
d.recompute();gap_towards(f,V(1,0,0),t)
g=create_flange(d,f,select(f,lambda bb:abs(bb.ZLength-H)<1e-6 and abs(bb.XMin-(W-t))<1e-6 and abs(bb.YMin+L)<1e-6))
g.length=H+t;g.LengthSpec='Outer Sharp'
d.recompute();gap_towards(g,V(0,0,1),1.)
h=create_flange(d,g,select(g,lambda bb:abs(bb.YLength-L)<1e-6 and abs(bb.XMin-W)<1e-6 and abs(bb.ZMin)<1e-6))
h.length=H+t;h.LengthSpec='Outer Sharp';d.recompute()
assert h.Shape.isValid() and len(h.Shape.Solids)==1
before=h.Shape.copy()
area=W*L+(W-t)*H+(H-1)*H+L*H
def check(shape,expected,bend_count,relief_count,source):
    roots=[i for i,face in enumerate(shape.Faces,1)
           if face.Surface.TypeId=='Part::GeomPlane' and abs(face.normalAt(0,0).z)>.999
           and face.Area>W*L-1e-6]
    assert len(roots)==2,roots
    for i in roots:
        f,bs,thick=flatten(shape,i)
        assert f.isValid() and len(f.Wires)==1
        assert abs(f.Area-expected)<1e-6 and len(bs)==bend_count and abs(thick-t)<1e-6
        for diameter in (2.,1.,.5):
            cut,bs,thick,n=calculate(shape,i,diameter,apply_relief=True,source=source)
            assert cut.isValid() and len(cut.Wires)==1 and len(bs)==bend_count and n==relief_count
            arcs=[e for e in cut.Edges if e.Curve.TypeId=='Part::GeomCircle']
            assert arcs and all(abs(e.Curve.Radius-diameter/2)<1e-6 for e in arcs)
            # Every arc/line or arc/arc joint is tangent, including the
            # straight connector through the former one-mm notch.
            for arc in arcs:
                for u in (arc.FirstParameter,arc.LastParameter):
                    point=arc.valueAt(u)
                    neighbors=[(e,v) for e in cut.Edges if not e.isSame(arc)
                               for v in (e.FirstParameter,e.LastParameter)
                               if (e.valueAt(v)-point).Length<1e-6]
                    assert len(neighbors)==1
                    e,v=neighbors[0]
                    assert abs(arc.tangentAt(u).dot(e.tangentAt(v)))>1-1e-6
            assert abs(cut.Area-expected)>1e-6
        cut,bs,_,n=calculate(shape,i,automatic=True,apply_relief=False,source=source)
        assert n==0 and abs(cut.Area-expected)<1e-6 and len(bs)==bend_count
    return roots
assert len(_hidden_bend_panels(before,t))==1
roots=check(before,area,3,6,h)
# Actual Part Design body mirror across the unbent symmetry end.
plane=next('Face'+str(i) for i,face in enumerate(before.Faces,1)
           if face.Surface.TypeId=='Part::GeomPlane' and abs(face.BoundBox.YMin)<1e-6
           and abs(face.BoundBox.YMax)<1e-6 and abs(face.Area-W*t)<1e-6)
m=b.newObject('PartDesign::Mirrored','Mirrored')
m.TransformMode='Transform body'
m.MirrorPlane=(h,[plane])
m.Refine=True
d.recompute()
assert m.Shape.isValid() and len(m.Shape.Solids)==1,m.State
assert abs(m.Shape.Volume-2*before.Volume)<1e-6
assert len(_hidden_bend_panels(m.Shape,t))==2
roots=check(m.Shape,2*area,5,10,m)
b.Tip=m;d.recompute()
assert abs(b.Shape.Volume-m.Shape.Volume)<1e-6
# Linked Cut sketch, folded views, DXF and persisted regeneration.
with TemporaryDirectory() as tmp:
    u=create_feature(d,b,'Face'+str(roots[0]),True,2.,2.,True,20.)
    assert u.UpdateStatus=='Up to date' and u.ReliefCount==10,u.UpdateStatus
    assert len(u.UpAngles)+len(u.DownAngles)==5
    assert u.ViewSketch.GeometryCount and u.HiddenViewSketch.GeometryCount
    assert sum(isinstance(g,Part.ArcOfCircle) for g in u.CutSketch.Geometry)>=20
    path=Path(tmp)/'ContactMirror.dxf';export_group(u,str(path))
    assert path.stat().st_size>1000
    u.ApplyRelief=False;d.recompute()
    assert u.UpdateStatus=='Up to date' and u.ReliefCount==0
    u.ApplyRelief=True;d.recompute()
    model=Path(tmp)/'ContactMirror.FCStd';d.saveAs(str(model))
    name=u.Name;App.closeDocument(d.Name);d=App.openDocument(str(model));d.recompute()
    u=d.getObject(name)
    assert u.UpdateStatus=='Up to date' and u.ReliefCount==10
    assert len(u.UpAngles)+len(u.DownAngles)==5
App.closeDocument(d.Name)
print('Hidden contact skin, native body mirror, exact tangent relief diameters, sketches, views, DXF and save/reopen passed.')
