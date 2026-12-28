"""Synthetic flush-contact tray: preserve flange extensions and corner seams."""
import sys,math
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import FreeCAD as App,Part,Sketcher
from FreeCAD import Vector as V
from campsmith_sheetmetal.engine import flatten,flange_corner_contacts
from campsmith_sheetmetal.folded_views import project_hlr
from campsmith_sheetmetal.feature import create_feature
from campsmith_sheetmetal.projection import export_group,calculate

TOL=1e-5
def sector(t=2.,width=100.):
    # Sharp inside radius, outer radius=t; extruded quarter-disc bend.
    a,b,c=V(0,0,0),V(-t,0,t),V(0,0,t)
    m=V(-t/math.sqrt(2),0,t-t/math.sqrt(2))
    return Part.Face(Part.Wire([Part.Arc(a,m,b).toShape(),Part.makeLine(b,c),Part.makeLine(c,a)])).extrude(V(0,width,0))

def tray(t=2.,extension=2.,width=100.,height=8.):
    bend=sector(t,width)
    shape=Part.makeBox(width,width,t)
    # Fuse the four bends to the base, then the two short walls, and the
    # two extended walls. Refine each wall/bend pair but retain contact
    # seams in the final union just as Make Wall does.
    for angle,origin in [(0,V()),(90,V(width,0,0)),(180,V(width,width,0)),(270,V(0,width,0))]:
        # local sector extends -X, +Y, so 90: extends -Y, -X.
        local=bend.transformed(App.Placement(origin,App.Rotation(V(0,0,1),angle)).toMatrix(),True)
        shape=shape.fuse(local)
    for x in (-t,width):
        shape=shape.fuse(Part.makeBox(t,width,height,V(x,0,t)))
    for y in (-t,width):
        shape=shape.fuse(Part.makeBox(width+2*extension,t,height,V(-extension,y,t)))
    return shape

s=tray()
assert s.isValid() and len(s.Solids)==1
assert len(flange_corner_contacts(s,2.))==4,flange_corner_contacts(s,2.)
expected=10000+2*100*8+2*104*8
roots=[i for i,f in enumerate(s.Faces,1)
       if f.Surface.TypeId=='Part::GeomPlane' and f.Area>9999]
assert len(roots)==2
for i in roots:
    flat,bends,t,frame=flatten(s,i,True)
    assert abs(flat.Area-expected)<TOL
    assert len(bends)==4 and abs(t-2)<TOL
    assert sorted(round(e.Length,5) for e in flat.Edges).count(104.)==2
    assert sorted(round(e.Length,5) for e in flat.Edges).count(100.)==2
    assert abs(flat.BoundBox.XLength-116)<TOL and abs(flat.BoundBox.YLength-116)<TOL
    assert all(abs(abs(b.angle)-90)<TOL for b in bends)
    # Manufacturer rule: centre and ordinary side D/2; extended side D.
    for diameter in (1.,2.,3.,4.):
        r=diameter/2
        cut,rb,_,n=calculate(s,i,diameter)
        assert n==4 and cut.isValid()
        arcs=[e for e in cut.Edges if e.Curve.TypeId=='Part::GeomCircle']
        assert len(arcs)==12
        assert sum(abs(e.Curve.Radius-r)<TOL for e in arcs)==8
        assert sum(abs(e.Curve.Radius-diameter)<TOL for e in arcs)==4
        assert all(abs(b.line.Length-(100-2*r))<TOL for b in rb)
        assert cut.Area<expected
        gap,gb,_,n=calculate(s,i,diameter,apply_relief=False)
        assert n==0 and gap.isValid()
        assert abs(gap.Area-(expected-4*2*r))<TOL
        assert all(e.Curve.TypeId=='Part::GeomLine' for e in gap.Edges)
        assert all(abs(b.line.Length-100)<TOL for b in gb)
    auto,_,_,n=calculate(s,i,999.,automatic=True,apply_relief=True)
    assert n==4 and abs(auto.Area-calculate(s,i,2.)[0].Area)<TOL
# The recognition scales with sheet thickness, rather than hard-coding 2 mm.
for thickness in (1.5,3.):
    test=tray(thickness,thickness,60.,5.)
    assert len(flange_corner_contacts(test,thickness))==4
    for i,f in enumerate(test.Faces,1):
        if f.Surface.TypeId=='Part::GeomPlane' and abs(f.Area-3600.)<TOL:
            f,bends,t=flatten(test,i)
            assert abs(t-thickness)<TOL and len(bends)==4
            assert abs(f.Area-(3600.+2*60*5+2*(60+2*thickness)*5))<TOL
            auto,_,_,n=calculate(test,i,automatic=True,apply_relief=True)
            assert n==4
            radii=[e.Curve.Radius for e in auto.Edges if e.Curve.TypeId=='Part::GeomCircle']
            assert sum(abs(r-thickness)<TOL for r in radii)==4
            assert sum(abs(r-thickness/2)<TOL for r in radii)==8

# Looking toward the +X face: surviving corner seams at y=0 and 100
# must be visible, including the entire 8 mm wall height.
view=s.transformed(App.Placement(V(),App.Rotation(V(0,1,0),-90)).toMatrix(),True)
v,h=project_hlr(view,2.)
for y in (0.,100.):
    for z in (-3.,-5.,-9.):
        pt=Part.Vertex(V(z,y,0))
        assert any(e.distToShape(pt)[0]<TOL for e in v)
        assert not any(e.distToShape(pt)[0]<TOL for e in h)
# A plain tray without touching extensions must not acquire phantom seams.
# A positive gap is modeled on the shorter pair for this check.
simple=Part.makeBox(100,100,2).fuse(sector())
assert not flange_corner_contacts(simple,2.)
# Check linked feature and DXF from either inside/outside reference.
with TemporaryDirectory() as tmp:
    doc=App.newDocument('ContactTray')
    source=doc.addObject('Part::Feature','Tray')
    source.Shape=s
    doc.recompute()
    for i in roots:
        u=create_feature(doc,source,'Face'+str(i),False,2.,2.,True,20.)
        assert u.UpdateStatus=='Up to date',u.UpdateStatus
        assert u.AutoReliefDiameter and abs(u.EffectiveReliefDiameter.Value-2.)<TOL
        assert u.ViewSketch.GeometryCount and u.HiddenViewSketch.GeometryCount
        path=Path(tmp)/('view'+str(i)+'.dxf')
        export_group(u,str(path))
        assert path.stat().st_size>1000
        u.ApplyRelief=True
        u.ReliefDiameter=2.
        doc.recompute()
        assert u.UpdateStatus=='Up to date' and u.ReliefCount==4
        assert sum(isinstance(g,Part.ArcOfCircle) for g in u.CutSketch.Geometry)==12,(u.CutSketch.GeometryCount,[type(g).__name__ for g in u.CutSketch.Geometry])
        export_group(u,str(path))
        assert path.stat().st_size>1000
        u.AutoReliefDiameter=False
        u.ReliefDiameter=1.
        doc.recompute()
        assert u.UpdateStatus=='Up to date' and abs(u.EffectiveReliefDiameter.Value-1.)<TOL
        u.ApplyRelief=False
        doc.recompute()
        assert u.UpdateStatus=='Up to date' and u.ReliefCount==0
        assert not any(isinstance(g,Part.ArcOfCircle) for g in u.CutSketch.Geometry)
    App.closeDocument(doc.Name)
print('Flush contacting flange extensions, inside/outside references, visible seams and DXF passed.')
