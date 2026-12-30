"""Export selected Draft annotations as native R2000 entities; no ezdxf runtime."""
import math
from FreeCAD import Vector

LAYER="Dimension"
def kind(obj):return getattr(getattr(obj,"Proxy",None),"Type","")
def is_annotation(obj):return kind(obj) in ("Text","LinearDimension","AngularDimension","Dimension")
def number(v):return float(getattr(v,"Value",v))
def value(v,name,default):return number(getattr(v,name,default))
def encode_text(s):
    """R2000 uses ASCII plus DXF Unicode escape sequences for BMP characters."""
    s=str(s).replace("°","%%d").replace("⌀","%%c").replace("Ø","%%c").replace("±","%%p")
    if any(ord(c)<32 or 0xD800<=ord(c)<=0xDFFF or ord(c)>0xFFFF for c in s):
        raise ValueError("Draft text contains an unsupported control or non-BMP character.")
    style="STANDARD" if s.isascii() else "CSM_KOREAN"
    encoded="".join(c if ord(c)<128 else "\\U+%04X"%ord(c) for c in s)
    return encoded,style

def plane(*pts):
    if any(abs(p.z)>1e-5 for p in pts):raise ValueError("Draft annotations must lie on the XY plane.")
def angle(v):return math.degrees(math.atan2(v.y,v.x))
def unit(deg):return Vector(math.cos(math.radians(deg)),math.sin(math.radians(deg)),0)
def normal(v):return Vector(-v.y,v.x,0)
def coord(code,p):return (code,float(p.x),code+10,float(p.y),code+20,0.)
def arrow(w,p,d,size):
    if size<=0:return
    d=d.normalize();n=normal(d)*size*.18
    a=p+d*size+n;b=p+d*size-n
    w.entity("SOLID",LAYER,color=1)
    w.put(100,"AcDbTrace",*coord(10,p),*coord(11,a),*coord(12,b),*coord(13,b))
def draw_line(w,a,b):
    if (a-b).Length>1e-8:w.line(a,b,LAYER,color=1)
def rad_link(obj):
    for ref,names in getattr(obj,"LinkedGeometry",[]):
        for name in names:
            if name.startswith("Edge") and ref.Shape.getElement(name).Curve.TypeId=="Part::GeomCircle":return True
    return False

