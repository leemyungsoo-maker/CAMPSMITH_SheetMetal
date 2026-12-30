"""Editable output sketches and export collection. No 3D feature is created."""
from math import pi,cos,sin,radians
import FreeCAD as App
import Part
from FreeCAD import Vector
from .engine import flatten
from .relief import add_reliefs,clip_bend_lines
from .dxf import label_layout,write_dxf

# Single-stroke CAD-style numeric labels. DXF exports real TEXT, not strokes.
GLYPHS={
'0': [[(0.1,0),(0,0.12),(0,.88),(.1,1),(.5,1),(.6,.88),(.6,.12),(.5,0),(.1,0)]],
'1': [[(.12,.78),(.33,1),(.33,0)],[(.1,0),(.56,0)]],
'2': [[(0,.82),(.12,1),(.48,1),(.6,.83),(.6,.68),(0,0),(.6,0)]],
'3': [[(0,1),(.59,1),(.32,.52),(.52,.52),(.6,.38),(.6,.12),(.48,0),(.12,0),(0,.1)]],
'4': [[(.48,0),(.48,1),(0,.35),(.6,.35)]],
'5': [[(.6,1),(0,1),(0,.52),(.47,.52),(.6,.39),(.6,.12),(.47,0),(.1,0),(0,.1)]],
'6': [[(.57,.95),(.43,1),(.1,.83),(0,.48),(0,.12),(.12,0),(.49,0),(.6,.12),(.6,.4),(.49,.53),(0,.53)]],
'7': [[(0,1),(.6,1),(.18,0)]],
'8': [[(.12,.5),(0,.65),(0,.88),(.12,1),(.48,1),(.6,.88),(.6,.65),(.48,.5),(.12,.5),(0,.35),(0,.12),(.12,0),(.48,0),(.6,.12),(.6,.35),(.48,.5)]],
'9': [[(.6,.47),(.12,.47),(0,.6),(0,.88),(.12,1),(.49,1),(.6,.88),(.6,.47),(.49,.15),(.14,0),(0,.05)]],
'-': [[(.04,.48),(.56,.48)]],
'.': [[(.26,0),(.3,.04),(.34,0)]],
}
def _stroke_text(x,y,rotation,text,height):
    angle=radians(rotation); ux=Vector(cos(angle),sin(angle),0); uy=Vector(-sin(angle),cos(angle),0)
    origin=Vector(x,y,0) - ux*(len(text)*.77*height/2)
    geom=[]
    def p(a,b):return origin+ux*(a*height)+uy*(b*height)
    for c in text+'°':
        if c=='°':
            geom.append(Part.Circle(p(.22,.84),Vector(0,0,1),height*.14))
        else:
            for path in GLYPHS.get(c,[]):
                for a,b in zip(path,path[1:]):
                    p1=p(*a);p2=p(*b)
                    if (p2-p1).Length>1e-7:geom.append(Part.LineSegment(p1,p2))
        origin=origin+ux*(.77*height)
    return geom

def _edge_geometry(e):
    if e.Curve.TypeId=='Part::GeomLine':
        return Part.LineSegment(e.valueAt(e.FirstParameter),e.valueAt(e.LastParameter))
    if e.Curve.TypeId=='Part::GeomCircle':
        if abs(e.Length-2*pi*e.Curve.Radius)<1e-6:
            return Part.Circle(e.Curve.Center,Vector(0,0,1),e.Curve.Radius)
        return Part.Arc(e.valueAt(e.FirstParameter),e.valueAt((e.FirstParameter+e.LastParameter)/2),e.valueAt(e.LastParameter))
    raise ValueError("Unrepresentable cut geometry: "+e.Curve.TypeId)

