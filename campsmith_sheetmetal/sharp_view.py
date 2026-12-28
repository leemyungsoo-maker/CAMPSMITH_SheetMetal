"""Display and tree integration for Sharp Fold's actual solid feature."""
from pathlib import Path


class SharpFoldViewProvider:
    def __init__(self, view):
        self.Object = view.Object
        view.Proxy = self

    def attach(self, view):
        self.Object = view.Object

    def getIcon(self):
        return str(Path(__file__).resolve().parent / "icons" / "sharp-fold.svg")

    def claimChildren(self):
        obj = getattr(self,"Object",None)
        if obj is None:
            return []
        result = []
        ref = obj.ReferenceFace
        if ref and ref[0] is not None:
            result.append(ref[0])
        if obj.BendLine is not None and obj.BendLine not in result:
            result.append(obj.BendLine)
        return result

    def doubleClicked(self,view):
        from .sharp_command import edit_sharp_fold
        edit_sharp_fold(view.Object)
        return True

    def setupContextMenu(self,view,menu):
        action = menu.addAction("Edit Sharp Fold...")
        action.triggered.connect(lambda checked=False: self.doubleClicked(view))

    def dumps(self):
        return None
    def loads(self,state):
        pass
    def __getstate__(self):
        return None
    def __setstate__(self,state):
        pass