def dimension(w,obj):
    v=obj.ViewObject
    scale=value(v,"ScaleMultiplier",1.)
    h=value(v,"FontSize",2.5)*scale
    ar=value(v,"ArrowSize",1.5)*scale
    gap=value(v,"TextSpacing",.5)*scale
    overshoot=value(v,"ExtOvershoot",1.)*scale
    decimals=max(0,min(8,int(value(v,"Decimals",2))))
    if not math.isfinite(h) or h<=0:raise ValueError("Draft dimension font height must be positive.")
    if abs(obj.Normal.normalize().dot(Vector(0,0,1))-1)>1e-6:raise ValueError("Draft dimensions must face +Z.")
    if getattr(v,"UnitOverride","") not in ("","mm"):raise ValueError("Only millimetre Draft dimensions are supported.")
    override,font_style=encode_text(getattr(v,"Override","") or "<>")
    override=override.replace("$dim","<>")
    show=bool(getattr(v,"ShowUnit",False))
    textpos=getattr(v,"TextPosition",Vector())
    custom=textpos.Length>1e-8
    if custom:plane(textpos)
    typ=kind(obj)
    if typ=="AngularDimension":
        c=obj.Center;d=obj.Dimline;plane(c,d)
        r=(d-c).Length;a0=number(obj.FirstAngle);a1=number(obj.LastAngle);sweep=(a1-a0)%360
        if r<=1e-8 or sweep<=1e-8:raise ValueError("Invalid angular Draft dimension.")
        a=c+unit(a0)*r;b=c+unit(a1)*r;mid=a0+sweep/2
        p=c+unit(mid)*r;t=c+unit(mid)*(r+gap);rot=0.
        num=f"{sweep:.{decimals}f}".rstrip("0").rstrip(".") if decimals else str(round(sweep))
        num+="%%d";typcode=5
        def draw():
            w.entity("ARC",LAYER,color=1);w.put(100,"AcDbCircle",*coord(10,c),40,r,100,"AcDbArc",50,a0%360,51,a1%360)
            arrow(w,a,normal(unit(a0)),ar);arrow(w,b,-normal(unit(a1)),ar)
        extra=(100,"AcDb3PointAngularDimension",*coord(13,a),*coord(14,b),*coord(15,c))
    else:
        a=obj.Start;b=obj.End;d=obj.Dimline;plane(a,b,d)
        radial=rad_link(obj) or bool(getattr(obj,"Diameter",False))
        if radial:
            typcode=3 if obj.Diameter else 4
            p=a;u=(b-a).normalize();t=d+normal(u)*gap;rot=angle(u)
            measure=(b-a).Length
            num=("%%c" if typcode==3 else "R")+f"{measure:.{decimals}f}"
            def draw():
                draw_line(w,a,b);draw_line(w,b,d)
                arrow(w,b,-u,ar)
                if typcode==3:arrow(w,a,u,ar)
            extra=(100,"AcDbDiametricDimension" if typcode==3 else "AcDbRadialDimension",*coord(15,b),40,0.)
        else:
            u=obj.Direction
            if u.Length<1e-8:u=b-a
            if u.Length<1e-8:raise ValueError("Invalid linear Draft dimension.")
            u=u.normalize();n=normal(u)
            p=a+n*(d-a).dot(n);q=b+n*(d-b).dot(n)
            measure=abs((b-a).dot(u));rot=angle(u)
            if measure<1e-8:raise ValueError("Zero-length Draft dimension.")
            t=(p+q)*.5+n*gap*(1 if (d-a).dot(n)>=0 else -1)
            typcode=0;num=f"{measure:.{decimals}f}"
            def draw():
                for x,y in ((a,p),(b,q)):
                    vec=y-x
                    if vec.Length>1e-8:
                        u2=vec.normalize();length=value(v,"ExtLines",0.)*scale
                        start=y-u2*min(length,vec.Length) if length>0 else x
                        draw_line(w,start,y+u2*overshoot)
                if getattr(v,"ShowLine",True):
                    vec=(q-p).normalize();os=value(v,"DimOvershoot",0.)*scale
                    draw_line(w,p-vec*os,q+vec*os)
                    sign=-1 if getattr(v,"FlipArrows",False) else 1
                    arrow(w,p,vec*sign,ar);arrow(w,q,-vec*sign,ar)
            extra=(100,"AcDbAlignedDimension",*coord(13,a),*coord(14,b),50,rot,100,"AcDbRotatedDimension")
        if decimals and "." in num:num=num.rstrip("0").rstrip(".")
        if show:num+=" mm"
    rendered=getattr(getattr(v,"Proxy",None),"tbase",None)
    if rendered is not None:
        plane(rendered);t=rendered
    elif custom:t=textpos
    display=override.replace("<>",num)
    def cached():
        draw()
        w.free_text(display,t,h,rot if -90<=rot<=90 else rot+180,1,style=font_style)
    block=w.block(cached)
    style=w.dimstyle({"340":w.text_style_handle(font_style),"140":h,"41":ar,"44":overshoot,"147":gap,"271":decimals,"179":decimals,"3":"<> mm" if show and typcode!=5 else ""})
    w.entity("DIMENSION",LAYER,color=1)
    w.put(100,"AcDbDimension",2,block,3,style,*coord(10,p),*coord(11,t),70,32+typcode+(128 if custom else 0),71,5,1,override,*extra)

def write_annotations(w,objects):
    for obj in objects:
        typ=kind(obj)
        if typ=="Text":
            v=obj.ViewObject;pl=obj.Placement;p=pl.Base;u=pl.Rotation.multVec(Vector(1,0,0));n=pl.Rotation.multVec(Vector(0,1,0))
            plane(p,u,n)
            if u.cross(n).z<.999999:raise ValueError("Draft text must face +Z.")
            h=value(v,"FontSize",2.5)*value(v,"ScaleMultiplier",1.)
            if h<=0:raise ValueError("Draft text font height must be positive.")
            align={"Left":0,"Center":1,"Right":2}.get(str(getattr(v,"Justification","Left")),0)
            lines=[encode_text(line) for line in obj.Text]
            font_style="CSM_KOREAN" if any(font=="CSM_KOREAN" for _,font in lines) else "STANDARD"
            for i,(line,_) in enumerate(lines):
                w.free_text(line,p-n*i*h*value(v,"LineSpacing",1.5),h,angle(u),align,style=font_style)
        elif typ in ("LinearDimension","AngularDimension","Dimension"):dimension(w,obj)
        else:raise ValueError("Unsupported Draft annotation: "+str(typ))
