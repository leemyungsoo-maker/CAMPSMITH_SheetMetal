"""Temporary, non-pickable, screen-facing A/B annotation in the CAD viewport."""
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets
from pivy import coin
from .flange_offsets import flange_offset_endpoints

COLORS=((0.10,0.45,1.0),(1.0,0.48,0.04))


def _xyz(point):
    return (point.x,point.y,point.z)


def _marker(point,toward,label,color):
    group=coin.SoSeparator()
    material=coin.SoBaseColor()
    material.rgb.setValue(*color)
    group.addChild(material)
    # A point precisely on the selected edge endpoint.
    coord=coin.SoCoordinate3()
    coord.point.set1Value(0,*_xyz(point))
    group.addChild(coord)
    draw=coin.SoDrawStyle()
    draw.pointSize.setValue(7.)
    group.addChild(draw)
    points=coin.SoPointSet()
    points.numPoints.setValue(1)
    group.addChild(points)
    # Put text just beyond the reference line so the marker remains visible.
    delta=point-toward
    distance=min(5.,max(.4,delta.Length*.04))
    pos=point+delta.normalize()*distance
    shift=coin.SoTranslation()
    shift.translation.setValue(*_xyz(pos))
    group.addChild(shift)
    font=coin.SoFont()
    font.name.setValue("Arial")
    font.size.setValue(40.)
    group.addChild(font)
    text=coin.SoText2()
    text.string.setValue(label)
    text.justification.setValue(coin.SoText2.CENTER)
    group.addChild(text)
    return group


def make_annotation(endpoints):
    node=coin.SoAnnotation()
    # An overlay must not intercept FreeCAD edge or face selection.
    style=coin.SoPickStyle()
    style.style.setValue(coin.SoPickStyle.UNPICKABLE)
    node.addChild(style)
    for _,a,b in endpoints:
        node.addChild(_marker(a,b,"A",COLORS[0]))
        node.addChild(_marker(b,a,"B",COLORS[1]))
    return node


class OffsetOverlay:
    """Own the temporary annotation for a *single* native task panel."""
    def __init__(self, obj, form):
        self.obj=obj
        self.form=form
        self.tab=form.tabWidget
        # Discover Offsets by its actual widget, not translated tab labels.
        self.page=form.gap1
        while self.page is not None and self.tab.indexOf(self.page)<0:
            self.page=self.page.parentWidget()
        if self.page is None:
            raise ValueError("Offsets tab not found in the native task form.")
        self.mode="gap"
        self.notice=QtWidgets.QLabel(self.page)
        self.notice.setWordWrap(True)
        self.notice.hide()
        # Place a note only when the native Gap and Extend directions differ.
        layout=self.page.layout()
        if layout is not None and hasattr(layout,"insertWidget"):
            layout.insertWidget(1,self.notice)
        self.app=QtWidgets.QApplication.instance()
        self.app.focusChanged.connect(self._focus_changed)
        self.scene=None
        self.node=None
        self.signature=None
        self.closed=False
        self.timer=QtCore.QTimer(form)
        self.timer.setInterval(180)
        self.timer.timeout.connect(self.refresh)
        self.tab.currentChanged.connect(self.refresh)
        form.destroyed.connect(self.close)
        self.timer.start()
        self.refresh()

    def _focus_changed(self,old,new):
        if self.closed or new is None:return
        for name in ("gap1","gap2","extend1","extend2"):
            field=getattr(self.form,name)
            if new is field or field.isAncestorOf(new):
                mode="gap" if name.startswith("gap") else "extend"
                if mode!=self.mode:
                    self.mode=mode
                    self.refresh()
                break

    def _key(self):
        base,names=self.obj.baseObject
        def prop(name):
            value=getattr(self.obj,name,None)
            if hasattr(value,"Value"):return value.Value
            if isinstance(value,tuple) and len(value)==2 and hasattr(value[0],"Name"):
                linked,subs=value
                return (linked.Name,tuple(subs),str(linked.getGlobalPlacement()),linked.Shape.hashCode())
            return str(value)
        return (self.mode,base.Name,tuple(names),base.Shape.hashCode(),str(base.getGlobalPlacement()),
                tuple(prop(name) for name in ("BendType","OffsetType","OffsetFaceReference",
                    "OffsetTypeOffset","SupplAngleRef","offset","radius","angle","invert","gap1","gap2","AlignABDirections")))

    def clear(self):
        scene,node=self.scene,self.node
        self.scene=self.node=None
        self.signature=None
        if scene is not None and node is not None:
            try:
                if scene.findChild(node)>=0:scene.removeChild(node)
            except (RuntimeError,ReferenceError):
                pass

    def refresh(self,*_):
        if self.closed:return
        try:
            # Keep labels only for the edited document and the Offsets page.
            if (self.tab.currentWidget()!=self.page or
                    App.ActiveDocument!=self.obj.Document):
                self.clear()
                return
            scene=Gui.activeDocument().activeView().getSceneGraph()
            key=self._key()
            if key==self.signature and (self.node is None or scene.findChild(self.node)>=0):return
            self.clear()
            extend=flange_offset_endpoints(self.obj)
            gap=flange_offset_endpoints(self.obj,purpose="gap")
            endpoints=gap if self.mode=="gap" else extend
            differs=any(n==m and (a-aa).Length>1e-6
                        for (n,a,b),(m,aa,bb) in zip(gap,extend))
            self.notice.setVisible(differs)
            if differs:
                self.notice.setText("A/B markers: "+("Gap" if self.mode=="gap" else "Extend")+
                                    " direction. Click a Gap or Extend field to switch.")
            self.signature=key
            if not endpoints:return
            node=make_annotation(endpoints)
            scene.addChild(node)
            self.scene,self.node=scene,node
        except Exception as exc:
            # Never leave old/misleading labels, and never prevent editing.
            self.clear()
            try:self.notice.hide()
            except (RuntimeError,ReferenceError):pass
            # Retry when geometry or properties change, not every timer tick.
            try:self.signature=self._key()
            except Exception:pass
            App.Console.PrintWarning("CAMPSMITH Flange A/B: "+str(exc)+"\n")

    def close(self,*_):
        if self.closed:return
        self.closed=True
        self.clear()
        try:self.app.focusChanged.disconnect(self._focus_changed)
        except (RuntimeError,ReferenceError,TypeError):pass
        try:self.timer.stop()
        except (RuntimeError,ReferenceError):pass
