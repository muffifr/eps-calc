"""Phone drawing canvas: records what the laptop drawing functions draw (the same calls as a Tk canvas),
so the phone can show it as a sharp SVG picture and put it in the PDF with the laptop's CanvasToPdf."""
import math

import eps_room_calculator as E

NAMES = {"white": "#ffffff", "black": "#000000", "red": "#ff0000", "blue": "#0000ff", "green": "#008000",
         "grey": "#bebebe", "gray": "#bebebe", "orange": "#ffa500", "yellow": "#ffff00"}
DEFAULTS = {
    "text": dict(fill="black", font="TkDefaultFont", anchor="center", justify="left", angle="0.0", width="0", text=""),
    "line": dict(fill="black", width="1.0", dash="", arrow="none", arrowshape="8 10 3"),
    "rectangle": dict(fill="", outline="black", width="1.0", dash=""),
    "oval": dict(fill="", outline="black", width="1.0", dash=""),
    "polygon": dict(fill="black", outline="", width="1.0", dash=""),
    "arc": dict(fill="", outline="black", width="1.0", dash="", start="0.0", extent="90.0", style="pieslice"),
}


def hexcol(c):
    c = NAMES.get(str(c).lower(), str(c))
    if len(c) == 4 and c.startswith("#"):
        c = "#" + "".join(x * 2 for x in c[1:])
    return c


def _flat(args):
    out = []
    for a in args:
        if isinstance(a, (list, tuple)):
            out += _flat(a)
        else:
            out.append(float(a))
    return out


def _str(v):
    if isinstance(v, (list, tuple)):              # as Tk gives it back: words with spaces in braces
        return " ".join("{%s}" % x if " " in str(x) else str(x) for x in v)
    return str(v)


class _Tk:
    @staticmethod
    def call(*a):
        from tkinter.font import SCALING
        return SCALING


class PCanvas:
    tk = _Tk()

    def __init__(self, w, h, export=True):
        self.w, self.h = int(w), int(h)
        self.items = []                            # (type, coords, options)
        self.export = export
        self.sc_cap = None                         # shared scale of stacked plan views (PDF)
        self.marks = {}                            # named parts of the drawing (see E.mark)

    # ---- Tk canvas calls used by the drawing code
    def winfo_width(self):
        return self.w

    def winfo_height(self):
        return self.h

    def _add(self, kind, args, kw):
        opts = dict(DEFAULTS[kind])
        opts.update({k: _str(v) for k, v in kw.items()})
        self.items.append((kind, _flat(args), opts))
        return len(self.items)

    def create_line(self, *a, **k):
        return self._add("line", a, k)

    def create_rectangle(self, *a, **k):
        return self._add("rectangle", a, k)

    def create_polygon(self, *a, **k):
        return self._add("polygon", a, k)

    def create_oval(self, *a, **k):
        return self._add("oval", a, k)

    def create_arc(self, *a, **k):
        return self._add("arc", a, k)

    def create_text(self, *a, **k):
        return self._add("text", a, k)

    def delete(self, *a):
        self.items = []

    def find_all(self):
        return tuple(range(1, len(self.items) + 1))

    def type(self, i):
        return self.items[i - 1][0]

    def coords(self, i, *new):                     # read, or move (as Tk does with new coordinates)
        if new:
            kind, _, opts = self.items[i - 1]
            self.items[i - 1] = (kind, _flat(new), opts)
        return list(self.items[i - 1][1])

    def itemcget(self, i, opt):
        return self.items[i - 1][2].get(opt, "")

    def winfo_rgb(self, c):
        c = hexcol(c)
        return tuple(int(c[k:k + 2], 16) * 257 for k in (1, 3, 5))

    def configure(self, *a, **k):
        pass

    config = configure

    def destroy(self):
        pass


def _esc(t):
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class SvgOut(E.CanvasToPdf):
    """The laptop's canvas-to-PDF copier, writing SVG instead (same shapes, text and arrows)."""

    def __init__(self, cv):
        super().__init__(cv, None, 0, 0, 1.0)
        self.out = []
        self.right = 0.0                           # rightmost point drawn: the picture widens to show it all

    def P(self, x, y):
        return x, y

    def paint(self, pts, close, fill, stroke, width, dash=""):
        if len(pts) < 2 or not (fill or stroke) or (not close and not stroke):
            return
        col = lambda c: "#%02x%02x%02x" % tuple(round(v * 255) for v in c)
        self.right = max(self.right, max(x for x, y in pts))
        d = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + (" Z" if close else "")
        a = [f'd="{d}"', f'fill="{col(fill)}"' if (fill and close) else 'fill="none"']
        if stroke:
            a.append(f'stroke="{col(stroke)}" stroke-width="{max(width, 0.4):g}"')
            ds = [x for x in (dash or "").replace(",", " ").split() if x.replace(".", "").isdigit()]
            if ds:
                a.append(f'stroke-dasharray="{" ".join(ds)}"')
        self.out.append(f"<path {' '.join(a)}/>")

    def text(self, i):
        cv = self.cv
        t = cv.itemcget(i, "text")
        if not t.strip():
            return
        x, y = cv.coords(i)[:2]
        px, fid, meas = self.font_for(cv.itemcget(i, "font"))
        c = self.rgb(cv.itemcget(i, "fill")) or (0, 0, 0)
        col = "#%02x%02x%02x" % tuple(round(v * 255) for v in c)
        lines = self.wrap(t, meas, float(cv.itemcget(i, "width") or 0))
        ls, asc = meas.metrics("linespace"), meas.metrics("ascent")
        k_ = px / meas.px                          # measured at whole pixels; the text is px high
        widths = [meas.measure(ln) * k_ for ln in lines]
        bw, bh = max(widths), ls * len(lines)
        anc = cv.itemcget(i, "anchor")
        ax = 0 if "w" in anc else (bw if "e" in anc else bw / 2)
        ay = 0 if anc.startswith("n") else (bh if anc.startswith("s") else bh / 2)
        just = cv.itemcget(i, "justify")
        deg = float(cv.itemcget(i, "angle") or 0)
        ang = math.radians(deg)
        ca, sa = math.cos(ang), math.sin(ang)
        wt = ' font-weight="bold"' if fid == "F2" else (' font-style="italic"' if fid == "F3" else "")
        for k, (ln, w) in enumerate(zip(lines, widths)):
            lx = -ax + (0 if just == "left" else ((bw - w) if just == "right" else (bw - w) / 2))
            ly = -ay + k * ls + asc
            sx, sy = x + lx * ca + ly * sa, y - lx * sa + ly * ca
            if not deg:
                self.right = max(self.right, sx + w)
            rot = f' transform="rotate({-deg:g} {sx:.1f} {sy:.1f})"' if deg else ""
            self.out.append(f'<text x="{sx:.1f}" y="{sy:.1f}" font-size="{px:.2f}"{wt} fill="{col}"{rot}'
                            f' textLength="{max(w, 1):.1f}" lengthAdjust="spacingAndGlyphs">{_esc(ln)}</text>')

    def svg(self):
        self.run()
        w, h = max(self.cv.w, round(self.right + 8)), self.cv.h
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" data-w="{w}" data-h="{h}" '
                f'font-family="Helvetica, Arial, sans-serif"><rect width="{w}" height="{h}" fill="#ffffff"/>'
                + "".join(self.out) + "</svg>")
