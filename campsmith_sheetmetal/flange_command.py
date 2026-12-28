"""New native-solver Flange command; no changes to SheetMetal's commands."""
from pathlib import Path
import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtWidgets
from .flange import create_flange,upstream


def selection():
    base=None
    names=[]
    reference=None
    for record in Gui.Selection.getSelectionEx():
        obj=record.Object
        if obj.TypeId=="App::Plane":
            if reference is None:reference=(obj,[""])
            continue
        if not hasattr(obj,"Shape"):return None
        for name in record.SubElementNames:
            try:element=obj.Shape.getElement(name)
            except Exception:return None
            if element.ShapeType=="Edge":
                if base is None:base=obj
                if obj!=base:return None
                if name not in names:names.append(name)
            elif element.ShapeType=="Face" and reference is None:
                reference=(obj,[name])
    if base is None or not names:return None
    if base.TypeId=="PartDesign::Body":
        tip=base.Tip
        if tip is None:return None
        # Body's subelement numbering normally follows the current Tip;
        # verify the actual edge in the Body coordinate system.
        mapped=[]
        for name in names:
            try:
                edge=base.Shape.getElement(name)
                matches=[]
                for i,e in enumerate(tip.Shape.Edges,1):
                    if abs(e.Length-edge.Length)>1e-6:continue
                    candidate=e.transformed(base.Placement.toMatrix(),True)
                    if candidate.isEqual(edge) or candidate.common(edge).Length>=edge.Length-1e-6:
                        matches.append(i)
                if len(matches)!=1:return None
                mapped.append("Edge"+str(matches[0]))
            except Exception:return None
        if reference is not None and reference[0]==base:
            try:
                face=base.Shape.getElement(reference[1][0])
                matches=[]
                for i,f in enumerate(tip.Shape.Faces,1):
                    if abs(f.Area-face.Area)>1e-5:continue
                    candidate=f.transformed(base.Placement.toMatrix(),True)
                    if candidate.isEqual(face) or candidate.common(face).Area>=face.Area-1e-5:
                        matches.append(i)
                if len(matches)!=1:return None
                reference=(tip,["Face"+str(matches[0])])
            except Exception:return None
        base=tip;names=mapped
    return base,names,reference


class FlangeCommand:
    def GetResources(self):
        return {"Pixmap":str(Path(__file__).resolve().parent/"icons"/"flange.svg"),
                "MenuText":"Flange","ToolTip":"Create a native SheetMetal flange (R0, Auto Miter off, optional relief cuts)."}
    def IsActive(self):
        try:return App.ActiveDocument is not None and selection() is not None
        except Exception:return False
    def Activated(self):
        doc=App.ActiveDocument
        begun=False
        source=None
        was_visible=None
        task=None
        try:
            sm=upstream()
            selected=selection()
            if selected is None:raise ValueError("Select one or more edges on the same sheet.")
            source,names,reference=selected
            was_visible=source.ViewObject.Visibility
            view_conf=sm.SheetMetalTools.GetViewConfig(source)
            doc.openTransaction("CAMPSMITH Flange");begun=True
            obj=create_flange(doc,source,names,reference,reference is not None)
            sm.SheetMetalTools.SetViewConfig(obj,view_conf)
            source.ViewObject.Visibility=False
            obj.ViewObject.Visibility=True
            Gui.Selection.clearSelection()
            from .flange_view import FlangeTaskPanel
            task=FlangeTaskPanel(obj,reference is not None)
            sm.SheetMetalTools.updateTaskTitleIcon(task)
            Gui.Control.showDialog(task)
        except Exception as exc:
            if task is not None:task.close_overlay()
            if begun:doc.abortTransaction();doc.recompute()
            if source is not None and was_visible is not None:source.ViewObject.Visibility=was_visible
            App.Console.PrintError("CAMPSMITH Flange: "+str(exc)+"\n")
            QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"Flange",str(exc))

Gui.addCommand("CSM_Flange",FlangeCommand())