def calculate(shape,face_number,relief_diameter=None,return_frame=False,
              apply_relief=None,automatic=False,source=None,slits=()):
    """Automatic D=t or manual D. Square corner clearance is independent of arcs."""
    result=flatten(shape,face_number,return_frame=return_frame)
    flat,bends,thickness=result[:3]
    if apply_relief is None:
        apply_relief=relief_diameter is not None
    diameter=thickness if automatic or relief_diameter is None else relief_diameter
    if source is not None and apply_relief:
        from .flange import mark_native_relief_bends
        mark_native_relief_bends(source,bends,thickness)
    from .slit_geometry import interior_segments,combine_lines,split_bends
    cut_candidates=[e for bend in bends for e in getattr(bend,"collapsed_cuts",[])]
    if slits:
        from .bend_slit import projected_slits
        cut_candidates.extend(projected_slits(source,bends,slits))
    flat,bends,n=add_reliefs(flat,bends,diameter,thickness,apply_relief=apply_relief)
    cuts=combine_lines([e for line in cut_candidates for e in interior_segments(flat,line)])
    if cuts:
        bends=split_bends(bends,cuts)
        flat=Part.Compound([flat]+cuts)
    return (flat,bends,thickness,n,result[3]) if return_frame else (flat,bends,thickness,n)


def apply_sketch_display_defaults(sketch,cut=False):
    """Keep generated projections as linework; DXF colors are independent."""
    if 'MakeInternals' in sketch.PropertiesList and sketch.MakeInternals:
        sketch.MakeInternals=False
    if cut and App.GuiUp and sketch.ViewObject is not None:
        sketch.ViewObject.LineColor=(0.,0.,0.)
        sketch.ViewObject.PointColor=(0.,0.,0.)


def _sketch(doc,group,name,label,geometry,color):
    if not geometry:return None
    sk=doc.addObject('Sketcher::SketchObject',name)
    sk.Label=label;group.addObject(sk)
    sk.addGeometry(geometry,False)
    apply_sketch_display_defaults(sk,name=='CSMCut')
    if App.GuiUp:
        sk.ViewObject.LineColor=color
        sk.ViewObject.PointColor=color
        sk.ViewObject.LineWidth=2.0
        if 'DrawStyle' in sk.ViewObject.PropertiesList:
            if name=='CSMBendDown':
                try:sk.ViewObject.DrawStyle='Dashed'
                except Exception:pass
    return sk

def _property(obj,kind,name,value,description):
    obj.addProperty(kind,name,'CAMPSMITH',description)
    setattr(obj,name,value)

def projection_geometry(flat,bends,label_height):
    """Generate geometry for all four 2D sketches and angle metadata."""
    cut_geometry=[_edge_geometry(e) for e in flat.Edges]
    positive=[];negative=[];up_angles=[];down_angles=[];labels=[]
    for b in bends:
        a=b.line.valueAt(b.line.FirstParameter);z=b.line.valueAt(b.line.LastParameter)
        (positive if b.angle>=0 else negative).append(Part.LineSegment(a,z))
        (up_angles if b.angle>=0 else down_angles).append(float(b.angle))
        labels+=_stroke_text(*label_layout(a,z,b.angle,label_height),label_height)
    return cut_geometry,positive,negative,labels,up_angles,down_angles

