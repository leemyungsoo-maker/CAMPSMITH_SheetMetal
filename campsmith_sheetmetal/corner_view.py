"""Corner Round tree icon and editable view provider."""
from pathlib import Path


class CornerRoundViewProvider:
    def __init__(self,view):
        self.Object=view.Object
        view.Proxy=self

    def attach(self,view):self.Object=view.Object
    def getIcon(self):
        return str(Path(__file__).resolve().parent/"icons"/"corner-round.svg")

    def claimChildren(self):
        obj=getattr(self,"Object",None)
        ref=getattr(obj,"baseObject",None)
        return [ref[0]] if ref and ref[0] is not None else []

    def doubleClicked(self,view):
        from .corner_command import edit_corner_round
        edit_corner_round(view.Object)
        return True

    def setupContextMenu(self,view,menu):
        action=menu.addAction("Edit Corner Round...")
        action.triggered.connect(lambda checked=False:self.doubleClicked(view))

    def dumps(self):return None
    def loads(self,state):pass
    def __getstate__(self):return None
    def __setstate__(self,state):pass
