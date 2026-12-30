"""Tree icon, claimed output sketches and the double-click options dialog."""
from pathlib import Path
from pivy import coin
from .feature import pattern_children,selected_views

class NominalUnfoldViewProvider:
    def __init__(self,view):
        view.Proxy=self
        self.Object=view.Object

    def attach(self,view):
        self.Object=view.Object
        # The feature has no geometry of its own. A valid Coin display
        # mode is nevertheless required for ViewObject.isVisible() and
        # the tree eye icon to reflect its Visibility property.
        # An empty scene node avoids adding any duplicate 2D or 3D shapes.
        self._display_node=coin.SoSeparator()
        view.addDisplayMode(self._display_node,"Flat pattern")

    def getDisplayModes(self,view):
        return ["Flat pattern"]

    def getDefaultDisplayMode(self):
        return "Flat pattern"

    def setDisplayMode(self,mode):
        return "Flat pattern"

    def getIcon(self):
        return str(Path(__file__).resolve().parent/'icons'/'nominal-unfold.svg')

    def claimChildren(self):
        obj=getattr(self,'Object',None)
        return pattern_children(obj) if obj is not None else []

    def onChanged(self,view,prop):
        if prop=='Visibility':
            for sketch in self.claimChildren():
                obj=view.Object
                is_view=sketch in (getattr(obj,'ViewSketch',None),getattr(obj,'HiddenViewSketch',None))
                visible=bool(view.Visibility and (not is_view or (getattr(obj,'GenerateFoldedViews',False) and selected_views(obj))))
                if sketch.ViewObject.Visibility!=visible:
                    sketch.ViewObject.Visibility=visible

    def doubleClicked(self,view):
        from .commands import edit_feature
        edit_feature(view.Object)
        return True

    def setupContextMenu(self,view,menu):
        action=menu.addAction("Edit Nominal Unfold...")
        action.triggered.connect(lambda checked=False: self.doubleClicked(view))

    def onDelete(self,view,subelements):
        # Remove our generated sketches, but leave any externally referenced
        # sketch intact so deleting the unfold cannot delete downstream work.
        for sk in pattern_children(view.Object):
            if not sk.InList:
                try:view.Object.Document.removeObject(sk.Name)
                except Exception:pass
        return True

    def dumps(self):
        return None
    def loads(self,state):
        pass
    def __getstate__(self):
        return None
    def __setstate__(self,state):
        pass