def create_sketches(doc,source,face_name,flat,bends,thickness,relief_count,relief_diameter,label_height=2.0):
    """Legacy snapshot creator, retained for older files and regression tests."""
    cut_geometry,positive,negative,labels,up_angles,down_angles=projection_geometry(flat,bends,label_height)
    group=doc.addObject('App::DocumentObjectGroup','CSMFlatPattern')
    group.Label=source.Label+' - Nominal Unfold'
    _property(group,'App::PropertyBool','CSMFlatPattern',True,'CAMPSMITH flat-pattern group')
    # A source name/face is informative only; the 2D output is a snapshot.
    _property(group,'App::PropertyString','SourceObject',source.Name,'Original source object')
    _property(group,'App::PropertyString','SourceFace',face_name,'Reference face')
    _property(group,'App::PropertyLength','SheetThickness',thickness,'Source sheet thickness')
    _property(group,'App::PropertyLength','ReliefDiameter',relief_diameter or 0.,'Three-arc relief diameter (0 = off)')
    _property(group,'App::PropertyInteger','ReliefCount',relief_count,'Number of unique relief centers')
    _property(group,'App::PropertyLength','LabelHeight',label_height,'Size of bend angle labels')
    _property(group,'App::PropertyFloatList','UpAngles',up_angles,'Angles in positive bend sketch order')
    _property(group,'App::PropertyFloatList','DownAngles',down_angles,'Angles in negative bend sketch order')
    cut=_sketch(doc,group,'CSMCut','Cut',cut_geometry,(0.,0.,0.))
    up=_sketch(doc,group,'CSMBendUp','Bend (+)',positive,(0.,.8,.2))
    down=_sketch(doc,group,'CSMBendDown','Bend (-)',negative,(0.,.8,.2))
    lab=_sketch(doc,group,'CSMBendLabels','Bend Angles',labels,(0.,.8,.2))
    for name,obj in [('CutSketch',cut),('BendUpSketch',up),('BendDownSketch',down),('LabelSketch',lab)]:
        _property(group,'App::PropertyLink',name,obj,'Generated sketch')
    for name in ('CSMFlatPattern','SourceObject','SourceFace','SheetThickness','ReliefDiameter','ReliefCount','CutSketch','BendUpSketch','BendDownSketch','LabelSketch'):
        group.setEditorMode(name,1)
    doc.recompute()
    return group

def _bend_records(sketch,angles):
    if sketch is None:
        if angles:raise ValueError("Bend sketch missing.")
        return []
    if sketch.GeometryCount!=len(angles):
        raise ValueError("Bend geometry count has changed. Regenerate the flat pattern or adjust its angle list.")
    records=[]
    for idx,(g,angle) in enumerate(zip(sketch.Geometry,angles)):
        if sketch.getConstruction(idx):continue
        if g.TypeId!='Part::GeomLineSegment':
            raise ValueError("Bend sketches must contain straight line segments.")
        a=sketch.Placement.multVec(g.StartPoint)
        b=sketch.Placement.multVec(g.EndPoint)
        records.append((a,b,float(angle)))
    return records

def export_group(group,path,annotations=()):
    group.Document.recompute()
    if 'UpdateStatus' in group.PropertiesList:
        if group.UpdateStatus!='Up to date' or 'Invalid' in group.State or 'Touched' in group.State:
            raise ValueError("Cannot export an out-of-date flat pattern: "+group.UpdateStatus)
        ref=group.ReferenceFace
        if not ref or not ref[0] or 'Invalid' in ref[0].State:
            raise ValueError("Source model/reference is invalid. Recompute the model before exporting.")
    if not group.CutSketch:raise ValueError("Cut sketch is missing.")
    cut=group.CutSketch
    # Read current editable cut geometry, not the stored original shape.
    cut_edges=list(cut.Shape.Edges)
    if not cut_edges:raise ValueError("Cut sketch is empty.")
    bends=_bend_records(group.BendUpSketch,group.UpAngles)+_bend_records(group.BendDownSketch,group.DownAngles)
    height=float(group.LabelHeight.Value)
    if height<=0:raise ValueError("Set a positive label height.")
    for point in [p for a,b,_ in bends for p in (a,b)]:
        if abs(point.z)>1e-5:raise ValueError("Bend sketches must remain in the XY plane.")
    for edge in cut_edges:
        if abs(edge.BoundBox.ZMin)>1e-5 or abs(edge.BoundBox.ZMax)>1e-5:
            raise ValueError("Cut sketch must remain in the XY plane.")
    view_edges=[];hidden_edges=[]
    if getattr(group,'GenerateFoldedViews',False) and any(getattr(group,'Show'+name+'View',True) for name in ('Top','Bottom','Left','Right')):
        if not getattr(group,'ViewSketch',None) or not getattr(group,'HiddenViewSketch',None):
            raise ValueError("Folded view sketches are missing.")
        view_edges=list(group.ViewSketch.Shape.Edges)
        hidden_edges=list(group.HiddenViewSketch.Shape.Edges)
        if not view_edges:raise ValueError("Folded view sketch is empty.")
    write_dxf(path,cut_edges,bends,height,view_edges,hidden_edges,annotations)
