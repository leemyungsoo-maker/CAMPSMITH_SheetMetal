import FreeCAD as App,Part
from types import SimpleNamespace as NS
from campsmith_sheetmetal.flange import create_flange
from campsmith_sheetmetal.bend_slit import create_slit,resolve
from campsmith_sheetmetal.feature import create_feature,ensure_view_options
from campsmith_sheetmetal.projection import calculate,export_group
from campsmith_sheetmetal.slit_geometry import points
from campsmith_sheetmetal.dxf import write_dxf
V=App.Vector
doc=App.newDocument("NewFeatures")
p=doc.addObject("Part::Feature","Plate");p.Shape=Part.makeBox(100,80,2);doc.recompute()
f=create_flange(doc,p,["Edge2"])
for gap,ext,relief,expected in [(5,5,True,4),(5,3,False,3),(5,7,False,5),(5,0,False,0),(0,5,False,0),(5,5,False,5)]:
    f.gap1=gap;f.extend1=ext;f.ReliefCuts=relief;doc.recompute()
    for i,face in enumerate(f.Shape.Faces,1):
        if face.Surface.TypeId=="Part::GeomPlane" and face.Area>7000:
            flat,_,_,_=calculate(f.Shape,i,apply_relief=False,source=f)
            extra=[e.Length for e in flat.Edges if not any(e.isSame(x) for fac in flat.Faces for x in fac.Edges)]
            assert abs(sum(extra)-expected)<1e-5,(gap,ext,relief,extra)
f.gap1=5;f.extend1=5;f.gap2=6;f.extend2=4
for native,expected in [(False,9),(True,7)]:
    f.ReliefCuts=native;doc.recompute()
    for apply in (False,True):
        for i,face in enumerate(f.Shape.Faces,1):
            if face.Surface.TypeId=="Part::GeomPlane" and face.Area>7000:
                flat,_,_,_=calculate(f.Shape,i,2,apply_relief=apply,source=f)
                extra=[e.Length for e in flat.Edges if not any(e.isSame(x) for fac in flat.Faces for x in fac.Edges)]
                assert abs(sum(extra)-expected)<1e-5,(native,apply,i,extra)
f.gap1=f.gap2=f.extend1=f.extend2=0;f.ReliefCuts=False;doc.recompute()
part=doc.addObject("Part::Feature","Holes")
part.Shape=f.Shape.cut(Part.makeCylinder(4,4,V(50,5,-1)));doc.recompute()
hole=next("Edge"+str(i) for i,e in enumerate(part.Shape.Edges,1) if e.Curve.TypeId=="Part::GeomCircle" and abs(e.Curve.Radius-4)<1e-6)
bend=next("Edge"+str(i) for i,e in enumerate(part.Shape.Edges,1) if e.Curve.TypeId=="Part::GeomLine" and e.Length>70 and abs(e.CenterOfMass.x)<1e-6 and abs(e.CenterOfMass.z-2)<1e-6)
root=next(i for i,face in enumerate(part.Shape.Faces,1) if face.Surface.TypeId=="Part::GeomPlane" and face.Area>7000)
before=part.Shape.Volume
slit=create_slit(doc,part,bend,[hole],True,0,1,0,0)
assert abs(slit.Shape.Length-8)<1e-6
pattern=create_feature(doc,part,"Face"+str(root),False,2,2,True,20,directions=["Top"])
assert pattern.UpdateStatus=="Up to date"
assert len(pattern.BendSlits)==1 and pattern.BendSlits[0]==slit
assert abs(sum(g.length() for g in pattern.BendUpSketch.Geometry+pattern.BendDownSketch.Geometry)-72)<1e-5
assert part.Shape.Volume==before
# A relief boolean returns a compound of planar faces, which must still
# classify both sides of the laser slit as material.
for i,face in enumerate(part.Shape.Faces,1):
    if face.Area>7000 and face.Surface.TypeId=="Part::GeomPlane":
        flat,bs,_,_=calculate(part.Shape,i,2,apply_relief=True,source=part,slits=[slit])
        cuts=[e.Length for e in flat.Edges if not any(e.isSame(x) for f in flat.Faces for x in f.Edges)]
        assert abs(sum(cuts)-8)<1e-5,(i,cuts)
        assert abs(sum(b.line.Length for b in bs)-70)<1e-5
assert pattern.ShowTopView and not pattern.ShowRightView
slit.ExtendB=2;doc.recompute()
assert pattern.UpdateStatus=="Up to date" and abs(sum(g.length() for g in pattern.BendUpSketch.Geometry+pattern.BendDownSketch.Geometry)-70)<1e-5
export_group(pattern,"/tmp/csm_slit_regression.dxf")
ensure_view_options(pattern,True,20,[]);doc.recompute();assert pattern.ViewSketch.GeometryCount==0
# Draft objects' documented properties, as they exist in the GUI.
view=NS(FontSize=2.5,ScaleMultiplier=1.,ArrowSize=1.5,TextSpacing=.5,ExtOvershoot=1.,Decimals=2,Override="",ShowUnit=False,TextPosition=V(),UnitOverride="")
dim=NS(Proxy=NS(Type="LinearDimension"),ViewObject=view,Normal=V(0,0,1),Start=V(0,0,0),End=V(100,0,0),Dimline=V(50,-10,0),Direction=V(1,0,0),LinkedGeometry=[],Diameter=False)
ang=NS(Proxy=NS(Type="AngularDimension"),ViewObject=view,Normal=V(0,0,1),Center=V(0,0,0),Dimline=V(10,10,0),FirstAngle=0,LastAngle=90)
txt=NS(Proxy=NS(Type="Text"),ViewObject=NS(FontSize=3,ScaleMultiplier=1.,Justification="Left",LineSpacing=1.5),Placement=App.Placement(V(0,50,0),App.Rotation()),Text=["SUS304","2T"])
write_dxf("/tmp/csm_annotation_regression.dxf",[],[],2.,annotations=[dim,ang,txt])
# Preserve editable Korean text and dimension overrides in the ASCII DXF
# stream using standard Unicode escape sequences and a separate TTF style.
txt.Text=["품명: 난로","재질: SUS304","두께: 2T"]
view.Override="전체 길이: $dim"
write_dxf("/tmp/csm_korean_annotation_regression.dxf",[],[],2.,annotations=[dim,txt])
with open("/tmp/csm_korean_annotation_regression.dxf","r",encoding="ascii") as fp:
    raw=fp.read()
assert r"\U+D488\U+BA85" in raw and r"\U+C804\U+CCB4" in raw and "CSM_KOREAN" in raw

doc.saveAs("/tmp/csm_slit_regression.FCStd");App.closeDocument(doc.Name)
doc=App.openDocument("/tmp/csm_slit_regression.FCStd");doc.recompute()
assert doc.getObject("CSMNominalUnfold").UpdateStatus=="Up to date"
print("Bend slit, collapsed seams, view toggles and DXF: OK")
