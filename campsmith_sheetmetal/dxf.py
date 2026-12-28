"""DXF R2000 writer using a complete CAD document template."""
import math
from pathlib import Path

CUT='Cut'
BEND='Bend'

def _angle(p,c):
    return math.degrees(math.atan2(p.y-c.y,p.x-c.x))%360.

def signed_angle_text(angle):
    if abs(angle-round(angle))<1e-7:
        return str(int(round(angle)))
    return f"{angle:.2f}".rstrip("0").rstrip(".")

def label_layout(a,b,angle,height):
    length=math.hypot(b.x-a.x,b.y-a.y)
    if length<1e-10:raise ValueError("Zero-length bend line.")
    dx=(b.x-a.x)/length;dy=(b.y-a.y)/length
    if dx< -1e-9 or abs(dx)<=1e-9 and dy<0:dx=-dx;dy=-dy
    x=(a.x+b.x)/2-dy*height*.45
    y=(a.y+b.y)/2+dx*height*.45
    return x,y,math.degrees(math.atan2(dy,dx))%360.,signed_angle_text(angle)

class Writer:
    def __init__(self):
        self.pairs=[]
        # Standard, complete R2000 database created by ezdxf.  The bundled
        # template avoids any third-party runtime dependency in FreeCAD.
        self.template=Path(__file__).with_name("dxf_template.dxf").read_text(encoding="ascii").splitlines()
        t=self.template
        if len(t)%2:raise ValueError("Invalid DXF template.")
        self.seed_index=next(i+3 for i in range(0,len(t),2)
                             if t[i].strip()=="9" and t[i+1]=="$HANDSEED")
        assert t[self.seed_index-1].strip()=="5"
        self.handle=int(t[self.seed_index],16)
        self.owner=None
        for i in range(0,len(t),2):
            if t[i].strip()=="0" and t[i+1]=="BLOCK_RECORD":
                record={}
                for j in range(i+2,len(t),2):
                    if t[j].strip()=="0":break
                    record[t[j].strip()]=t[j+1]
                if record.get("2","").lower()=="*model_space":
                    self.owner=record["5"];break
        if self.owner is None:raise ValueError("DXF template lacks model space.")
        self.entity_index=next(i+4 for i in range(0,len(t)-4,2)
                               if t[i].strip()=="0" and t[i+1]=="SECTION"
                               and t[i+2].strip()=="2" and t[i+3]=="ENTITIES")
        if t[self.entity_index].strip()!="0" or t[self.entity_index+1]!="ENDSEC":
            raise ValueError("DXF template must have an empty ENTITIES section.")
    def put(self,*values):
        if len(values)%2:raise ValueError("DXF code/value pairs required")
        for code,value in zip(values[::2],values[1::2]):
            if isinstance(value,float):
                if not math.isfinite(value):raise ValueError("DXF coordinate is not finite.")
                value=format(value,'.15g')
            self.pairs.extend([str(code),str(value)])
    def new_handle(self):
        h=format(self.handle,'X');self.handle+=1;return h
    def entity(self,name,layer,kind='CONTINUOUS',color=None):
        self.put(0,name,5,self.new_handle(),330,self.owner,100,'AcDbEntity',8,layer,6,kind)
        if color is not None:self.put(62,color)
    def line(self,a,b,layer,kind='CONTINUOUS',color=None):
        self.entity('LINE',layer,kind,color)
        self.put(100,'AcDbLine',10,float(a.x),20,float(a.y),30,0.,11,float(b.x),21,float(b.y),31,0.)
    def circle_or_arc(self,e,layer,kind='CONTINUOUS',color=None):
        center=e.Curve.Center;r=float(e.Curve.Radius)
        if abs(e.Length-2*math.pi*r)<1e-6:
            self.entity('CIRCLE',layer,kind,color)
            self.put(100,'AcDbCircle',10,float(center.x),20,float(center.y),30,0.,40,r)
            return
        a=_angle(e.valueAt(e.FirstParameter),center)
        b=_angle(e.valueAt(e.LastParameter),center)
        m=_angle(e.valueAt((e.FirstParameter+e.LastParameter)/2),center)
        if (m-a)%360. > (b-a)%360.+1e-7:a,b=b,a
        self.entity('ARC',layer,kind,color)
        self.put(100,'AcDbCircle',10,float(center.x),20,float(center.y),30,0.,40,r,
                 100,'AcDbArc',50,a,51,b)
    def text(self,a,b,angle,height):
        x,y,rotation,text=label_layout(a,b,angle,height)
        self.entity('TEXT',BEND)
        self.put(100,'AcDbText',10,x,20,y,30,0.,40,height,1,text+'%%d',
                 50,rotation,41,1.,7,'STANDARD',72,1,11,x,21,y,31,0.,
                 100,'AcDbText',73,0)
    def finish(self,path):
        t=self.template.copy()
        t[self.seed_index]=format(self.handle,'X')
        t[self.entity_index:self.entity_index]=self.pairs
        Path(path).write_bytes(('\r\n'.join(t)+'\r\n').encode('ascii'))

def write_dxf(path, cut_edges, bends, label_height, view_edges=(), hidden_edges=()):
    """bends: iterable of (start point, end point, signed bend angle)."""
    w=Writer()
    for edges,kind,color in ((cut_edges,'CONTINUOUS',None),(view_edges,'CONTINUOUS',None),(hidden_edges,'HIDDEN2',2)):
        for e in edges:
            if abs(e.BoundBox.ZMin)>1e-5 or abs(e.BoundBox.ZMax)>1e-5:
                raise ValueError("Output sketches must remain in the XY plane.")
            if e.Curve.TypeId=='Part::GeomLine':
                w.line(e.valueAt(e.FirstParameter),e.valueAt(e.LastParameter),CUT,kind,color)
            elif e.Curve.TypeId=='Part::GeomCircle':
                w.circle_or_arc(e,CUT,kind,color)
            else:
                raise ValueError("Unsupported cut sketch geometry: "+e.Curve.TypeId)
    for a,b,angle in bends:
        w.line(a,b,BEND,'CONTINUOUS' if angle>=0 else 'HIDDEN2')
        w.text(a,b,angle,label_height)
    w.finish(path)
