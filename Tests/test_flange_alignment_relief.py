"""Aligned physical offsets and small-gap relief on a generic contact model."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import FreeCAD as App,Part
from FreeCAD import Vector as V
from campsmith_sheetmetal.flange import create_flange,upstream
from campsmith_sheetmetal.flange_offsets import flange_offset_endpoints
from campsmith_sheetmetal.projection import calculate,export_group
from campsmith_sheetmetal.feature import create_feature
from campsmith_sheetmetal.engine import _outer_bend_faces,_tangent_graph,flange_corner_contacts
try:upstream()
except ValueError:
    print("SKIP: installed SheetMetal add-on required.")
    sys.exit(0)
d=App.newDocument('ContactRelief')
b=d.addObject('PartDesign::Body','Body')
base=b.newObject('PartDesign::FeaturePython','Plate')
base.Shape=Part.makeBox(80,60,2,V(-40,-30,50))
d.recompute()
def select(o,pred):
    return ['Edge'+str(i) for i,e in enumerate(o.Shape.Edges,1) if pred(e.BoundBox)]
def spans(s):
    return sorted((f.BoundBox.ZMin,f.BoundBox.ZMax) for i in _outer_bend_faces(s.Faces,_tangent_graph(s))
                  for f in [s.Faces[i]] if abs(f.Surface.Axis.z)>.99)
def span_check(s,lo,hi):
    values=spans(s)
    assert len(values)==2 and all(abs(a-lo)<1e-5 and abs(z-hi)<1e-5 for a,z in values),values
f=create_flange(d,base,select(base,lambda bb:bb.YLength>59.9 and bb.ZMax==50))
f.length=50.;f.LengthSpec='Outer Sharp';d.recompute()
assert f.AlignABDirections and f.ReliefAllEnds and not f.ReliefCuts
# Full free edges do not gain a cut simply because the relief option is on.
vol=f.Shape.Volume
f.ReliefCuts=True;d.recompute()
assert abs(f.Shape.Volume-vol)<1e-6
f.ReliefCuts=False;d.recompute()
g=create_flange(d,f,select(f,lambda bb:bb.XLength>79.9 and bb.YMin==30 and bb.ZMax==50))
g.length=10.;g.LengthSpec='Outer Sharp';g.extend1=2.;g.extend2=2.;d.recompute()
names=select(g,lambda bb:bb.ZLength>20 and abs(abs(bb.XMin)-40)<.001 and abs(bb.YMin-30)<.001)
assert len(names)==2
names.sort(key=lambda name:-g.Shape.getElement(name).BoundBox.XMin)
h=create_flange(d,g,names)
h.length=10.;h.LengthSpec='Outer Sharp';h.gap1=8.;h.gap2=0.;d.recompute()
# The first edge establishes the coordinate direction for both parallel edges.
ends=flange_offset_endpoints(h,False)
axis=(ends[0][2]-ends[0][1]).normalize()
assert (ends[1][2]-ends[1][1]).normalize().dot(axis)>.999999
a_lower=axis.z>0
def expected(gap_a,gap_b):
    return (2+(gap_a if a_lower else gap_b),42-(gap_b if a_lower else gap_a))
span_check(h.Shape,*expected(8,0))
# Legacy independent edge orientation remains available.
h.AlignABDirections=False;d.recompute()
legacy=flange_offset_endpoints(h,False)
assert len(legacy)==2 and h.Shape.isValid()
h.AlignABDirections=True;d.recompute()
for gap in (0.,1.):
    h.gap1=8. if a_lower else gap
    h.gap2=gap if a_lower else 8.
    h.ReliefCuts=True;h.ReliefAllEnds=False;d.recompute()
    native=h.Shape.copy()
    h.ReliefAllEnds=True;d.recompute()
    modified=h.Shape.copy()
    assert modified.isValid() and len(modified.Solids)==1
    assert native.Volume-modified.Volume>1.,(gap,native.Volume,modified.Volume)
    cover=Part.makeBox(84,2,10,V(-42,30,42))
    assert abs(native.common(cover).Volume-modified.common(cover).Volume)<1e-6
    span_check(modified,10,42-gap)
    assert len(flange_corner_contacts(modified,2.))==2
    roots=[i for i,face in enumerate(modified.Faces,1)
           if face.Surface.TypeId=='Part::GeomPlane' and face.Area>4799]
    assert len(roots)==2
    results={}
    for i in roots:
        for relief in (False,True):
            flat,bends,t,n=calculate(modified,i,automatic=True,apply_relief=relief,source=h)
            arcs=[e for e in flat.Edges if e.Curve.TypeId=='Part::GeomCircle']
            radii=sorted(round(e.Curve.Radius,6) for e in arcs)
            print("contact",gap,i,relief,n,flat.Area,len(flat.Wires),radii)
            assert flat.isValid() and len(bends)==5 and len(flat.Wires)==1
            # Four modeled reliefs must survive even with automatic relief OFF;
            # their original R0.5 arcs stay in the exterior cut wire.
            assert radii.count(.5)==4,(gap,i,relief,radii)
            if relief:
                assert sum(bend.native_relief for bend in bends)==2
                assert n==4 and radii.count(2.)==2 and radii.count(1.)==10
            else:assert n==0 and len(arcs)==4
            if relief in results:
                area,prior=results[relief]
                assert abs(area-flat.Area)<1e-5 and prior==radii
            results[relief]=(flat.Area,radii)
    # Verify the actual output sketch and an editable DXF, not only the BRep.
    if gap==0:
        with TemporaryDirectory() as tmp:
            u=create_feature(d,b,'Face'+str(roots[0]),True,2.,2.,True)
            assert u.UpdateStatus=='Up to date' and u.ReliefCount==4
            assert sum(isinstance(g,Part.ArcOfCircle) and abs(g.Radius-.5)<1e-5 for g in u.CutSketch.Geometry)==4
            path=Path(tmp)/'relief.dxf'
            export_group(u,str(path))
            assert path.stat().st_size>1000
            for name in [u.Name]+[sk.Name for sk in d.Objects if getattr(sk,'CSMOwner',None)==u]:
                d.removeObject(name)
            d.recompute()
    h.ReliefAllEnds=False;d.recompute()
    assert abs(h.Shape.Volume-native.Volume)<1e-6
h.ReliefAllEnds=True;d.recompute()
with TemporaryDirectory() as tmp:
    path=str(Path(tmp)/'Contact.FCStd')
    d.saveAs(path);App.closeDocument(d.Name)
    d=App.openDocument(path);d.recompute()
    h=d.getObject('Flange002')
    assert h.AlignABDirections and h.ReliefAllEnds and h.ReliefCuts
    assert h.Shape.isValid()
App.closeDocument(d.Name)
print('Parallel physical gaps, zero/one-mm relief, cover preservation, development and persistence passed.')

for mode in ('Material Outside','Material Inside'):
    d=App.newDocument('Extra')
    p=d.addObject('Part::Feature','Plate')
    p.Shape=Part.makeBox(80,60,2,V(-40,-30,0));d.recompute()
    f=create_flange(d,p,['Edge2','Edge6'])
    f.BendType=mode; f.extend1=3.;f.extend2=0.;d.recompute()
    assert f.Shape.isValid() and len(f.Shape.Solids)==1
    _,a,b=flange_offset_endpoints(f,False)[0]; v=(b-a).normalize()
    values=[q.Point.dot(v) for q in f.Shape.Vertexes]
    assert abs(min(values)-min(a.dot(v),b.dot(v))+3)<1e-6,values
    for face in f.Shape.Faces:
        if face.Surface.TypeId=='Part::GeomPlane' and abs(face.normalAt(0,0).x)>.99 and face.BoundBox.ZLength>5:
            vals=[q.Point.dot(v) for q in face.Vertexes]
            assert abs(min(vals)-a.dot(v)+3)<1e-5,vals
    f.extend1=0.;f.extend2=3.;d.recompute()
    assert f.Shape.isValid()
    vals=[q.Point.dot(v) for q in f.Shape.Vertexes]
    assert abs(max(vals)-b.dot(v)-3)<1e-6
    f.extend2=0.;f.AutoMiter=True;f.gap1=2.;d.recompute();assert f.Shape.isValid()
    App.closeDocument(d.Name)
print('parallel extensions and Auto Miter passed')
