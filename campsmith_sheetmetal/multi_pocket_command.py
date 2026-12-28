"""Selection and command registration for Multi-Body Pocket."""
from pathlib import Path
import FreeCAD as App
import FreeCADGui as Gui
try:
    from PySide import QtWidgets
except ImportError:
    from PySide import QtGui as QtWidgets
from .multi_pocket import create_multi_pocket


def _target_body(obj):
    if obj.TypeId=="PartDesign::Body":return obj
    # A face on a solid feature can be selected in the 3D view.
    if not hasattr(obj,"Shape") or obj.Shape.isNull() or not obj.Shape.Solids:return None
    try:body=obj.getParentGeoFeatureGroup()
    except AttributeError:return None
    return body if body is not None and body.TypeId=="PartDesign::Body" else None


def selection():
    sketch=None
    bodies=[]
    for record in Gui.Selection.getSelectionEx():
        obj=record.Object
        # Selection from a container can carry a subobject path. If it is
        # a real selected Sketch, use it rather than the enclosing Body.
        if obj.TypeId!="Sketcher::SketchObject" and record.SubElementNames:
            subs=record.SubElementNames
            if len(subs)==1 and subs[0].endswith("."):
                try:sub=obj.getSubObject(subs[0],1)
                except Exception:sub=None
                if getattr(sub,"TypeId",None)=="Sketcher::SketchObject":obj=sub
                elif getattr(sub,"TypeId",None)=="PartDesign::Body":obj=sub
        if obj.TypeId=="Sketcher::SketchObject":
            if sketch is not None and sketch!=obj:return None
            sketch=obj
        else:
            body=_target_body(obj)
            if body is None:return None
            if body not in bodies:bodies.append(body)
    if sketch is None or not bodies:return None
    return sketch,bodies


class MultiBodyPocketCommand:
    def GetResources(self):
        return {"Pixmap":str(Path(__file__).resolve().parent/"icons"/"multi-pocket.svg"),
                "MenuText":"Multi-Body Pocket",
                "ToolTip":"Ctrl-select one master sketch and one or more separate Bodies. Create linked symmetric Through all Pockets in all selected Bodies."}
    def IsActive(self):
        try:return App.ActiveDocument is not None and selection() is not None
        except Exception:return False
    def Activated(self):
        try:
            picked=selection()
            if picked is None:raise ValueError("Ctrl-select one master sketch and one or more target Bodies.")
            sketch,bodies=picked
            pockets=create_multi_pocket(sketch,bodies)
            Gui.Selection.clearSelection()
            for pocket in pockets:Gui.Selection.addSelection(pocket)
            App.Console.PrintMessage("CAMPSMITH Multi-Body Pocket: "+str(len(pockets))+" linked Pockets created.\n")
        except Exception as error:
            App.Console.PrintError("CAMPSMITH Multi-Body Pocket: "+str(error)+"\n")
            QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"Multi-Body Pocket",str(error))


Gui.addCommand("CSM_MultiBodyPocket",MultiBodyPocketCommand())
