"""Stand-in for tkinter on the phone: the calculator module imports it, but the phone never opens a window."""


class _Dummy:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        return lambda *a, **k: None


class TclError(Exception):
    pass


Tk = Toplevel = Canvas = Frame = Label = Entry = Text = Button = _Dummy


class _Var:
    def __init__(self, master=None, value=None, name=None):
        self._v = value

    def get(self):
        return self._v

    def set(self, v):
        self._v = v

    def trace_add(self, *a):
        pass


StringVar = BooleanVar = IntVar = DoubleVar = _Var

# Tk's constants used by the drawing code (as in the real tkinter: plain strings)
FIRST, LAST, BOTH, NONE = "first", "last", "both", "none"
ARC, PIESLICE, CHORD = "arc", "pieslice", "chord"
N, S, E, W, NW, NE, SW, SE, CENTER = "n", "s", "e", "w", "nw", "ne", "sw", "se", "center"
LEFT, RIGHT, TOP, BOTTOM, X, Y = "left", "right", "top", "bottom", "x", "y"


def __getattr__(name):
    if not name[:1].isupper():
        raise AttributeError(name)
    return _Dummy


from . import ttk, filedialog, messagebox, font  # noqa: E402
