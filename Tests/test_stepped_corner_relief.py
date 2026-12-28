"""Covered flange's offset step: a three-arc relief and straight side gap."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import FreeCAD as App,Part
from FreeCAD import Vector as V
from campsmith_sheetmetal.flange import create_flange,upstream
from campsmith_sheetmetal.flange_offsets import flange_offset_endpoints
from campsmith_sheetmetal.engine import flatten
from campsmith_sheetmetal.relief import _stepped_relief_corner
from campsmith_sheetmetal.projection import calculate,export_group
from campsmith_sheetmetal.feature import create_feature
try: upstream()
except ValueError:
    print('SKIP: installed SheetMetal add-on required.');sys.exit(0)
TOL=1e-6
def near(a,b):return (a-b).Length<TOL
def linear_edge(shape,a,b):
    return any(e.Curve.TypeId=='Part::GeomLine'
               and ((near(e.valueAt(e.FirstParameter),a) and near(e.valueAt(e.LastParameter),b))
                    or (near(e.valueAt(e.FirstParameter),b) and near(e.valueAt(e.LastParameter),a)))
               for e in shape.Edges)

def arc_at(shape,center,r,a,b):
    return any(e.Curve.TypeId=='Part::GeomCircle' and near(e.Curve.Center,center)
               and abs(e.Curve.Radius-r)<TOL
               and ((near(e.valueAt(e.FirstParameter),a) and near(e.valueAt(e.LastParameter),b))
                    or (near(e.valueAt(e.FirstParameter),b) and near(e.valueAt(e.LastParameter),a)))
               for e in shape.Edges)

for t in (1.,2.,3.):
    d=App.newDocument('Stepped')
    b=d.addObject('PartDesign::Body','Body')
    base=b.newObject('PartDesign::FeaturePython','Plate')
    W,L,H=44.,24.,10.
    base.Shape=Part.makeBox(W,L,t,V(0,-L,0));d.recompute()
    def select(o,predicate):
        names=['Edge'+str(i) for i,e in enumerate(o.Shape.Edges,1) if predicate(e.BoundBox)]
        assert len(names)==1,names
        return names
    def offset_towards(obj,axis,value,kind):
        _,a,z=flange_offset_endpoints(obj,False)[0]
        setattr(obj,kind+('1' if a.dot(axis)>z.dot(axis) else '2'),value)
        d.recompute()
    f=create_flange(d,base,select(base,lambda bb:abs(bb.XLength-W)<TOL and abs(bb.YMin+L)<TOL and abs(bb.ZMin)<TOL))
    f.length=H+t;f.LengthSpec='Outer Sharp';d.recompute()
    offset_towards(f,V(1,0,0),t,'gap')
    g=create_flange(d,f,select(f,lambda bb:abs(bb.YLength-L)<TOL and abs(bb.XMin-W)<TOL and abs(bb.ZMin)<TOL))
    g.length=H+t;g.LengthSpec='Outer Sharp';d.recompute()
    offset_towards(g,V(0,-1,0),t,'extend')
    shape=g.Shape
    expected=W*L+(W-t)*H+(L+t)*H
    roots=[i for i,face in enumerate(shape.Faces,1)
           if face.Surface.TypeId=='Part::GeomPlane' and abs(face.Area-W*L)<TOL]
    assert len(roots)==2 and shape.isValid() and len(shape.Solids)==1
    results={}
    for i in roots:
        flat,bends,thick=flatten(shape,i)
        assert abs(flat.Area-expected)<TOL and len(bends)==2 and abs(thick-t)<TOL
        endpoints=[]
        for bend in bends:
            e=bend.line
            a,z=e.valueAt(e.FirstParameter),e.valueAt(e.LastParameter)
            for p,q in ((a,z),(z,a)):
                endpoints.append((V(p.x,p.y,0),[(q-p).normalize()]))
        matches=[(p,q,corner) for p,pd in endpoints for q,qd in endpoints
                 if (corner:=_stepped_relief_corner(flat,p,pd,q,qd,t)) is not None]
        assert len(matches)==1,matches
        p,q,corner=matches[0]
        u,w,shoulder,_,_=corner
        assert linear_edge(flat,p,q) and linear_edge(flat,q,shoulder)
        for diameter in (t*.5,t,t*1.5):
            r=diameter/2
            cut,bs,_,n=calculate(shape,i,diameter,apply_relief=True,source=g)
            assert cut.isValid() and len(cut.Wires)==1 and len(bs)==2 and n==4
            assert linear_edge(cut,p-w*r,q-w*r)
            assert linear_edge(cut,q+u*r,shoulder+u*r)
            assert arc_at(cut,q,r,q-w*r,q+u*r)
            arcs=[e for e in cut.Edges if e.Curve.TypeId=='Part::GeomCircle']
            assert len(arcs)==9 and all(abs(e.Curve.Radius-r)<TOL for e in arcs)
            # Exact bend endpoint clipping and tangent connections on both skins.
            assert any(near(v.Point,p-u*r) for bend in bs for v in bend.line.Vertexes)
            assert any(near(v.Point,q-w*r) for bend in bs for v in bend.line.Vertexes)
            for arc in arcs:
                for k in (arc.FirstParameter,arc.LastParameter):
                    neighbors=[(e,h) for e in cut.Edges if not e.isSame(arc)
                               for h in (e.FirstParameter,e.LastParameter) if near(e.valueAt(h),arc.valueAt(k))]
                    assert len(neighbors)==1
                    e,h=neighbors[0]
                    assert abs(arc.tangentAt(k).dot(e.tangentAt(h)))>1-1e-6
            if diameter in results:assert abs(results[diameter]-cut.Area)<TOL
            results[diameter]=cut.Area
            off,off_bends,_,n=calculate(shape,i,diameter,apply_relief=False,source=g)
            assert n==0 and abs(off.Area-flat.Area)<TOL
            assert linear_edge(off,p,q) and linear_edge(off,q,shoulder)
            assert not any(e.Curve.TypeId=='Part::GeomCircle' for e in off.Edges)
    if t==2.:
        with TemporaryDirectory() as tmp:
            feature=create_feature(d,b,'Face'+str(roots[0]),True,t,2.,True)
            assert feature.UpdateStatus=='Up to date' and feature.ReliefCount==4
            assert sum(isinstance(g,Part.ArcOfCircle) for g in feature.CutSketch.Geometry)==9
            path=Path(tmp)/'step.dxf';export_group(feature,str(path))
            assert path.stat().st_size>1000
            feature.ApplyRelief=False;d.recompute()
            assert feature.UpdateStatus=='Up to date' and feature.ReliefCount==0
            assert not any(isinstance(g,Part.ArcOfCircle) for g in feature.CutSketch.Geometry)
    App.closeDocument(d.Name)
print('Stepped covered-flange corner: exact D/2 clearances, both skins, manual/automatic radii, OFF outline, Cut sketch and DXF passed.')
