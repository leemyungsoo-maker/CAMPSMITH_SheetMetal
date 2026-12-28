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
    # Match the specified extended-corner shape: three arcs of R=D/2
    # and a tangent segment parallel to one bend, offset by R.
    for diameter in (1.,2.,3.,4.):
        r=diameter/2
        cut,rb,_,n=calculate(s,i,diameter)
        assert n==4 and cut.isValid()
        arcs=[e for e in cut.Edges if e.Curve.TypeId=='Part::GeomCircle']
        assert len(arcs)==12 and all(abs(e.Curve.Radius-r)<TOL for e in arcs)
        assert all(abs(b.line.Length-(100-2*r))<TOL for b in rb)
        for x,y in ((8.,8.),(8.,108.),(108.,8.),(108.,108.)):
            center=V(x,y,0)
            a=next(e for e in arcs if (e.Curve.Center-center).Length<TOL)
            assert abs(a.Length-4*math.pi*r/3)<TOL
        segments=[e for e in cut.Edges if e.Curve.TypeId=='Part::GeomLine'
                  and abs(e.Length-(2-r))<TOL] if r<2 else []
        if r<2:
            assert len(segments)==4
            for e in segments:
                # For this tray, the completed relief follows a horizontal
                # or vertical bend line exactly one radius away.
                m=e.CenterOfMass
                if e.BoundBox.XLength>TOL:
                    assert abs(min(abs(m.y-8),abs(m.y-108))-r)<TOL
                else:
                    assert abs(min(abs(m.x-8),abs(m.x-108))-r)<TOL
        # No relief is added or edge altered when the option is disabled.
        assert abs(cut.Area)<expected and cut.Area>expected-100.
# The recognition scales with sheet thickness, rather than hard-coding 2 mm.
for thickness in (1.5,3.):
    test=tray(thickness,thickness,60.,5.)
    assert len(flange_corner_contacts(test,thickness))==4
    for i,f in enumerate(test.Faces,1):
        if f.Surface.TypeId=='Part::GeomPlane' and abs(f.Area-3600.)<TOL:
            f,bends,t=flatten(test,i)
            assert abs(t-thickness)<TOL and len(bends)==4
            assert abs(f.Area-(3600.+2*60*5+2*(60+2*thickness)*5))<TOL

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
    App.closeDocument(doc.Name)
print('Flush contacting flange extensions, inside/outside references, visible seams and DXF passed.')
