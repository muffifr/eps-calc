"""
EPS Panel Room Calculator  -  plan, roof, elevations, price list, PDF export, cross section, version 24
----------------------------------------------------
Run with:   python eps_room_calculator.py
(Python 3 on Windows already includes Tkinter, nothing else to install.)

Type the room values on the left. The plan on the right is locked: it redraws
from the values and cannot be edited by hand. The material list updates live.
"""
import csv
import json
import math
import os
import re
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

# ----------------------------------------------------------------------------
# Fixed rules agreed for the calculation
# ----------------------------------------------------------------------------
WALL_W, ROOF_W = 3.8, 3.2        # ft, panel width used for square-foot totals
ROOF_SHEET = 38 / 12             # ft, effective roof sheet width for counting sheets
DEF_THICK = 2.0                  # in, default panel thickness (walls; partition and roof follow it when blank)
WALL_COVER, COL_IN = 45, 3       # in, wall panel cover; column counted as 3 in
MAX_BAY = 15.0                   # ft, columns along the length at most 15 ft apart (the purlin sags beyond)
MAX_SPAN = 35.0                  # ft, longest truss without any extra support: no columns inside the span
EDGE_OFF = 0.5          # ft, edge purlin offset inward from the wall line: 6 in standard
CUT_OVER_IN = 10        # in, a cut end roof sheet needs this much over the end column
APP_VERSION = "24.4.0"  # x.y.z, the same as epscalc/__init__.py (tools/release.py changes both)
VERSION_TXT = re.sub(r"(\.0)+$", "", APP_VERSION)    # shown in the window title and on every PDF page: "24", "24.0.1"
_HERE = os.path.dirname(os.path.abspath(__file__))
# The user's files: in the laptop app folder's "data" folder (never replaced by an update); next to this file when it
# is used on its own (as before version 24).
DATA_DIR = (os.path.join(os.path.dirname(_HERE), "data") if os.path.isfile(os.path.join(_HERE, "__init__.py"))
            else _HERE)
GAP_OK = 1.0            # in, an end gap up to this needs no piece (both U channels left a little hollow)
OFFCUT_MIN = 24         # in, offcuts this wide or wider start the next wall (smaller ones go to the store)
MIN_CUT = 3             # in, offcuts this wide or wider are kept in the offcut store
CUT_ROW = 20            # px, line spacing of the truss cut list
# single-slope roof member by span (column centres): (span up to ft, depth in, width in, wall mm)
SS_SINGLE = [(10, 3, 1.5, 1.5), (12, 4, 1.5, 1.5), (15, 4, 1.5, 2.0)]
SS_DOUBLE_OVER = 15     # ft, beyond this: two parallel tubes joined by verticals
SS_DOUBLE_TUBE = (3, 1.5, 1.5)
SS_DEPTH = 12           # in, overall height of the two-tube truss (more if the tube is deep: see ss_depth)
SS_TRUSS_TYPES = ["Auto", "Two tubes", "Triangle"]   # single-slope truss; Auto: one tube up to 15 ft, two tubes beyond
GABLE_TUBE = (3.0, 1.5, 1.5)    # gable truss tube by rule: 3x1.5 x 1.5 mm


def ss_kind(S, choice="Auto"):
    """Single-slope truss kind: 'beam' (one tube), 'double' (two tubes) or 'tri' (triangle).
    Auto: one tube up to 15 ft, two tubes beyond."""
    c = (choice or "Auto").lower()
    if c.startswith("tri"):
        return "tri"
    if c.startswith("two"):
        return "double"
    return "beam" if S <= SS_DOUBLE_OVER + 1e-9 else "double"


def truss_auto(S, gable, kind=None):
    """The span rule (Auto) for the truss tube: (deep, wide, wall mm)."""
    if gable or kind == "tri":
        return GABLE_TUBE
    if kind == "double":
        return SS_DOUBLE_TUBE
    if S <= SS_DOUBLE_OVER + 1e-9:
        return next((d_, w_, mm) for lim, d_, w_, mm in SS_SINGLE if S <= lim + 1e-9)
    return SS_DOUBLE_TUBE
SS_VERT_MIN, SS_VERT_MAX = 4, 5   # ft, spacing of the verticals
CH_IN = 50 / 25.4       # in, channel and frame strip width in the elevations (50 mm)


# ----------------------------------------------------------------------------
# Truss shapes: every tube piece as a polygon, so the count, the cut list and the
# drawings all come from the same shapes. Truss coordinates in inches: x from the
# left (or low) column face, y up from the underside of the bottom tube.
# ----------------------------------------------------------------------------
PC_LIP, PC_FLANGE = 0.5, 2.0   # in, C channel purlin: lip and flange; only the web changes with the size
PC_TH = 1.5                    # mm, sheet thickness drawn for the C channel purlin


def pc_name(web):
    return f"C channel {web:g} in ({PC_LIP:g}+{PC_FLANGE:g}+{web:g}+{PC_FLANGE:g}+{PC_LIP:g})"


GT_MERGE = 1.0          # in, the lowest 1 in of the top tube is merged into the bottom tube at the column
GT_BRACE = 1.5          # in, default brace size; the brace is square, as wide as the truss tube (3x1.5 -> 1.5x1.5)
GT_SMALL = 15.0         # ft, gable spans up to this: chord, two top tubes and the centre post only
GT_VERT_MAX = 5         # ft, verticals of the bigger gable truss at most this far apart (4 to 5 ft)
SS_VERT_W = 1.5         # in, verticals of the single-slope two-tube truss show their 1.5 in side


PIPE_DENSITY = 7.861     # M.S. tube: kg per m2 of wall per mm of thickness
PIPE_RATE_KG = 280       # default rate per kg, editable in the Rates tab
_PIPE = re.compile(r"^(?:Tube|Square Pipe) (\d+(?:\.\d+)?)x(\d+(?:\.\d+)?) x (\d+(?:\.\d+)?) mm$")


def pipe_kg_ft(name):
    """kg per ft of an M.S. pipe named like 'Tube 3x1.5 x 1.5 mm':
    0.3048 m x (width + height) x 2 x 0.0254 m x thickness mm x 7.861. None if not a pipe."""
    m = _PIPE.match(name)
    if not m:
        return None
    a, b, t = (float(x) for x in m.groups())
    return 0.3048 * (a + b) * 2 * 0.0254 * t * PIPE_DENSITY


def pipe_rate(name, rate_kg):
    """(kg per ft, exact rate per ft, rate per ft rounded up to the next 10) or None."""
    kg = pipe_kg_ft(name)
    if kg is None or rate_kg is None:
        return None
    exact = kg * rate_kg
    return kg, exact, math.ceil(exact / 10 - 1e-9) * 10


def fin(inches):
    """Inches as 11'-9 3/4" or 6 3/8" text (nearest 1/8 in), for cut lists."""
    n = round(inches * 8) / 8
    f, i = divmod(n, 12)
    whole = int(i)
    eighths = int(round((i - whole) * 8))
    frac = ""
    if eighths:
        g = math.gcd(eighths, 8)
        frac = f"{eighths // g}/{8 // g}"
    if f:
        s = f"{whole} {frac}" if frac else str(whole)
        return f"{int(f)}'-{s}\""
    return f"{whole} {frac}\"" if whole and frac else f"{frac or whole}\""


def _clip(poly, fn):
    """Keep the part of a polygon where fn(point) >= 0 (fn linear)."""
    out = []
    for i in range(len(poly)):
        p, q = poly[i], poly[(i + 1) % len(poly)]
        fp, fq = fn(p), fn(q)
        if fp >= -1e-9:
            out.append(p)
        if (fp >= -1e-9) != (fq >= -1e-9):
            t = fp / (fp - fq)
            out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return out


def _clip_box(poly, conv):
    """Clip to a convex polygon given counter-clockwise (y up)."""
    for i in range(len(conv)):
        a, b = conv[i], conv[(i + 1) % len(conv)]
        poly = _clip(poly, lambda p, a=a, b=b: (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]))
        if not poly:
            break
    return poly


def _unit(v):
    ln = math.hypot(*v)
    return v[0] / ln, v[1] / ln


def _brace_strip(P, Q, width):
    """Brace that fits corner to corner in a bay: its upper edge passes P (under the top tube at the outer
    vertical), its lower edge passes Q (above the bottom tube at the inner vertical / centre post)."""
    dx, dy = Q[0] - P[0], Q[1] - P[1]
    L = math.hypot(dx, dy)
    th = math.atan2(dy, dx) + math.asin(min(1.0, width / L))
    return _strip(P, (P[0] + math.cos(th), P[1] + math.sin(th)), width, -1)


def _strip(P, Q, width, side):
    """Long band of the given width along P->Q: side +1 to the left of the line, -1 to the right."""
    u = _unit((Q[0] - P[0], Q[1] - P[1]))
    n = (-u[1], u[0])
    o0, o1 = (0, width) if side > 0 else (-width, 0)
    E = 1000
    A = (P[0] - E * u[0], P[1] - E * u[1])
    B = (Q[0] + E * u[0], Q[1] + E * u[1])
    return [(A[0] + o0 * n[0], A[1] + o0 * n[1]), (B[0] + o0 * n[0], B[1] + o0 * n[1]),
            (B[0] + o1 * n[0], B[1] + o1 * n[1]), (A[0] + o1 * n[0], A[1] + o1 * n[1])], u


def piece_cuts(poly, u):
    """Long point, short point and the end cuts (degrees off square) of one straight tube piece."""
    pr = [p[0] * u[0] + p[1] * u[1] for p in poly]
    lo, hi = min(pr), max(pr)
    sides, ends = [], ([], [])
    for i in range(len(poly)):
        p, q = poly[i], poly[(i + 1) % len(poly)]
        e = (q[0] - p[0], q[1] - p[1])
        ln = math.hypot(*e)
        if ln < 1e-6:
            continue
        cross = abs(e[0] * u[1] - e[1] * u[0]) / ln
        if cross < 1e-4:
            sides.append(ln)
            continue
        off = math.degrees(math.atan2(abs(e[0] * u[0] + e[1] * u[1]), abs(e[0] * u[1] - e[1] * u[0])))
        mid = (p[0] + q[0]) / 2 * u[0] + (p[1] + q[1]) / 2 * u[1]
        ends[0 if mid - lo < hi - mid else 1].append(off)
    if len(sides) >= 2:
        lg, sh = max(sides), min(sides)
    else:
        lg = sh = hi - lo
    return lg, sh, ends


def _cut_text(lst):
    lst = [round(a, 1) for a in lst]
    if not lst or all(a < 0.25 for a in lst):
        return "square"
    if len(lst) == 1:
        return f"{lst[0]:g} deg"
    return " + ".join("0" if a < 0.25 else f"{a:g}" for a in lst) + " deg (2 cuts)"


def _bay_brace(xa, xb, top, bot, down, width):
    """Diagonal brace corner to corner in the bay between xa and xb (faces of the verticals). top(x) is the
    underside of the top tube, bot(x) the top of the bottom tube. down: from the top at xa to the bottom at xb;
    otherwise from the bottom at xa to the top at xb. Returns (polygon, axis) or None."""
    if down:
        bay = [(xa, bot(xa)), (xb, bot(xb)), (xb, top(xb)), (xa, top(xa))]
        s, u = _brace_strip((xa, top(xa)), (xb, bot(xb)), width)
        poly = _clip_box(s, bay)
    else:                                        # the same brace, mirrored left to right
        bay = [(-xb, bot(xb)), (-xa, bot(xa)), (-xa, top(xa)), (-xb, top(xb))]
        s, u = _brace_strip((-xb, top(xb)), (-xa, bot(xa)), width)
        poly = [(-x, y) for x, y in reversed(_clip_box(s, bay))]
        u = (-u[0], u[1])
    return (poly, u) if len(poly) >= 3 else None


def _merge_txt(merge):
    if merge <= 1e-9:
        return "the top tube sits on the bottom tube (nothing merged)"
    return f"the top tube's lowest {merge:g} in merged into the bottom tube"


def ss_depth(d, ang):
    """Overall height of the single-slope two-tube truss: 12 in, more if needed so the verticals between the
    tubes are at least as high as the tube is deep (4 in tube: 4 in verticals), rounded up to 1/2 in."""
    dv = d / math.cos(ang)
    return max(SS_DEPTH, math.ceil((2 * dv + d) * 2 - 1e-6) / 2)


def truss_geom(kind, w, ang, d, big=False, depth=SS_DEPTH, brace=GT_BRACE, merge=GT_MERGE):
    """kind 'gable' (w = column face to column face, ang = roof angle, d = tube depth),
    'beam' (one tube, single slope), 'double' (two parallel tubes, single slope) or
    'tri' (single-slope triangle: bottom tube, top tube along the roof, post at the high column).
    Braces zig-zag: the two braces at a vertical meet at the same point (both at its top or both at its foot)."""
    ta, ca = math.tan(ang), math.cos(ang)
    dv = d / ca                                  # depth of a sloping tube, measured plumb
    M = []                                       # (mark, name, size, polygon, axis)
    g = dict(kind=kind, w=w, ang=ang, d=d, dv=dv, big=big, merge=merge)
    if kind in ("gable", "tri"):
        gab = kind == "gable"
        half = w / 2 if gab else w               # tri: like one half of a gable, the post at the high column
        joint = d - merge + dv                   # the top tube's lowest inch (or merge in) is merged into the bottom tube
        yt = (lambda x: joint + ta * min(x, w - x)) if gab else (lambda x: joint + ta * x)
        yu = lambda x: yt(x) - dv                          # its underside
        xm = (d - yu(0)) / ta if yu(0) < d and ta > 0 else 0.0
        g.update(half=half, yt=yt, yu=yu, xm=xm, joint=joint, centre=yt(half))
        above = lambda q: q[1] - d
        ru = _unit((half, ta * half))
        M.append(("BC", "Bottom tube", "main", [(0, 0), (w, 0), (w, d), (0, d)], (1, 0)))
        p = d / 2                                          # verticals are the main tube, deep side showing
        if gab:
            M.append(("R", "Top tube", "main", _clip([(0, yu(0)), (half, yu(half)), (half, yt(half)), (0, yt(0))], above), ru))
            M.append(("R", "Top tube", "main", _clip([(half, yu(half)), (w, yu(0)), (w, yt(0)), (half, yt(half))], above),
                      (ru[0], -ru[1])))
            M.append(("CP", "Centre post", "main", [(half - p, d), (half + p, d), (half + p, yu(half + p)), (half, yu(half)),
                                                    (half - p, yu(half - p))], (0, 1)))
            post = half                                    # centre of the post the verticals count to
        else:
            M.append(("R", "Top tube", "main", _clip([(0, yu(0)), (w, yu(w)), (w, yt(w)), (0, yt(0))], above), ru))
            M.append(("HP", "High post", "main", [(w - d, d), (w, d), (w, yu(w)), (w - d, yu(w - d))], (0, 1)))
            post = w - p
        verts, sp = [], post
        if big:
            nsp = max(1, math.ceil(post / (GT_VERT_MAX * 12) - 1e-9))
            sp = post / nsp
            verts = [k * sp for k in range(1, nsp)]
            for i, xv in enumerate(verts, 1):
                for x in ((xv, w - xv) if gab else (xv,)):
                    M.append((f"V{i}", "Vertical", "main", [(x - p, d), (x + p, d), (x + p, yu(x + p)), (x - p, yu(x - p))], (0, 1)))
            faces = verts + [post]
            last = len(faces) - 2
            for j in range(len(faces) - 1):           # no brace in the end bay: too shallow
                xa, xb = faces[j] + p, faces[j + 1] - p
                down = (last - j) % 2 == 0             # next to the post: from the top down to its foot, then zig-zag
                bb = _bay_brace(xa, xb, yu, lambda x: d, down, brace)
                if bb:
                    poly, u = bb
                    M.append((f"D{j + 1}", "Diagonal brace", "brace", poly, u))
                    if gab:
                        M.append((f"D{j + 1}", "Diagonal brace", "brace", [(w - x, y) for x, y in reversed(poly)], (-u[0], u[1])))
        g.update(verts=verts, sp=sp, top=yt(half))
    elif kind == "beam":
        M.append(("B", "Roof beam", "main", [(0, 0), (w, ta * w), (w, ta * w + dv), (0, dv)], (ca, math.sin(ang))))
        g.update(top=ta * w + dv)
    else:                                        # two parallel tubes, verticals and zig-zag braces
        u = (ca, math.sin(ang))
        M.append(("T", "Top tube", "main", [(0, depth - dv), (w, ta * w + depth - dv), (w, ta * w + depth), (0, depth)], u))
        M.append(("BT", "Bottom tube", "main", [(0, 0), (w, ta * w), (w, ta * w + dv), (0, dv)], u))
        nsp = max(1, math.ceil(w / (SS_VERT_MAX * 12) - 1e-9))
        sp = (w - SS_VERT_W) / nsp
        q = SS_VERT_W / 2
        cs = [q + k * sp for k in range(nsp + 1)]
        for c in cs:
            M.append(("V", "Vertical", "main", [(c - q, ta * (c - q) + dv), (c + q, ta * (c + q) + dv),
                                                 (c + q, ta * (c + q) + depth - dv), (c - q, ta * (c - q) + depth - dv)], (0, 1)))
        for j in range(len(cs) - 1):             # B1 from the top of V1 to the foot of V2, B2 from there to the top of V3 ...
            bb = _bay_brace(cs[j] + q, cs[j + 1] - q, lambda x: ta * x + depth - dv, lambda x: ta * x + dv,
                            j % 2 == 0, brace)
            if bb:
                M.append(("D", "Diagonal brace", "brace", bb[0], bb[1]))
        g.update(verts=cs, sp=sp, top=ta * w + depth, depth=depth)
    g["members"] = M
    return g


def truss_cutlist(g):
    """Rows (mark, name, size, qty, long, short, cut A, cut B) and inches of each size for one truss."""
    rows, order, tot = {}, [], {}
    for mk, nm, size, poly, u in g["members"]:
        lg, sh, ends = piece_cuts(poly, u)
        tot[size] = tot.get(size, 0.0) + lg
        if mk not in rows:
            a, b = _cut_text(ends[0]), _cut_text(ends[1])
            deg = math.degrees(g["ang"])
            if g["kind"] in ("gable", "tri") and mk == "R":
                a = f"plumb {deg:.1f} deg + level {fin(g['xm'])}" if g["xm"] > 0.05 else f"plumb {deg:.1f} deg"
                b = f"plumb mitre {deg:.1f} deg" if g["kind"] == "gable" else f"plumb {deg:.1f} deg"
            rows[mk] = [mk, nm, size, 0, lg, sh, a, b]
            order.append(mk)
        rows[mk][3] += 1
    return [rows[k] for k in order], tot


# ----------------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------------
def cl(x):
    return math.ceil(x - 1e-9)


def pieces_txt(pcs):
    """Channel pieces (in) grouped longest first: 4 x 13'-11" + 2 x 6'."""
    cnt = {}
    for x in pcs:
        cnt[x] = cnt.get(x, 0) + 1
    return " + ".join(f"{n} x {fin(x)}" for x, n in sorted(cnt.items(), reverse=True))


def ceil_to(x, m):
    return math.ceil(x / m - 1e-9) * m


def fmt(ft):
    """Feet as 9'-3" text."""
    inches = round(ft * 12 * 8) / 8
    f = int(inches // 12)
    i = inches - f * 12
    if abs(i) < 1e-9:
        return f"{f}'"
    istr = str(int(i)) if abs(i - round(i)) < 1e-9 else f"{i:.3f}".rstrip("0").rstrip(".")
    return f"{f}'-{istr}\""


_LEN = re.compile(
    r"""^\s*(\d+(?:\.\d+)?)\s*(?:'|ft|feet)?\s*(?:-?\s*(\d+(?:\.\d+)?)\s*(?:"|in|inch|inches)?)?\s*$""",
    re.I,
)


def parse_len(s):
    """'9.25' / "9'3" / '9\'-3"' / '9 3'  ->  feet as a float."""
    s = s.strip().replace("\u2033", '"').replace("\u2032", "'")
    if not s:
        raise ValueError("empty value")
    m = _LEN.match(s)
    if not m:
        raise ValueError(f"cannot read '{s}'")
    return float(m.group(1)) + (float(m.group(2)) / 12 if m.group(2) else 0.0)


def parse_in(s):
    """Inches as a plain number: 2, 2.5, 2"  """
    s = s.strip().replace('"', "").replace("in", "").strip()
    if not s:
        raise ValueError("empty value")
    return float(s)


def parse_list(s):
    return [parse_len(x) for x in re.split(r"[,;]", s) if x.strip()]


def parse_tube(s):
    """'3x1.5' -> (depth 3, width 1.5) in inches; the larger side is the vertical depth."""
    m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*(?:\"|in)?\s*[x\u00d7*]\s*(\d+(?:\.\d+)?)\s*(?:\"|in)?\s*$", s, re.I)
    if not m:
        raise ValueError(f"cannot read '{s}', write it like 3x1.5")
    a, b = float(m.group(1)), float(m.group(2))
    if a <= 0 or b <= 0:
        raise ValueError("tube sizes must be greater than zero")
    return max(a, b), min(a, b)


def auto_or(fn):
    """'Auto' or blank -> None (use the rule), else fn(text)."""
    return lambda s: None if s.strip().lower() in ("", "auto") else fn(s)


def parse_mm(s):
    """Tube wall thickness: '1.5' or '1.5 mm' -> 1.5."""
    m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*(?:mm)?\s*$", s, re.I)
    if not m or float(m.group(1)) <= 0:
        raise ValueError(f"cannot read '{s}', write the wall thickness in mm like 1.5")
    return float(m.group(1))


WALLS = {"front": "front", "back": "back", "left": "left", "right": "right",
         "f": "front", "b": "back", "l": "left", "r": "right"}


def parse_size(tok):
    m = re.match(r"^\s*(.+?)\s*[x\u00d7*]\s*(.+?)\s*$", tok, re.I)
    if not m:
        raise ValueError(f"size '{tok}' should look like 5.5x7")
    return parse_len(m.group(1)), parse_len(m.group(2))


# ----------------------------------------------------------------------------
# Wall panel layout along one elevation (all sizes in inches)
# ----------------------------------------------------------------------------
def col_spans(width, lines):
    """Column strips (x0, x1): end columns inside the wall, middle columns centred on their line."""
    out = []
    for i, b in enumerate(lines):
        if i == 0:
            out.append((0.0, COL_IN))
        elif i == len(lines) - 1:
            out.append((width - COL_IN, width))
        else:
            out.append((b - COL_IN / 2, b + COL_IN / 2))
    return out


def lay_panels(width, lines, h, tag, carry, store=None):
    """Lay 45 in panels along the wall, ignoring the middle columns (a panel cut at a column goes on
    after it). An offcut carried from the previous wall (OFFCUT_MIN or wider, with the factory hollow end)
    starts the wall. A gap up to GAP_OK at the end needs no piece; any bigger gap gets a cut piece: from the
    smallest stored offcut that is wide and tall enough, otherwise from a new panel.
    A sheet is 46 in: the last 1 in is hollow with a factory fold and slides over the next sheet ('hol').
    A piece for the end of a wall is cut from the plain side, so the hollow end stays on the offcut.
    store: shared list of offcuts dict(w, h, tag, hol), 3 in or wider (None = no reuse)."""
    cols = col_spans(width, lines)
    segs = [(cols[i][1], cols[i + 1][0]) for i in range(len(cols) - 1)]
    avail = max(sum(b - a for a, b in segs), 0.0)
    pieces, notes, d = [], [], 0.0
    carry_out = None
    stored, dropped = [], []                     # offcuts this wall put in the store / threw away

    def keep(w, hh, t, hol):                     # an offcut: to the store if 3 in or wider
        if w >= MIN_CUT - 1e-9 and store is not None:
            o = dict(w=w, h=hh, tag=t, hol=hol)
            store.append(o)
            stored.append(o)
        elif w > 1e-6:
            dropped.append(dict(w=w, tag=t))

    if carry:
        if carry["h"] >= h - 1e-6 and carry.get("hol", True) and avail > 1e-6:
            w = min(carry["w"], avail)
            pieces.append(dict(d0=0.0, d1=w, kind="carried", lab=carry["tag"]))
            d = w
            left = carry["w"] - w
            if left >= OFFCUT_MIN:
                carry_out = dict(w=left, h=carry["h"], tag=carry["tag"], hol=carry.get("hol", True))
            else:
                keep(left, carry["h"], carry["tag"], carry.get("hol", True))
        else:
            keep(carry["w"], carry["h"], carry["tag"], carry.get("hol", True))
            notes.append(f'offcut {carry["w"]:.4g} in from panel {carry["tag"]} is not tall enough for this wall, '
                         f'so it goes to the offcut store.')
    rem = max(avail - d, 0.0)
    full = int(rem / WALL_COVER + 1e-9)
    r = rem - full * WALL_COVER
    cut, src, stretch = None, None, 0.0
    if r <= GAP_OK + 1e-9:
        count, stretch = full, r
    else:
        cut = r
        fit = [o for o in (store or []) if o["w"] >= r - 1e-6 and o["h"] >= h - 1e-6]
        if fit:
            o = min(fit, key=lambda o: (o["w"], o["h"]))
            store.remove(o)
            src = o
            count = full
            keep(o["w"] - r, o["h"], o["tag"], o.get("hol", True))
        else:
            count = full + 1
            off = WALL_COVER - r                     # keeps the hollow end
            if off >= OFFCUT_MIN and carry_out is None:
                carry_out = dict(w=off, h=h, tag=f"{tag}{count}", hol=True)
            else:
                keep(off, h, f"{tag}{count}", True)
    for k in range(full):
        d0 = d + k * WALL_COVER
        d1 = d0 + WALL_COVER
        if k == full - 1 and cut is None:
            d1 = avail
        pieces.append(dict(d0=d0, d1=d1, kind="full", lab=str(k + 1)))
    if cut is not None:
        d0 = d + full * WALL_COVER
        if src:
            pieces.append(dict(d0=d0, d1=avail, kind="store", lab=src["tag"], src=src))
        else:
            pieces.append(dict(d0=d0, d1=avail, kind="cut", lab=str(count)))
    # turn running panel distance into pieces between the columns
    for pc in pieces:
        parts, pos = [], 0.0
        for a, b in segs:
            s0, s1 = max(pc["d0"], pos), min(pc["d1"], pos + (b - a))
            if s1 - s0 > 1e-6:
                parts.append((a + s0 - pos, a + s1 - pos))
            pos += b - a
        pc["parts"] = parts
    # at most two cut pieces per bay, one at each end
    for i, (a, b) in enumerate(segs, 1):
        n_cut = sum(1 for pc in pieces for p0, p1 in pc["parts"] if a - 1e-6 <= p0 and p1 <= b + 1e-6
                    and (pc["kind"] != "full" or len(pc["parts"]) > 1))
        if n_cut > 2:
            notes.append(f"WARNING: bay {i} has {n_cut} cut pieces; only 2 (one at each end) can be installed.")
    return dict(cols=cols, pieces=pieces, count=count, avail=avail, rule=avail / WALL_COVER,
                cut=cut, src=src, stretch=stretch, carry_out=carry_out, stored=stored, dropped=dropped,
                notes=notes)


# ----------------------------------------------------------------------------
# The calculation
# ----------------------------------------------------------------------------
def compute(p):
    if p.get("job") == "drywall":
        return compute_drywall(p)
    notes = []
    S, gable = p["span"], p["gable"]
    eave, ridge, m = p["eave"], p["ridge"], p["margin"]
    hi_front = (not gable) and p.get("high", "back") == "front"    # single slope: which long wall is the high one
    hi_wall, lo_wall = ("front", "back") if hi_front else ("back", "front")
    merge = p.get("joint")
    merge = GT_MERGE if merge is None else merge
    if merge < 0:
        raise ValueError("Truss joint at the column: 0 or more inches.")
    if S <= 0 or p["length"] <= 0:
        raise ValueError("Span and length must be greater than zero.")
    if ridge < eave:
        raise ValueError("Ridge height must not be lower than the eave height.")
    if S > MAX_SPAN + 1e-9:
        raise ValueError(f"Span is over {MAX_SPAN:g} ft. The truss design changes beyond that, so this version stops at {MAX_SPAN:g} ft.")
    t = p["thick"]
    if t <= 0:
        raise ValueError("Panel thickness must be greater than zero.")
    tp = p.get("thick_p") or t                   # partition panel thickness
    tr = p.get("thick_r") or t                   # roof panel thickness
    if tp <= 0 or tr <= 0:
        raise ValueError("Partition and roof thickness must be greater than zero.")
    wt = p.get("walls") or {k: "panel" for k in ("front", "back", "left", "right")}
    pan = {k: wt.get(k, "panel") == "panel" for k in ("front", "back", "left", "right")}
    rest_in = p.get("rest") or {}                  # front/back brick wall carries the truss: no columns on that side
    rest = {k: bool(rest_in.get(k)) and wt.get(k, "panel") == "brick" for k in ("front", "back")}
    no_walls = not any(pan.values())
    tt_user, mm_user = p.get("truss_tube"), p.get("truss_mm")         # None = Auto (the span rule)
    td, tw_ = tt_user or GABLE_TUBE[:2]
    pd, pw_ = p.get("purlin_tube", (3.0, 1.5))
    pc_web = p.get("purlin_ch", 3.0) if p.get("purlin_type", "Tube") == "C channel" else None   # C channel purlin: web (in)
    if pc_web is not None:
        if pc_web < 2 or pc_web > 12:
            raise ValueError("Purlin C channel web: 2 to 12 in.")
        pd, pw_ = pc_web, PC_FLANGE                  # deep = the web, wide = the flange
    mm_col, mm_tr = p.get("col_mm", 1.5), mm_user or GABLE_TUBE[2]       # tube wall thickness, mm
    mm_pu, mm_br = p.get("purlin_mm", 1.5), p.get("brace_mm", 1.5)
    vert_u = p["vert"] == "U"
    vert_w = t if vert_u else t + 1          # wall vertical channel width (in)
    tube = vert_w                            # column tube matches the vertical channel (in)
    win_w = t if p["win_type"] == "U" else t + 1
    pvert_w = tp if vert_u else tp + 1           # partition vertical channel width (in)
    for k, lab in (("front", "Front"), ("back", "Back"), ("left", "Left"), ("right", "Right")):
        if wt.get(k, "panel") == "brick" and rest.get(k):
            notes.append(f"{lab} wall is an existing brick wall that carries the truss: no panels, channels or columns "
                         f"on it; the truss ends rest on the wall top (keep it level at the eave height). "
                         f"A corner column stays where a panel wall meets it.")
        elif wt.get(k, "panel") == "brick":
            notes.append(f"{lab} wall is an existing brick wall: no panels or channels counted. Columns stay.")
        elif wt.get(k, "panel") == "open":
            notes.append(f"{lab} side is open (no wall): no panels or channels counted. Columns stay.")
    doors_l = [d for d in p["doors"] if pan[d["wall"]]]
    wins_l = [w for w in p["windows"] if pan[w["wall"]]]
    for kind, lst in (("Door", p["doors"]), ("Window", p["windows"])):
        for i, o in enumerate(lst, 1):
            if not pan[o["wall"]]:
                notes.append(f"{kind} {i} is on the {o['wall']} wall, which has no panel wall, so it is ignored.")
    rise = ridge - eave
    rise_in = rise * 12
    if abs(rise_in / 3 - round(rise_in / 3)) > 1e-6:
        notes.append(f"Rise is {rise_in:g} in. Keep it a multiple of 3 in (or at least a whole inch).")

    # ---- bays along the length
    bays = list(p["bays"])
    if bays:
        L = sum(bays)
        if abs(L - p["length"]) > 0.01:
            notes.append(f"Bays add up to {fmt(L)} but the length is {fmt(p['length'])}. Using the bays: {fmt(L)}.")
    else:
        n = max(1, cl(p["length"] / MAX_BAY))
        bays = [p["length"] / n] * n
        L = p["length"]
        notes.append(f"No bays entered: used {n} equal bays of {fmt(bays[0])}.")
    for b in bays:
        if b >= 17 - 1e-9:
            notes.append(f"A bay of {fmt(b)} is 17 ft or longer. The purlin may sag. Add a column.")
        elif b > MAX_BAY + 1e-9:
            notes.append(f"A bay of {fmt(b)} is a little over 15 ft. Your call; 15 ft is better.")
    nbl = len(bays)
    nbs = 1                                        # no columns inside the span: the truss spans up to 35 ft
    ys = [S * j / nbs for j in range(nbs + 1)]
    bounds = [0.0]
    for b in bays:
        bounds.append(bounds[-1] + b)

    def col_h(y):                                  # column height at distance y from the front wall
        if gable:
            return eave + rise * (1 - abs(y - S / 2) / (S / 2))
        return eave + rise * ((S - y) if hi_front else y) / S

    # ---- doors and windows over a column: warn in red, draw the opening red, keep calculating
    for kind, lst in (("Door", p["doors"]), ("Window", p["windows"])):
        for i, o in enumerate(lst, 1):
            if not pan[o["wall"]]:
                continue
            long_ = o["wall"] in ("front", "back")
            wl = L if long_ else S
            wi, x0 = o["w"] * 12, o["pos"] * 12
            if x0 < -1e-6 or x0 + wi > wl * 12 + 1e-6:
                notes.append(f"WARNING: {kind} {i} runs past the end of the {o['wall']} wall.")
            spans = col_spans(wl * 12, [b * 12 for b in (bounds if long_ else ys)])
            hit = [(a, b) for a, b in spans if x0 < b - 1e-6 and x0 + wi > a + 1e-6]
            if not hit:
                continue
            o["clash"] = True

            def free(c):                               # centre c (in): clear of every column, inside the wall
                return (c - wi / 2 >= COL_IN - 1e-6 and c + wi / 2 <= wl * 12 - COL_IN + 1e-6 and
                        not any(c - wi / 2 < b - 1e-6 and c + wi / 2 > a + 1e-6 for a, b in spans))
            sug = []
            for a, b in hit:
                lc = math.floor((a - wi / 2) / 3) * 3          # left of the column, to a 3 in step
                rc = math.ceil((b + wi / 2) / 3) * 3           # right of the column
                for c in (lc, rc):
                    if free(c) and c not in sug:
                        sug.append(c)
            where = ", ".join(f"at {fmt(a / 12)} to {fmt(b / 12)}" for a, b in hit)
            if sug:
                opt = " or ".join(f"{c / 12:g} ft" for c in sug)
                notes.append(f"WARNING: {kind} {i} on the {o['wall']} wall is over the column {where}. "
                             f"Move it: centre from left {opt}.")
            else:
                notes.append(f"WARNING: {kind} {i} on the {o['wall']} wall is over the column {where}, "
                             f"and there is no clear place for it on this wall. Make it narrower or move it to another wall.")

    # ---- partitions
    parts = []
    pcol = []                                      # partitions that sit on a column line
    if no_walls and p["partitions"]:
        notes.append("There are no panel walls, so the partitions are ignored.")
    for pos in ([] if no_walls else p["partitions"]):
        if pos <= 0.01 or pos >= L - 0.01:
            notes.append(f"Partition at {fmt(pos)} is outside the room and was ignored.")
            continue
        parts.append(pos)
        if any(abs(pos - b) < 0.01 for b in bounds[1:-1]):
            pcol.append(pos)
            notes.append(f"Partition at {fmt(pos)} is on a column line: move the truss there slightly onto the side channels.")
        else:
            notes.append(f"Partition at {fmt(pos)} is not on a column line: it sits between panels and needs vertical channels. Counts are unchanged.")
    P = len(parts)

    # ---- wall panels: laid elevation by elevation, Front -> Right -> Back -> Left -> partitions.
    #      A cut panel's offcut goes on to the next elevation (if wide and tall enough).
    split = bool(parts) and abs(tp - t) > 1e-9      # partitions get their own lines only if their thickness differs
    groups, pgroups = {}, {}
    use_carry = p.get("carry", True)
    L_in, S_in = L * 12, S * 12
    long_lines = [b * 12 for b in bounds]
    end_lines = [y * 12 for y in ys]

    def end_top(x):                                # end wall / partition top line at x in from the front
        return col_h(x / 12) * 12
    end_breaks = [S_in / 2] if gable else []

    def openings_on(wall):
        ds = [dict(d, n=i, x=d["pos"] * 12, wi=d["w"] * 12, hi=d["h"] * 12)
              for i, d in enumerate(p["doors"], 1) if d["wall"] == wall]
        ws = [dict(w, n=i, x=w["pos"] * 12, wi=w["w"] * 12, hi=w["h"] * 12, si=w["sill"] * 12)
              for i, w in enumerate(p["windows"], 1) if w["wall"] == wall]
        return ds, ws

    elev = []
    # order: the gable (sloped) end walls and partitions first, so their tall offcuts are in the store before the
    # long walls; then the long walls (same height together; single slope: the taller back wall first)
    long_order = ["front", "back"] if gable else [hi_wall, lo_wall]
    jobs = ([("wall", "left", None)] + [("part", None, i) for i in range(1, len(parts) + 1)]
            + [("wall", "right", None)] + [("wall", k, None) for k in long_order])
    names = {"front": ("Front long wall", "F"), "back": ("Back long wall", "B"),
             "left": ("Left end wall", "L"), "right": ("Right end wall", "R")}
    ctx = {"wall": dict(carry=None, store=[] if use_carry else None, last=None)}
    ctx["part"] = dict(carry=None, store=[] if use_carry else None, last=None) if split else ctx["wall"]

    def wall_notes(nm, lay_):
        for n_ in lay_["notes"]:
            notes.append(f"WARNING: {nm}: {n_[9:]}" if n_.startswith("WARNING: ") else f"{nm}: {n_}")

    for kind_, key, i in jobs:
        if kind_ == "wall":
            name, tag = names[key]
            is_long = key in ("front", "back")
            width, lines = (L_in, long_lines) if is_long else (S_in, end_lines)
            if is_long:
                hh = (eave if (key == lo_wall or gable) else ridge) * 12
                top, breaks = (lambda x, hh=hh: hh), []
            else:
                hh = ridge * 12
                top, breaks = end_top, end_breaks
            e = dict(key=key, name=name, kind=wt.get(key, "panel"), width=width, lines=lines, top=top,
                     breaks=breaks, h=hh, gable_end=(not is_long), tag=tag, lay=None,
                     mirror=key in ("back", "left"))     # seen from outside
            c = ctx["wall"]
            if pan[key]:
                e["doors"], e["windows"] = openings_on(key)
                lay_ = lay_panels(width, lines, hh, tag, c["carry"] if use_carry else None, c["store"])
                c["carry"], c["last"] = lay_["carry_out"], lay_
                e["lay"] = lay_
                g = groups.setdefault(round(hh / 12, 4), [0, []])
                g[0] += lay_["count"]
                g[1].append(f"{name.split()[0].lower()} {lay_['count']}")
                wall_notes(name, lay_)
            else:
                e["doors"], e["windows"] = [], []
        else:
            pos = parts[i - 1]
            tag = f"P{i}"
            e = dict(key="partition", name=f"Partition @ {fmt(pos)}", kind="panel", width=S_in, lines=end_lines,
                     top=end_top, breaks=end_breaks, h=ridge * 12, gable_end=True, tag=tag, on_col=pos in pcol,
                     doors=[], windows=[], mirror=True)     # seen from the left end, like the left wall
            c = ctx["part"]
            lay_ = lay_panels(S_in, end_lines, ridge * 12, tag, c["carry"] if use_carry else None, c["store"])
            c["carry"], c["last"] = lay_["carry_out"], lay_
            e["lay"] = lay_
            grp = pgroups if split else groups
            g = grp.setdefault(round(ridge, 4), [0, []])
            g[0] += lay_["count"]
            g[1].append(f"partition{(' ' + str(i)) if len(parts) > 1 else ''} {lay_['count']}")
            wall_notes(e["name"], lay_)
        elev.append(e)
    left_over = []
    for c in ([ctx["wall"], ctx["part"]] if split else [ctx["wall"]]):
        if c["last"] is not None:
            c["last"]["last"] = True
        left_over += list(c["store"] or []) + ([c["carry"]] if (c["carry"] and use_carry) else [])
    if left_over:
        notes.append("Wall panel offcuts left at the end: " +
                     ", ".join(f'{o["tag"]} {o["w"]:.3g}" x {o["h"] / 12:.4g} ft' for o in left_over) + ".")
    if p["spare"] and not no_walls:
        g = groups.setdefault(round(ridge, 4), [0, []])
        g[0] += p["spare"]
        g[1].append(f"spare {p['spare']}")
    wall_area = sum(h * g[0] for h, g in groups.items()) * WALL_W
    part_area = sum(h * g[0] for h, g in pgroups.items()) * WALL_W

    # ---- roof sheets
    ov = p["overhang"] if p["overhang"] is not None else (1.0 if L * S > 500 else 0.5)
    run = S / 2 if gable else S
    slope = math.hypot(run, rise)
    ov_n = 1 if gable else 2                       # overhang past each eave: a gable sheet has one eave, a single slope two
    plen_raw = slope + ov_n * ov                   # (the overhang is on all four sides of the room)
    plen = math.ceil(plen_raw * 12 - 1e-6) / 12      # exact length rounded up to the next inch
    if p.get("roof_len"):                          # your own sheet length
        plen = p["roof_len"]
        if plen < slope - 1e-6:
            notes.append(f"WARNING: roof sheet {fmt(plen)} is shorter than the slope ({fmt(slope)}).")
    slopes = 2 if gable else 1
    roof_len = L + 2 * ov
    per_slope = cl(roof_len / ROOF_SHEET)
    sheets = per_slope * slopes
    roof_area = sheets * plen * ROOF_W

    # ---- channels: rolled to length, one piece per bay. A 3 in column is shared 1.5 in to each side, so a
    #      piece runs to the column centre line (corner columns too). Every piece is rounded up to the next inch.
    half = COL_IN / 2
    vname = f"{'U' if vert_u else 'C'} Channel {vert_w:g} in"
    pvname = f"{'U' if vert_u else 'C'} Channel {pvert_w:g} in"
    uname, puname = f"U Channel {t:g} in", f"U Channel {tp:g} in"
    if not split:
        pvname, puname = vname, uname
    chan = []                                       # (material, use, [piece lengths in inches])
    chan_p = []                                     # every piece: (material, length in, place, kind)

    def ch_add(mat, use, pcs, place="", kind=""):
        pcs = [math.ceil(x - 1e-6) for x in pcs if x > 1e-6]
        chan_p.extend((mat, x, place, kind) for x in pcs)
        for c_ in chan:
            if c_[0] == mat and c_[1] == use:
                c_[2].extend(pcs)
                return
        if pcs:
            chan.append([mat, use, pcs])

    def bay_pieces(lines_ft):                     # bay lengths between column centres, corners 1.5 in in
        out = []
        for j in range(len(lines_ft) - 1):
            ln = (lines_ft[j + 1] - lines_ft[j]) * 12
            ln -= half * ((j == 0) + (j == len(lines_ft) - 2))
            out.append(ln)
        return out

    def top_pieces():                             # end wall / partition top: sloped from the corner column centre
        if gable:
            run_ = S * 12 / 2 - half
            return [run_ * math.hypot(S * 12 / 2, rise_in) / (S * 12 / 2)] * 2
        run_ = S * 12 - 2 * half
        return [run_ * math.hypot(S * 12, rise_in) / (S * 12)]

    for side in ("front", "back"):
        if pan[side]:
            ch_add(uname, "walls (top and bottom)", bay_pieces(bounds) * 2, side, "top and bottom")
            ch_add(vname, "wall verticals", [col_h(0 if side == "front" else S) * 12] * (2 * nbl), side, "verticals")
    end_v = [h_ * 12 for j in range(nbs) for h_ in (col_h(ys[j]), col_h(ys[j + 1]))]
    top_kind = "gable tops, sloped" if gable else "top, sloped"
    for side in ("left", "right"):
        if pan[side]:
            ch_add(uname, "walls (top and bottom)", bay_pieces(ys), side, "bottom")
            ch_add(uname, "walls (top and bottom)", top_pieces(), side, top_kind)
            ch_add(vname, "wall verticals", end_v, side, "verticals")
    for k_, _ in enumerate(parts, 1):
        pl_ = "partition" + (f" {k_}" if len(parts) > 1 else "")
        use_ = "walls (top and bottom)" if not split else "partitions (top and bottom)"
        ch_add(puname, use_, bay_pieces(ys), pl_, "bottom")
        ch_add(puname, use_, top_pieces(), pl_, top_kind)
        ch_add(pvname, "wall verticals" if not split else "partition verticals", end_v, pl_, "verticals")
    win_name = f"{p['win_type']} Channel {win_w:g} in"
    for i_, w in enumerate(wins_l, 1):              # 6 in per joint, 3 in to each of the two pieces meeting there
        ch_add(win_name, "window frames", [w["w"] * 12 + 6] * 2 + [w["h"] * 12 + 6] * 2, f"window {i_}", "window frame")
    for i_, d in enumerate(doors_l, 1):             # leaf corners are jointed inwards: exact sizes
        if d["type"] != "panel":                    # frame only / aluminium / PVC door: window channel on 3 sides
            ch_add(win_name, "door frames", [d["h"] * 12 + 3] * 2 + [d["w"] * 12 + 6], f"door {i_}", "door frame")
        if d["type"] == "panel":
            ch_add(uname, "door leaf edges", [d["h"] * 12] * 2 * d["leaves"], f"door {i_}", "leaf sides")
            ch_add(uname, "door leaf edges", [d["w"] * 12 / d["leaves"]] * 2 * d["leaves"], f"door {i_}",
                   "leaf top and bottom")

    def chan_sizes():                               # one line per channel and length, like the wall panels
        out = []
        for mat in dict.fromkeys(c_[0] for c_ in chan):
            lens = sorted({x for m_, x, _, _ in chan_p if m_ == mat}, reverse=True)
            rows_ = []
            for x in lens:
                pp = [(pl_, kd) for m_, x2, pl_, kd in chan_p if m_ == mat and x2 == x]
                places = {}
                for pl_, _ in pp:
                    places[pl_] = places.get(pl_, 0) + 1
                kinds = list(dict.fromkeys(kd for _, kd in pp))
                where = (", ".join(f"{pl_}{':' if pl_[-1:].isdigit() else ''} {n_}" for pl_, n_ in places.items())
                         + f" ({', '.join(kinds)})")
                rows_.append((x, len(pp), where))
            tot = sum(x * n_ for x, n_, _ in rows_)
            out.append((mat, rows_, tot / 12, sum(n_ for _, n_, _ in rows_)))
        return out
    frame_each = [(i_, ceil_to(2 * d["h"] + d["w"] + 1.0, 10))   # bent frame: EPS panel doors only; 6 in x 2 joints
                  for i_, d in enumerate(doors_l, 1) if d["type"] == "panel"]
    frame_total = sum(f for _, f in frame_each)

    for i, w in enumerate(wins_l, 1):
        if w["wall"] in ("front", "back"):
            wall_top = ridge if w["wall"] == hi_wall else eave
        else:
            wall_top = min(col_h(w["pos"]), col_h(w["pos"] + w["w"]))
        if w["sill"] + w["h"] > wall_top - 0.1 + 1e-9:
            notes.append(f"Window {i}: sill {fmt(w['sill'])} + height {fmt(w['h'])} reaches the top of the "
                         f"{w['wall']} wall ({fmt(wall_top)}). Lower the sill.")

    # ---- structure
    lines = nbl + 1
    mids = nbs - 1                                 # middle columns across a wall longer than 15 ft
    mid_walls = 2 + len(pcol)                      # end walls + partitions on a column line
    col_xs = {}                                    # column positions along the length, per long side
    for k_ in ("front", "back"):
        col_xs[k_] = ([x_ for i_, x_ in enumerate(bounds) if (i_ == 0 and pan["left"]) or (i_ == nbl and pan["right"])]
                      if rest[k_] else list(bounds))
    ncols = len(col_xs["front"]) + len(col_xs["back"]) + mids * mid_walls
    col_total = (len(col_xs["front"]) * col_h(0) + len(col_xs["back"]) * col_h(S)
                 + mid_walls * sum(col_h(y) for y in ys[1:-1]))
    n_truss = lines
    w_in = S * 12 - 2 * tube
    tube_t = f"{td:g}x{tw_:g} x {mm_tr:g} mm"
    brace_t = f"{tw_:g}x{tw_:g} x {mm_br:g} mm"                # brace as wide as the truss tube
    col_t = f"{tube:g}x{tube:g} x {mm_col:g} mm"
    sk = None if gable else ss_kind(S, p.get("ss_truss", "Auto"))
    _jd = td if gable else (tt_user or truss_auto(S, gable, sk))[0]
    if (gable or sk == "tri") and merge > _jd + 1e-9:
        raise ValueError(f"Truss joint at the column: at most the tube depth ({_jd:g} in).")
    auto_t = truss_auto(S, gable, sk)
    if gable:
        ang = math.atan2(rise_in, S * 12 / 2)
        big = S > GT_SMALL + 1e-9
        truss = truss_geom("gable", w_in, ang, td, big=big, brace=tw_, merge=merge)
        txt = (f"Gable truss, span {fmt(S)}: bottom tube, two top tubes and a centre post in {tube_t}; the tubes merge "
               f"at the column (joint {fin(truss['joint'])}: {_merge_txt(merge)}, "
               f"top tube cut level for {fin(truss['xm'])}).")
        if big:
            nd = sum(1 for m_ in truss["members"] if m_[0].startswith("D"))
            txt += (f" Over {GT_SMALL:g} ft: {2 * len(truss['verts'])} verticals {fmt(truss['sp'] / 12)} apart "
                    f"and {nd} diagonal braces in {brace_t}, zig-zag: the two braces at a vertical meet at the same "
                    f"point (at the foot of the centre post).")
            if truss["sp"] < GT_VERT_MAX * 12 - 12 - 1e-6:
                txt += f" Verticals come out {fmt(truss['sp'] / 12)} apart, a little under 4 ft, to stay under 5 ft."
        notes.append(txt)
    else:
        # single slope, by span (column centres): one tube up to 15 ft, a 1 ft two-tube truss beyond
        ang = math.atan2(rise_in, S * 12)
        d_, w_ = tt_user or auto_t[:2]
        mm = mm_user or auto_t[2]
        td, tw_, mm_tr = d_, w_, mm
        tube_t = f"{d_:g}x{w_:g} x {mm:g} mm"
        brace_t = f"{w_:g}x{w_:g} x {mm_br:g} mm"
        if sk == "beam":
            truss = truss_geom("beam", w_in, ang, d_)
            notes.append(f"Single slope, span {fmt(S)}: one {tube_t} tube from the low column to the high column "
                         f"(ends cut {math.degrees(ang):.1f} deg).")
        elif sk == "tri":
            big = S > GT_SMALL / 2 + 1e-9
            truss = truss_geom("tri", w_in, ang, d_, big=big, brace=w_, merge=merge)
            txt = (f"Single slope, span {fmt(S)}: triangle truss in {tube_t}: level bottom tube, top tube along the roof "
                   f"and a post at the high column ({fin(truss['top'] - d_)} high). The tubes merge at the low column "
                   f"(joint {fin(truss['joint'])}: {_merge_txt(merge)}, "
                   f"top tube cut level for {fin(truss['xm'])}).")
            if big:
                nd = sum(1 for m_ in truss["members"] if m_[0].startswith("D"))
                txt += (f" {len(truss['verts'])} verticals {fmt(truss['sp'] / 12)} apart and {nd} diagonal braces in "
                        f"{brace_t}, zig-zag: the two braces at a vertical meet at the same point.")
            notes.append(txt)
        else:
            truss = truss_geom("double", w_in, ang, d_, depth=ss_depth(d_, ang), brace=w_)
            nv = len(truss["verts"])
            dep = truss["depth"]
            notes.append(f"Single slope, span {fmt(S)}: truss of two parallel {tube_t} tubes, {fin(dep)} high, "
                         f"{nv} verticals {fmt(truss['sp'] / 12)} apart ({fin(dep - 2 * truss['dv'])} between the tubes, "
                         f"at least the tube depth), braced zig-zag in {brace_t}: brace 1 from the top of vertical 1 to "
                         f"the foot of vertical 2, brace 2 from there to the top of vertical 3, and so on.")
            if truss["sp"] < SS_VERT_MIN * 12 - 1e-6:
                notes.append(f"Truss verticals come out {fmt(truss['sp'] / 12)} apart, a little under 4 ft, to stay under 5 ft.")
    auto_txt = f"{auto_t[0]:g}x{auto_t[1]:g} x {auto_t[2]:g} mm"
    if (tt_user or mm_user) and tube_t != auto_txt:
        notes.append(f"Truss tube {tube_t} is your choice; the span rule (Auto) gives {auto_txt}.")
    cut_rows, cut_tot = truss_cutlist(truss)
    truss_each = cut_tot.get("main", 0.0) / 12
    brace_each = cut_tot.get("brace", 0.0) / 12
    brace_total = n_truss * brace_each
    truss.update(tube_t=tube_t, brace_t=brace_t, cut_rows=cut_rows, each=truss_each, brace_each=brace_each,
                 n=n_truss, angle=math.degrees(ang), span=S, rise=rise_in, col=tube, pd=pd, pw=pw_, gable=gable)
    truss_total = n_truss * truss_each
    n_main = cl(plen / 5)                          # purlins per slope (edge side is the wall U channel)
    front_real = bool(p["extra_eave"]) or not pan["front"]     # real purlin at an edge with no wall U channel
    back_real = bool(p["extra_eave"]) or not pan["back"]
    n_edge = int(front_real) + int(back_real)
    if gable:
        purlins = slopes * n_main + n_edge
    else:
        purlins = max(n_main - 1, 0) + n_edge
    t2t = bool(p.get("t2t", False))
    off_ = t / 12                                  # truss moved aside at a partition by one panel thickness
    trs_ = [b - off_ if any(abs(b - pp) < 0.01 for pp in pcol) else b for b in bounds]
    purlin_pcs = {}                                # truss to truss: cut length (in) -> pieces
    # open side, truss to truss: the edge purlin sits on the column line, welded column to column
    col_edge = {k_: t2t and wt.get(k_, "panel") == "open" and not rest[k_] for k_ in ("front", "back")}
    n_cole = int(col_edge["front"] and front_real) + int(col_edge["back"] and back_real)
    if t2t:                                        # welded between the trusses: bay less the truss tube width
        for a_, b_ in zip(trs_[:-1], trs_[1:]):
            x_ = math.floor(((b_ - a_) * 12 - tw_) * 8 + 1e-6) / 8      # cut to fit: rounded down to 1/8 in
            if purlins - n_cole:
                purlin_pcs[x_] = purlin_pcs.get(x_, 0) + purlins - n_cole
        for a_, b_ in (zip(bounds[:-1], bounds[1:]) if n_cole else ()):
            x_ = math.floor(((b_ - a_) * 12 - tube) * 8 + 1e-6) / 8     # column to column: bay less the column size
            purlin_pcs[x_] = purlin_pcs.get(x_, 0) + n_cole
        purlin_len = sum(x_ * n_ for x_, n_ in purlin_pcs.items()) / 12 / max(purlins, 1)
    else:
        purlin_len = L - 0.5
    purlin_total = purlins * purlin_len
    tube_p = f"{pd:g}x{pw_:g} x {mm_pu:g} mm"
    if pc_web is not None:
        tube_p = pc_name(pc_web)
        ch_add(f"C Channel {pc_web:g} in", "purlins",
               [x_ for x_, n_ in purlin_pcs.items() for _ in range(n_)] if purlin_pcs else [purlin_len * 12] * purlins,
               "roof", "purlins")
    same_tube = tube_t == tube_p
    roof_tube_len = cl((truss_total + purlin_total) / 20)
    if pc_web is not None:
        notes.append(f"Purlins: {tube_p}, priced as the wall C channel {pc_web:g} in. Web square to the slope, flanges on the "
                     f"truss and under the roof sheet, open side facing up the slope (to the ridge), as is usual for C purlins: "
                     f"the roof load then twists it less. " + (f"Welded between the trusses, top flush with the truss top."
                     if t2t else f"The truss sits {pd / math.cos(ang):.2f} in (the web, measured plumb) below the column top."))
    elif t2t:
        notes.append(f"Purlins truss to truss: the truss top is flush with the column top and touches the roof; purlins "
                     f"{pd:g}x{pw_:g} are welded between the trusses, top flush with the truss top, turned to the slope. "
                     f"Each piece = bay less the {tw_:g} in truss tube width. Truss tube {tube_t}, purlin tube {tube_p}.")
    if n_cole:
        sides_ = " and ".join(k_ for k_ in ("front", "back") if col_edge[k_] and (front_real if k_ == "front" else back_real))
        notes.append(f"Open {sides_} side: the edge purlin sits on the column line, welded column to column, top flush "
                     f"with the column top. Each piece = bay less the {tube:g} in column.")
    else:
        notes.append(f"Purlins {pd:g}x{pw_:g} turned to the roof slope: {pd:g} in square to the slope, "
                     f"{pd / math.cos(ang):.2f} in measured plumb, so the truss sits {pd / math.cos(ang):.2f} in below the column top. "
                     f"Truss tube {tube_t}, purlin tube {tube_p}.")

    # ---- roof trim and fasteners
    ridge_caps = cl(sheets / 2) if gable else 0
    crest = cl(sheets * (4 if gable else 8) * (1 + m))
    mid = max(n_main - 1, 0)
    screws = cl(sheets * (8 + 2 * mid) * (1 + m))
    perim = 2 * (roof_len + plen * slopes)
    end_len = cl(perim * 1.10 / 10)
    gutter_total = (2 if gable else 1) * roof_len
    gutter_len = cl(gutter_total / 10)
    anchors = cl(ncols * 4 * (1 + m))

    # ---- table rows: (kind, item, quantity, how)
    R = []
    R.append(("sec", "WALL PANELS", "", f"{WALL_W} ft wide, counted at {WALL_COVER} in cover, {t:g} in thick"))
    if not groups:
        R.append(("row", "No panel walls", "", "all sides are brick or open"))
    for h in sorted(groups):
        g = groups[h]
        R.append(("row", f"Wall panel {fmt(h)} long", f"{g[0]} pcs", ", ".join(g[1])))
    R.append(("sub", "Wall panel subtotal", f"{cl(wall_area):,} sq ft", f"{wall_area:,.1f} sq ft before rounding up"))
    if split:
        R.append(("sec", "PARTITION PANELS", "", f"{tp:g} in thick (different from the walls, so kept apart)"))
        for h in sorted(pgroups):
            g = pgroups[h]
            R.append(("row", f"Partition panel {fmt(h)} long", f"{g[0]} pcs", ", ".join(g[1])))
        R.append(("sub", "Partition panel subtotal", f"{cl(part_area):,} sq ft", f"{part_area:,.1f} sq ft before rounding up"))
    R.append(("sec", "ROOF PANELS", "", f"{ROOF_W} ft wide, {ROOF_SHEET * 12:.0f} in per sheet, {tr:g} in thick"))
    R.append(("row", f"Roof panel {fmt(plen)} long", f"{sheets} pcs",
              f"{per_slope} per slope x {slopes}; slope {fmt(slope)} + "
              f"{fmt(ov) if gable else '2 x ' + fmt(ov)} overhang"))
    R.append(("sub", "Roof panel subtotal", f"{cl(roof_area):,} sq ft", f"{roof_area:,.1f} sq ft before rounding up"))
    R.append(("sec", "CHANNELS AND FRAMES", "", "rolled to length; each piece rounded up to the next inch"))
    for mat, rows_, tot_ft, n_pcs in chan_sizes():
        lab_ = f"{mat[0]} channel {mat.split()[2]} in"
        for x, n_, where in rows_:
            R.append(("row", f"{lab_}, {fin(x)} long", f"{n_} pcs", where))
        R.append(("sub", f"{lab_} subtotal", f"{tot_ft:.1f} ft", f"{n_pcs} pcs"))
    R.append(("row", "Door frame (bent, 3 sides, 10 ft lengths)",
              f"{frame_total:g} running ft",
              ", ".join(f"door {i}: {f:g}" for i, f in frame_each) or "no EPS panel doors"))
    R.append(("sec", "ROOF TRIM AND FASTENERS", "", f"screws, anchors and crest caps carry {m * 100:g}% extra"))
    R.append(("row", "Ridge caps", f"{ridge_caps}", "sheets / 2" if gable else "none on a single slope"))
    R.append(("row", "Crest caps", f"{crest}", f"{sheets} sheets x {4 if gable else 8} + {m * 100:g}%"))
    R.append(("row", "Roof screws", f"{screws}", f"{8 + 2 * mid} per sheet x {sheets} sheets + {m * 100:g}%"))
    R.append(("row", f"End channel {tr:g} in (10 ft lengths)", f"{end_len} lengths = {end_len * 10} ft",
              f"roof perimeter {perim:.1f} ft + 10%"))
    if p["gutter"]:
        R.append(("row", "Rain gutter (10 ft lengths)", f"{gutter_len} lengths = {gutter_len * 10} ft",
                  f"{2 if gable else 1} run(s) x {fmt(roof_len)} along the eave"))
    R.append(("sec", "STRUCTURE (20 ft tube lengths)", "", ""))
    R.append(("row", f"Column tube {col_t}", f"{cl(col_total / 20) * 20} running ft ({cl(col_total / 20)} lengths)",
              f"{ncols} columns = {col_total:.1f} ft; matches the {vert_w:g} in wall vertical channel"))
    truss_how = f"{n_truss} trusses x {truss_each:.2f} ft = {truss_total:.1f}"
    purl_how = (f"{purlins} purlin lines, cut between the trusses = {purlin_total:.1f}" if t2t
                else f"{purlins} purlins x {purlin_len:.1f} ft = {purlin_total:.1f}")
    if same_tube:
        R.append(("row", f"Roof structure tube {tube_t}", f"{roof_tube_len * 20} running ft ({roof_tube_len} lengths)",
                  f"{truss_how}; {purl_how}"))
    else:
        R.append(("row", f"Truss tube {tube_t}", f"{cl(truss_total / 20) * 20} running ft ({cl(truss_total / 20)} lengths)", truss_how))
        if pc_web is None:
            R.append(("row", f"Purlin tube {tube_p}", f"{cl(purlin_total / 20) * 20} running ft ({cl(purlin_total / 20)} lengths)", purl_how))
        else:
            R.append(("row", f"Purlin {tube_p}", f"{nice(round(purlin_total, 1))} running ft",
                      f"{purl_how}; counted and priced in the C channel {pc_web:g} in lines above"))
    p_nm = f"{pd:g}x{pw_:g}"
    for x_, n_ in (sorted(purlin_pcs.items(), reverse=True) if pc_web is None else []):
        R.append(("row", f"Purlin {p_nm}, {fin(x_)} long", f"{n_} pcs", "cut to fit between the trusses"))
    if purlin_pcs and pc_web is None:
        R.append(("sub", f"Purlin pieces total", f"{purlin_total:.1f} ft",
                  f"{sum(purlin_pcs.values())} pcs, cut from the purlin tube above"))
    if brace_total > 0:
        R.append(("row", f"Brace tube {brace_t}", f"{cl(brace_total / 20) * 20} running ft ({cl(brace_total / 20)} lengths)",
                  f"{n_truss} trusses x {brace_each:.2f} ft = {brace_total:.1f}"))
    R.append(("row", "Base plates 6x6, 6 mm", f"{ncols}", "one per column"))
    R.append(("row", "Anchors", f"{anchors}", f"{ncols} x 4 + {m * 100:g}%"))

    cols = [(b, 0.0) for b in col_xs["front"]] + [(b, S) for b in col_xs["back"]]
    for y in ys[1:-1]:
        cols += [(0.0, y), (L, y)] + [(pp, y) for pp in pcol]
    # ---- roof framing drawing: truss lines, purlin lines
    trs = trs_
    pl = []
    for k in range(1, n_main):
        yk = run * k / n_main
        pl.append((yk, "mid"))
        if gable:
            pl.append((S - yk, "mid"))
    if gable:
        pl += [(S / 2 - 0.125, "ridge"), (S / 2 + 0.125, "ridge")]
    if front_real:                                 # real edge purlins sit EDGE_OFF inside the wall line
        pl.append((tube / 24, "colline") if col_edge["front"] else (EDGE_OFF, "edge"))
    if back_real:                                  # ... or on the column line (open side, truss to truss)
        pl.append((S - tube / 24, "colline") if col_edge["back"] else (S - EDGE_OFF, "edge"))
    # ---- roof sheet layout along the length (a cut end sheet needs 10 in over the end column)
    nfull = int(math.floor(roof_len / ROOF_SHEET + 1e-9))
    rem = roof_len - nfull * ROOF_SHEET
    sheet_w = [ROOF_SHEET] * nfull
    cut_i, moved = None, False
    if rem > 1e-6:
        over_in = (L - (-ov + nfull * ROOF_SHEET)) * 12
        if over_in >= CUT_OVER_IN - 1e-9:
            cut_i = nfull
            sheet_w.append(rem)
        else:
            cut_i = nfull // 2
            sheet_w.insert(cut_i, rem)
            moved = True
            notes.append(f"Roof: the cut sheet ({rem * 12:.0f} in wide) would have only {max(over_in, 0):.0f} in over the end "
                         f"column (needs {CUT_OVER_IN} in), so it goes in the middle of {'each slope' if gable else 'the slope'}, "
                         f"resting on the purlins.")
    # ---- the roof panel as seen on each elevation (inches): true thickness (plumb), overhang at the eaves and the ends
    ang_r = math.atan2(rise, S / 2 if gable else S)
    tr_v = tr / math.cos(ang_r)
    ov_in, Rh = ov * 12, (lambda y: col_h(y) * 12)        # roof sheet underside at y ft from the front
    joints, xa = [], -ov
    for w_ in sheet_w[:-1]:
        xa += w_
        joints.append(xa * 12)
    for e in elev:
        if e["key"] in ("front", "back"):               # seen from that side: near edge, the surface up to the top
            near, wall_y = (-ov, 0.0) if e["key"] == "front" else (S + ov, S)
            top_ = max(Rh(y) for y in ([-ov, S + ov] + ([S / 2] if gable else []))) + tr_v
            e["roof"] = dict(kind="long", x0=-ov_in, x1=L * 12 + ov_in, soffit=Rh(wall_y), edge=Rh(near), tr=tr_v,
                             top=max(top_, Rh(near) + tr_v), joints=joints, ov=ov_in)
        else:                                           # end walls and partitions: the roof cut across, in profile
            xs_ = [-ov] + ([S / 2] if gable else []) + [S + ov]
            e["roof"] = dict(kind="end", pts=[(y * 12, Rh(y)) for y in xs_], tr=tr_v,
                             top=max(Rh(y) for y in xs_) + tr_v, ov=ov_in)
    layout = dict(L=L, S=S, bays=bays, ys=ys, parts=parts, ov=ov, bounds=bounds, cols=cols,
                  hi_front=hi_front, hi_wall=hi_wall, lo_wall=lo_wall, rest=rest, purlin_c=pc_web, vert_u=vert_u, vert_w=vert_w,
                  sec_purlins=[((S - y) if hi_front else y, k) for y, k in pl],
                  doors=doors_l, windows=wins_l, gable=gable,
                  t=t, tube=tube, trusses=trs, purlin_lines=pl, t2t=p.get("t2t", False),
                  n_truss=n_truss, n_purlins=purlins, n_cols=len(cols),
                  wall_types=wt, tp=tp, tr=tr, truss_lbl=tube_t, purlin_lbl=tube_p,
                  sheet_w=sheet_w, cut_i=cut_i, moved=moved, rem_in=rem * 12, plen=plen,
                  slopes=slopes, sheets=sheets, per_slope=per_slope)
    info = dict(truss_auto=auto_txt, rise_in=rise_in, ov=ov, slope=slope, plen=plen, vert_w=vert_w, win_w=win_w,
                tube=tube, truss_w=w_in)
    # ---- material list: one row per material, every use of the same material added together
    mats = {}

    def add(name, uom, mode, label, raw):
        if raw <= 1e-9:
            return
        m_ = mats.setdefault(name, dict(uom=uom, mode=mode, raw=0.0, parts=[]))
        m_["raw"] += raw
        m_["parts"].append((label, raw))

    def panel_label(grp):
        return " + ".join(f"{g[0]} x {fmt(h)}" for h, g in sorted(grp.items()))
    add(f"Wall Panel {t:g} in", "ft²", "area", "walls " + panel_label(groups), wall_area)
    if split:
        add(f"Wall Panel {tp:g} in", "ft²", "area", "partitions " + panel_label(pgroups), part_area)
    add(f"Roof Panel {tr:g} in", "ft²", "area", f"{sheets} sheets x {fmt(plen)}", roof_area)
    add(f"Square Pipe {col_t}", "ft", "tube", f"{ncols} columns", col_total)
    for mat, use, pcs in chan:
        add(mat, "ft", "len", f"{use}: {pieces_txt(pcs)}", sum(pcs) / 12)
    add(f"Tube {tube_t}", "ft", "tube", "truss", truss_total)
    if pc_web is None:
        add(f"Tube {tube_p}", "ft", "tube", "purlins", purlin_total)
    add(f"Tube {brace_t}", "ft", "tube", "truss braces", brace_total)
    add("Door Frame (bent)", "ft", "exact", ", ".join(f"door {i}: {f:g}" for i, f in frame_each), frame_total)
    leaves = sum(d["leaves"] for d in doors_l if d["type"] == "panel")
    add("Door Accessories (per leaf)", "units", "exact",
        f"{leaves} leaves (" + ", ".join(f"door {i}: {d['leaves']}" for i, d in enumerate(doors_l, 1)
                                       if d["type"] == "panel") + ")", leaves)
    for mk, lab in MAKES.items():                   # supplied windows and doors: one item each, per ft² of the opening
        for kind_, lst in (("Window", wins_l), ("Door", doors_l)):
            its = [(i, o) for i, o in enumerate(lst, 1) if o.get("make") == mk]
            add(f"{lab} {kind_}", "ft²", "exact", ", ".join(f"{kind_.lower()} {i}: {fmt(o['w'])} x {fmt(o['h'])}" for i, o in its),
                sum(o["w"] * o["h"] for _, o in its))
    add("Fabrication Charges", "ft²", "exact", f"floor {fmt(L)} x {fmt(S)}", L * S)
    add("Screws", "units", "exact", f"{8 + 2 * mid} per sheet + {m * 100:g}%", screws)
    add(f"End Channel {tr:g} in", "ft", "exact", f"roof edge {perim:.1f} ft + 10%, 10 ft lengths", end_len * 10)
    add("Plastic Cap", "units", "exact", f"{4 if gable else 8} per sheet + {m * 100:g}%", crest)
    add("Anchor Bolts", "units", "exact", f"{ncols} columns x 4 + {m * 100:g}%", anchors)
    add("Transport", "units", "exact", "amount typed for this job", 1)
    add("Ridge Caps", "units", "exact", "sheets / 2", ridge_caps)
    if p["gutter"]:
        add("Rain Gutter", "ft", "exact", f"{2 if gable else 1} run(s), 10 ft lengths", gutter_len * 10)
    add("Base Plates 6x6", "units", "exact", "one per column", ncols)
    materials = []
    for name, m_ in mats.items():
        raw = m_["raw"]
        if m_["mode"] == "area":
            q = cl(raw)
        elif m_["mode"] == "len":                 # channels: rolled to length, the sum of the pieces
            q = nice(raw)
        elif m_["mode"] == "tube":                # tube: 20 ft lengths, uses of the same tube rounded together
            q = int(ceil_to(raw, 20))
        else:
            q = int(round(raw)) if abs(raw - round(raw)) < 1e-9 else round(raw, 2)
        if m_["mode"] == "len":
            how = "; ".join(f"{lab} ({r_:.1f} ft)" for lab, r_ in m_["parts"]) if len(m_["parts"]) > 1 \
                else m_["parts"][0][0]
        elif len(m_["parts"]) > 1:
            how = " + ".join(f"{lab} {r_:.1f}" for lab, r_ in m_["parts"])
            how += f" = {raw:.1f}"
        else:
            lab, r_ = m_["parts"][0]
            how = lab if m_["mode"] in ("area", "exact", "len") else f"{lab} {r_:.1f}"
        if m_["mode"] == "tube":
            how += f", {q // 20} lengths of 20 ft"
        materials.append((name, m_["uom"], q, how))
    # installer's list: pieces and quantities, nothing about cost
    install = []
    for grp, th, who in ((groups, t, ""), (pgroups, tp, "partition ")):
        for h, g in sorted(grp.items()):
            install.append((f"Wall panel {th:g} in, {fmt(h)} long", g[0], "pcs", who + " + ".join(g[1])))
    install.append((f"Roof panel {tr:g} in, {fmt(plen)} long", sheets, "pcs",
                    f"{per_slope} per slope" if gable else "one slope"))
    for name, uom, q, how in materials:
        if name.startswith(("Wall Panel", "Roof Panel", "Fabrication", "Transport")):
            continue
        if pipe_kg_ft(name) is not None:
            how = f"{q // 20} lengths of 20 ft; " + how.rsplit(", ", 1)[0]
        if mats[name]["mode"] == "len":           # channels: one line per length, like the wall panels
            for mat, rows_, tot_ft, n_pcs in chan_sizes():
                if mat == name:
                    for x, n_, where in rows_:
                        install.append((f"{name}, {fin(x)} long", n_, "pcs", where))
                    install.append((f"{name} total", nice(tot_ft), uom, f"{n_pcs} pcs"))
            continue
        install.append((name, q, uom, how))
        if name == f"Tube {tube_p}" and purlin_pcs:   # truss to truss: the purlin pieces to cut
            for x_, n_ in sorted(purlin_pcs.items(), reverse=True):
                install.append((f"Purlin {pd:g}x{pw_:g}, {fin(x_)} long", n_, "pcs", "cut to fit between the trusses"))
            install.append((f"Purlin pieces total", nice(round(purlin_total, 2)), "ft",
                            f"{sum(purlin_pcs.values())} pcs"))
    # panel count summary for the elevation tabs
    count_box = []
    for lab_, grp in (("", groups), ("partition ", pgroups)):
        for h, g in sorted(grp.items()):
            count_box.append((f"{fmt(h)} long {lab_}({' + '.join(g[1])})", g[0]))
    layout.update(elev=elev, count_box=count_box, eave=eave, ridge=ridge, truss=truss)
    R = [r for r in R if not (r[0] == "row" and str(r[2]).split(" ")[0] in ("0", "0.0"))]   # hide zero rows
    notes = [n_ for n_ in notes if n_.startswith("WARNING")] + [n_ for n_ in notes if not n_.startswith("WARNING")]
    return dict(rows=R, notes=notes, layout=layout, info=info, csv=materials, install=install)


# ----------------------------------------------------------------------------
# One look for every drawing tab: the same title block, dimension lines, legend and colours
# ----------------------------------------------------------------------------
FONT = "Segoe UI"
F_TITLE, F_SUB, F_SUM = (FONT, 10, "bold"), (FONT, 8), (FONT, 9, "bold")
F_TXT, F_TXT_B, F_SMALL = (FONT, 8), (FONT, 8, "bold"), (FONT, 7)
C_TITLE, C_SUB, C_TXT, C_DIM = "#1f3b57", "#666666", "#333333", "#555555"
ARROW = (6, 7, 2)
PAL = dict(column="#2b8a3e", column_o="#1b6b30", truss="#d9480f", truss_fill="#f6b48f", brace_fill="#fde3cf",
           purlin="#1f6fd0", purlin_o="#0d3f80", roof="#9fb4c7", roof_o="#4a6378", wall="#555555",
           partition="#1f5fbf", floor="#f7f5ee", overhang="#999999", window="#7ec8f4", door="#7a3b00",
           panel="#dbe7f3", panel_o="#7d93ab", brick="#b4553b", note="#aa3333")
LEGEND_H = 26                                     # px kept free at the bottom for the legend


def start_drawing(cv, lay):
    """Clear the canvas; return (W, H), or None when there is nothing to draw."""
    cv.delete("all")
    W, H = cv.winfo_width(), cv.winfo_height()
    if W < 80 or H < 80:
        return None
    if lay is None:
        cv.create_text(W / 2, H / 2, text="No drawing yet: see the note below the table", fill=PAL["note"], font=F_SUM)
        return None
    return W, H


def head(cv, title, subs=(), sums=()):
    """Title block at the top left, the same on every tab. Returns the y below it."""
    if getattr(cv, "export", False):                # PDF page: leave out the on-screen hints
        title = title.replace(" (locked)", "").replace(" Change the values on the left.", "")
    cv.create_text(12, 10, anchor="nw", text=title, font=F_TITLE, fill=C_TITLE)
    y = 29
    for t_ in subs:
        if t_:
            cv.create_text(12, y, anchor="nw", text=t_, font=F_SUB, fill=C_SUB)
            y += 14
    for t_ in sums:
        cv.create_text(12, y, anchor="nw", text=t_, font=F_SUM, fill=C_TITLE)
        y += 15
    return y + 4


def legend(cv, items):
    """Legend along the bottom: (label, colour, style) with style box, line or dash."""
    H, W = cv.winfo_height(), cv.winfo_width()
    meas = tkfont.Font(root=cv, font=F_TXT)
    rows, x = 0, 12                                # a legend too wide for the drawing goes on two or more lines
    for lab, col, st in items:
        w_ = 21 + meas.measure(lab) + 18
        if x > 12 and x + w_ - 18 > W - 8:
            rows, x = rows + 1, 12
        x += w_
    y, x = H - 13 - 16 * rows, 12
    for lab, col, st in items:
        if x > 12 and x + 21 + meas.measure(lab) > W - 8:
            y, x = y + 16, 12
        if st == "box":
            cv.create_rectangle(x, y - 6, x + 14, y + 5, fill=col, outline="#777777")
        elif st == "dash":
            cv.create_line(x, y, x + 16, y, fill=col, dash=(4, 3), width=1.5)
        else:
            cv.create_line(x, y, x + 16, y, fill=col, width=3)
        cv.create_text(x + 21, y, anchor="w", text=lab, font=F_TXT, fill=C_TXT)
        x += 21 + meas.measure(lab) + 18


def dim(cv, x1, y1, x2, y2, text, bold=False, side=-1, font=None):
    """Dimension line with arrows. Text above (side -1) or below (+1) a level line;
    left (-1) or right (+1) of an upright line, turned to read upward."""
    cv.create_line(x1, y1, x2, y2, fill=C_DIM, arrow=tk.BOTH, arrowshape=ARROW)
    if not text:
        return
    f = font or (F_TXT_B if bold else F_TXT)
    if abs(x2 - x1) >= abs(y2 - y1):
        cv.create_text((x1 + x2) / 2, y1 - 2 if side < 0 else y1 + 2, anchor="s" if side < 0 else "n", text=text,
                       font=f, fill=C_TXT)
    else:
        cv.create_text(x1 + (-8 if side < 0 else 8), (y1 + y2) / 2, text=text, font=f, fill=C_TXT, angle=90)


def extline(cv, x1, y1, x2, y2):
    cv.create_line(x1, y1, x2, y2, fill="#bbbbbb", dash=(3, 2))


# ----------------------------------------------------------------------------
# Plan drawing (locked: no mouse bindings, redraws from the values only)
# ----------------------------------------------------------------------------
ARC = {("front", "start"): 0, ("front", "end"): 90,
       ("back", "start"): 270, ("back", "end"): 180,
       ("left", "start"): 0, ("left", "end"): 270,
       ("right", "start"): 90, ("right", "end"): 180}
OPP = {"front": "back", "back": "front", "left": "right", "right": "left"}   # outward swing = mirror
CLASH = "#d62728"                                    # door or window over a column
MAKE_C = {"alu": "#6f7f8f", "pvc": "#2a9d8f"}         # supplied aluminium / PVC doors and windows on the drawings
MAKE_TAG = {"alu": " Alu", "pvc": " PVC"}
MAKE_FILL = {"alu": "#dde3ea", "pvc": "#d8f0ec"}


def door_hinge(d, wall_len):
    """'start' (left) or 'end' (right). Auto: the end nearest a wall corner, so the open leaf rests
    beside that wall."""
    h = d.get("hinge", "auto")
    if h == "left":
        return "start"
    if h == "right":
        return "end"
    c = d["pos"] + d["w"] / 2
    return "start" if c <= wall_len / 2 else "end"


def _cap(cv, sc):
    """Plan views stacked on one PDF page share the smallest scale (cv.sc_cap); cv.sc_used records it."""
    cap = getattr(cv, "sc_cap", None)
    sc = min(sc, cap) if cap else sc
    cv.sc_used = sc
    return sc


SLOPE_C = "#c0392b"


def mark(cv, key, x0, y0, x1, y1):
    """Remember where a part of the drawing is (phone / laptop screens zoom the small drawing to it).
    Only the phone canvas keeps marks; the Tk canvas and the PDF ignore them."""
    m = getattr(cv, "marks", None)
    if m is not None:
        m[key] = [round(min(x0, x1), 1), round(min(y0, y1), 1), round(max(x0, x1), 1), round(max(y0, y1), 1)]


def slope_txt(lay):
    """One heading line: which way the roof falls."""
    if lay["gable"]:
        return "Gable roof: ridge along the middle, water runs off at the front and the back."
    return (f"Single slope: high side at the {lay['hi_wall']} ({fmt(lay['ridge'])}), "
            f"water runs off at the {lay['lo_wall']} ({fmt(lay['eave'])}).")


def slope_x(lay):
    """Distance along the length (ft) for the slope arrow: the middle of the widest stretch between columns
    and partitions (so it does not sit on a column line)."""
    cuts = sorted(set([0.0, lay["L"]] + list(lay["parts"]) + list(lay["bounds"]) + list(lay["trusses"])))
    opens = [o["pos"] + o["w"] / 2 for o in lay["doors"] + lay["windows"] if o["wall"] in ("front", "back")]
    best = max(zip(cuts[:-1], cuts[1:]),          # keep clear of doors and windows on the long walls, then the widest
               key=lambda ab: (round(min([abs((ab[0] + ab[1]) / 2 - c) for c in opens] or [99]), 0) >= 4,
                               ab[1] - ab[0]))
    return (best[0] + best[1]) / 2


def slope_arrows(cv, lay, X, Y, xft=None, label=True):
    """Red arrows on a plan view (front at the bottom): from the high side down to the low side."""
    S = lay["S"]
    x = X(slope_x(lay) if xft is None else xft)
    sc = abs(Y(0) - Y(1))
    if lay["gable"]:
        runs = [(S * 0.75, -1), (S * 0.25, 1)]           # back half falls to the back (up the page), front half down
    else:
        runs = [(S / 2, -1 if lay.get("hi_front") else 1)]
    for yc_ft, dirn in runs:
        yc = Y(yc_ft)
        half = max(14, min(34, S * sc * (0.18 if lay["gable"] else 0.3)))
        cv.create_line(x, yc - dirn * half, x, yc + dirn * half, arrow=tk.LAST, fill=SLOPE_C, width=2,
                       arrowshape=(12, 14, 5))
        if label:
            cv.create_text(x + 9, yc, anchor="w", text="slope", fill=SLOPE_C, font=F_TXT_B)
            if not lay["gable"]:
                cv.create_text(x, yc - dirn * (half + 4), anchor="s" if dirn > 0 else "n", text="high",
                               fill=SLOPE_C, font=F_TXT)
                cv.create_text(x, yc + dirn * (half + 4), anchor="n" if dirn > 0 else "s", text="low",
                               fill=SLOPE_C, font=F_TXT)


def wall_ch_name(lay):
    """The wall vertical channel, marked like the purlin: C channel 3 in (0.5+2+3+2+0.5) or U channel 2 in."""
    w = lay.get("vert_w", lay["tube"])
    return f"Wall U channel {w:g} in" if lay.get("vert_u") else "Wall " + pc_name(w)


def wall_channels_at_cols(cv, lay, X, Y, sc, cs):
    """Floor plan: the wall's vertical channel on each side of a column, at true scale (profile as the purlin C:
    lip 0.5 + flange 2 + web + flange 2 + lip 0.5; web against the column face, flanges along the panel faces)."""
    L, S, wtp = lay["L"], lay["S"], lay["wall_types"]
    hw = lay.get("vert_w", lay["tube"]) / 2 / 12 * sc          # half the web, px (= half the column at true scale)
    hw = max(hw, cs)
    fl, lip = max(PC_FLANGE / 12 * sc, 3), PC_LIP / 12 * sc
    th = max(PC_TH / 25.4 / 12 * sc, 1.0)                     # sheet thickness, at least 1 px
    u_ch = lay.get("vert_u")
    eps = 1e-6
    for bx, y in lay["cols"]:
        cx, cy = X(bx), Y(y)
        arms = []                                              # (along x, along y) on screen, away from the column
        if abs(y) < eps or abs(y - S) < eps:
            if wtp.get("front" if abs(y) < eps else "back", "panel") == "panel":
                if bx > eps:
                    arms.append((-1, 0))
                if bx < L - eps:
                    arms.append((1, 0))
        if abs(bx) < eps or abs(bx - L) < eps:
            if wtp.get("left" if abs(bx) < eps else "right", "panel") == "panel":
                if y < S - eps:
                    arms.append((0, -1))                       # screen y grows downward: up the drawing = toward the back
                if y > eps:
                    arms.append((0, 1))
        for ax, ay in arms:
            px_, py_ = -ay, ax                                 # across the wall
            fx, fy = cx + ax * cs, cy + ay * cs                # the column face
            P = lambda a, b: (fx + ax * a + px_ * b, fy + ay * a + py_ * b)
            strips = [(0, th, -hw, hw), (0, fl, -hw, -hw + th), (0, fl, hw - th, hw)]       # web, two flanges
            if not u_ch:
                strips += [(fl - th, fl, -hw, -hw + lip), (fl - th, fl, hw - lip, hw)]      # lips, turned in
            for a0, a1, b0, b1 in strips:
                pts = [P(a0, b0), P(a1, b0), P(a1, b1), P(a0, b1)]
                cv.create_polygon(*[c for p_ in pts for c in p_], fill=PAL["purlin"], outline="")


DETAIL_H = 62                                     # px under the floor plan for the enlarged column detail


def column_detail(cv, lay, x0, yc):
    """Enlarged plan of one column between two wall panels, with the wall channel on each side and its marking."""
    k = 5.0                                        # px per inch
    tube, w, t = lay["tube"], lay.get("vert_w", lay["tube"]), lay["t"]
    stub, fl, lip, th = 7.0, PC_FLANGE, PC_LIP, 0.3
    u_ch = lay.get("vert_u")
    cx = x0 + (stub + fl + tube / 2) * k
    for sgn in (-1, 1):                            # panel stubs
        a, b = cx + sgn * (tube / 2) * k, cx + sgn * (tube / 2 + fl + stub) * k
        cv.create_rectangle(min(a, b), yc - t / 2 * k, max(a, b), yc + t / 2 * k, fill=PAL["wall"], outline="")
    cv.create_rectangle(cx - tube / 2 * k, yc - tube / 2 * k, cx + tube / 2 * k, yc + tube / 2 * k, fill=COLUMN_C, outline="")
    for sgn in (-1, 1):
        fx = cx + sgn * tube / 2 * k
        strips = [(0, th, -w / 2, w / 2), (0, fl, -w / 2, -w / 2 + th), (0, fl, w / 2 - th, w / 2)]
        if not u_ch:
            strips += [(fl - th, fl, -w / 2, -w / 2 + lip), (fl - th, fl, w / 2 - lip, w / 2)]
        for a0, a1, b0, b1 in strips:
            xa, xb = fx + sgn * a0 * k, fx + sgn * a1 * k
            cv.create_rectangle(min(xa, xb), yc + b0 * k, max(xa, xb), yc + b1 * k, fill=PAL["purlin"], outline="")
    tx = x0 + (2 * stub + 2 * fl + tube) * k + 12
    cv.create_text(tx, yc - 7, anchor="w", text=f"Column detail (enlarged): column tube {tube:g} x {tube:g} in", font=F_TXT_B, fill=C_TXT)
    cv.create_text(tx, yc + 7, anchor="w", text=f"{wall_ch_name(lay)} each side, panel {t:g} in", font=F_TXT, fill=PAL["purlin"])


def draw_plan(cv, lay):
    sz = start_drawing(cv, lay)
    if not sz:
        return
    W, H = sz
    L, S, ov = lay["L"], lay["S"], lay["ov"]
    y_h = head(cv, "Floor plan (locked), true scale. Change the values on the left.",
               ["Seen from above. The front wall is at the bottom.", slope_txt(lay)],
               [f"{fmt(L)} long x {fmt(S)} span, {lay['n_cols']} columns, {len(lay['doors'])} door(s), "
                f"{len(lay['windows'])} window(s), {len(lay['parts'])} partition(s)"])
    top, bot, side = y_h + 62, LEGEND_H + 34 + DETAIL_H, 70
    avail_h = H - top - bot
    sc = _cap(cv, min((W - 2 * side) / (L + 2 * ov), avail_h / (S + 2 * ov)))
    x0 = (W - L * sc) / 2
    y0 = top + (avail_h - (S + 2 * ov) * sc) / 2 + ov * sc

    def X(ft):
        return x0 + ft * sc

    def Y(ft):
        return y0 + (S - ft) * sc

    th = max(lay["t"] / 12 * sc, 1.5)              # wall thickness at true scale (px)
    h = th / 2
    thp = max(lay["tp"] / 12 * sc, 1.5)            # partition thickness at true scale (px)
    cv.create_rectangle(X(-ov), Y(S + ov), X(L + ov), Y(-ov), outline=PAL["overhang"], dash=(4, 3))
    cv.create_rectangle(X(0), Y(S), X(L), Y(0), fill=PAL["floor"], outline="")
    for pos in lay["parts"]:
        cv.create_rectangle(X(pos) - thp / 2, Y(S), X(pos) + thp / 2, Y(0), fill=PAL["partition"], outline="")
    wtp = lay["wall_types"]

    def draw_wall(wall, x1, y1, x2, y2):
        kind = wtp.get(wall, "panel")
        horiz = abs(y1 - y2) < 1e-6
        if kind == "panel":
            cv.create_rectangle(min(x1, x2) - h, min(y1, y2) - h, max(x1, x2) + h, max(y1, y2) + h, fill=PAL["wall"], outline="")
            return
        if kind == "brick":
            bh = max(th * 1.8, 8) / 2
            cv.create_rectangle(min(x1, x2) - bh, min(y1, y2) - bh, max(x1, x2) + bh, max(y1, y2) + bh,
                                fill="#b4553b", outline="#7a3a28")
            if horiz:
                for xx in range(int(min(x1, x2)) + 6, int(max(x1, x2)), 12):
                    cv.create_line(xx, y1 - bh, xx, y1 + bh, fill="#e9c3b5")
            else:
                for yy in range(int(min(y1, y2)) + 6, int(max(y1, y2)), 12):
                    cv.create_line(x1 - bh, yy, x1 + bh, yy, fill="#e9c3b5")
            lab, col = "Brick wall", "#7a3a28"
        else:
            bh = 3
            cv.create_line(x1, y1, x2, y2, fill="#888", dash=(6, 4))
            lab, col = "Open", "#888"
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        if wall == "front":
            cv.create_text(mx, my + bh + 12, text=lab, font=F_TXT, fill=col)
        elif wall == "back":
            cv.create_text(mx, my - bh - 10, text=lab, font=F_TXT, fill=col)
        elif wall == "left":
            cv.create_text(mx + bh + 6, my, text=lab, font=F_TXT, fill=col, anchor="w")
        else:
            cv.create_text(mx - bh - 6, my, text=lab, font=F_TXT, fill=col, anchor="e")

    draw_wall("front", X(0), Y(0), X(L), Y(0))
    draw_wall("back", X(0), Y(S), X(L), Y(S))
    draw_wall("left", X(0), Y(0), X(0), Y(S))
    draw_wall("right", X(L), Y(0), X(L), Y(S))

    def seg(wall, a, b):               # wall segment from a to b (ft along the wall)
        if wall == "front":
            return X(a), Y(0), X(b), Y(0)
        if wall == "back":
            return X(a), Y(S), X(b), Y(S)
        if wall == "left":
            return X(0), Y(a), X(0), Y(b)
        return X(L), Y(a), X(L), Y(b)

    inward = {"front": (0, -14), "back": (0, 14), "left": (14, 0), "right": (-14, 0)}

    for i, w in enumerate(lay["windows"], 1):
        x1, y1, x2, y2 = seg(w["wall"], w["pos"], w["pos"] + w["w"])
        bad = w.get("clash")
        cv.create_line(x1, y1, x2, y2, fill=CLASH if bad else MAKE_C.get(w.get("make"), PAL["window"]), width=max(th + 3, 5))
        dx, dy = inward[w["wall"]]
        cv.create_text((x1 + x2) / 2 + dx, (y1 + y2) / 2 + dy, text=f"W{i}" + MAKE_TAG.get(w.get("make"), "") + (" over column" if bad else ""),
                       font=F_TXT_B, fill=CLASH if bad else "#1b6aa5")
        mark(cv, f"win:{i}", x1 - 6, y1 - 6, x2 + 6, y2 + 6)

    for i, d in enumerate(lay["doors"], 1):
        x1, y1, x2, y2 = seg(d["wall"], d["pos"], d["pos"] + d["w"])
        bad = d.get("clash")
        cv.create_line(x1, y1, x2, y2, fill="#ffffff", width=max(th + 2, 4))
        if bad:
            cv.create_line(x1, y1, x2, y2, fill=CLASH, width=3)
        lw = d["w"] / d["leaves"]
        wl = L if d["wall"] in ("front", "back") else S
        for k in range(d["leaves"] if d["type"] != "frame" else 0):
            hinge = door_hinge(d, wl) if d["leaves"] == 1 else ("start" if k == 0 else "end")
            a = d["pos"] + k * lw
            b = a + lw
            hx1, hy1, hx2, hy2 = seg(d["wall"], a, b)
            hx, hy = (hx1, hy1) if hinge == "start" else (hx2, hy2)
            r = lw * sc
            st = ARC[(d["wall"] if d.get("opens", "in") == "in" else OPP[d["wall"]], hinge)]
            # open leaf: from the hinge, square to the wall, on the side the door opens to
            ends = [math.radians(st), math.radians(st + 90)]
            wdir = ((hx2 - hx1), (hy2 - hy1)) if hinge == "start" else ((hx1 - hx2), (hy1 - hy2))
            # the arc end that is not along the wall is where the open leaf rests
            e0 = (math.cos(ends[0]), -math.sin(ends[0]))
            e1 = (math.cos(ends[1]), -math.sin(ends[1]))
            dot0 = e0[0] * wdir[0] + e0[1] * wdir[1]
            ox_, oy_ = e1 if dot0 > 1e-6 else e0
            col = CLASH if bad else MAKE_C.get(d.get("make"), PAL["door"])
            cv.create_line(hx, hy, hx + ox_ * r, hy + oy_ * r, fill=col, width=2)
            cv.create_arc(hx - r, hy - r, hx + r, hy + r, start=st,
                          extent=90, style=tk.ARC, outline=CLASH if bad else "#a8651a", dash=(3, 2))
        dx, dy = inward[d["wall"]]
        if d.get("opens") == "out":
            dx, dy = -dx, -dy
        cv.create_text((x1 + x2) / 2 + dx * 2.2, (y1 + y2) / 2 + dy * 2.2, text=f"D{i}" + MAKE_TAG.get(d.get("make"), "") + (" over column" if bad else ""),
                       font=F_TXT_B, fill=CLASH if bad else PAL["door"])
        r_ = (d["w"] / max(d["leaves"], 1)) * sc if d["type"] != "frame" else 6
        sx, sy = (-dx, -dy) if d.get("opens") != "out" else (dx, dy)      # the side the leaves swing to
        mark(cv, f"door:{i}", min(x1, x2, x1 - sx / 14 * r_) - 6, min(y1, y2, y1 - sy / 14 * r_) - 6,
             max(x1, x2, x2 - sx / 14 * r_) + 6, max(y1, y2, y2 - sy / 14 * r_) + 6)

    cs = max(lay["tube"] / 12 * sc, 4) / 2         # column tube at true scale (px), at least 4 px wide
    for bx, y in lay["cols"]:
        cv.create_rectangle(X(bx) - cs, Y(y) - cs, X(bx) + cs, Y(y) + cs, fill=COLUMN_C, outline="")
    wall_channels_at_cols(cv, lay, X, Y, sc, cs)
    column_detail(cv, lay, 14, H - bot + 42)

    dims_plan(cv, lay, X, Y)
    slope_arrows(cv, lay, X, Y)
    mark(cv, "wall:front", X(0), Y(0) - 10, X(L), Y(0) + 10)
    mark(cv, "wall:back", X(0), Y(S) - 10, X(L), Y(S) + 10)
    mark(cv, "wall:left", X(0) - 10, Y(S), X(0) + 10, Y(0))
    mark(cv, "wall:right", X(L) - 10, Y(S), X(L) + 10, Y(0))
    mark(cv, "room", X(-ov), Y(S + ov), X(L + ov), Y(-ov))
    for i, pos in enumerate(lay["parts"], 1):
        mark(cv, f"part:{i}", X(pos) - 8, Y(S), X(pos) + 8, Y(0))
    for i, pos in enumerate(lay["parts"], 1):
        cv.create_text(X(pos), Y(-ov) + 14, text=f"P{i} @ {fmt(pos)}", font=F_TXT, fill=PAL["partition"])
    items = [("Panel wall", PAL["wall"], "box"), ("Slope (water runs this way)", SLOPE_C, "line")]
    kinds = set(lay["wall_types"].get(k, "panel") for k in ("front", "back", "left", "right"))
    if "brick" in kinds:
        items.append(("Brick wall", PAL["brick"], "box"))
    if "open" in kinds:
        items.append(("Open side", "#888888", "dash"))
    if lay["parts"]:
        items.append(("Partition", PAL["partition"], "box"))
    items += [("Column", PAL["column"], "box"), (wall_ch_name(lay) + " at columns", PAL["purlin"], "line"),
              ("Door", PAL["door"], "line"), ("Window", PAL["window"], "box"), ("Roof overhang", PAL["overhang"], "dash")]
    legend(cv, items)


def dims_plan(cv, lay, X, Y):
    """Bay dimensions, the length above the top wall and the span on the left (plan and roof framing)."""
    L, S = lay["L"], lay["S"]
    for i, b in enumerate(lay["bays"]):
        dim(cv, X(lay["bounds"][i]), Y(S + lay["ov"]) - 18, X(lay["bounds"][i + 1]), Y(S + lay["ov"]) - 18, fmt(b))
    dim(cv, X(0), Y(S + lay["ov"]) - 44, X(L), Y(S + lay["ov"]) - 44, f"Length {fmt(L)}", bold=True)
    xs = X(-lay["ov"]) - 22
    dim(cv, xs, Y(S), xs, Y(0), f"Span {fmt(S)}", bold=True)


TRUSS_C, PURLIN_C, COLUMN_C = PAL["truss"], PAL["purlin"], PAL["column"]


def draw_roof(cv, lay):
    """Roof framing plan: trusses across the span, purlins along the length, columns marked."""
    sz = start_drawing(cv, lay)
    if not sz:
        return
    W, H = sz
    L, S, ov = lay["L"], lay["S"], lay["ov"]
    PL, PS = L + 2 * ov, S + 2 * ov                # projected: the roof seen from above, overhang on all four sides
    y_h = head(cv, "Roof framing (locked), true scale, seen from above.",
               ["The front wall is at the bottom." + ("  Purlins drawn truss to truss." if lay["t2t"] else ""),
                f"Projected roof {fmt(PL)} x {fmt(PS)} = {PL * PS:,.2f}".rstrip("0").rstrip(".") +
                f" sq ft (overhang {fmt(ov)} on all four sides; floor {L * S:,.2f}".rstrip("0").rstrip(".") + " sq ft).",
                slope_txt(lay)],
               [f"{lay['n_truss']} trusses {lay['truss_lbl']}, {lay['n_purlins']} purlins {lay['purlin_lbl']}, "
                f"{lay['n_cols']} columns"])
    top, bot, side = y_h + 62, LEGEND_H + 46, 76
    avail_h = H - top - bot
    sc = _cap(cv, min((W - 2 * side) / (L + 2 * ov), avail_h / (S + 2 * ov)))
    x0 = (W - L * sc) / 2
    y0 = top + (avail_h - (S + 2 * ov) * sc) / 2 + ov * sc

    def X(ft):
        return x0 + ft * sc

    def Y(ft):
        return y0 + (S - ft) * sc

    cv.create_rectangle(X(-ov), Y(S + ov), X(L + ov), Y(-ov), outline=PAL["overhang"], dash=(4, 3))
    cv.create_rectangle(X(0), Y(S), X(L), Y(0), outline="#aaaaaa", width=1)
    for pos in lay["parts"]:
        cv.create_line(X(pos), Y(0), X(pos), Y(S), fill="#bbb", dash=(2, 3))

    tr, tb = lay["trusses"], lay["tube"] / 12
    for x in tr:                                   # trusses across the span
        cv.create_line(X(x), Y(tb), X(x), Y(S - tb), fill=TRUSS_C, width=3)
    for y, kind_ in lay["purlin_lines"]:           # purlins along the length, on top of the trusses
        if kind_ == "colline":                     # open side: on the column line, column to column
            for a, b in zip(lay["bounds"][:-1], lay["bounds"][1:]):
                cv.create_line(X(a) + 3, Y(y), X(b) - 3, Y(y), fill=PURLIN_C, width=2)
        elif lay["t2t"]:
            for a, b in zip(tr[:-1], tr[1:]):
                cv.create_line(X(a) + 2, Y(y), X(b) - 2, Y(y), fill=PURLIN_C, width=2)
        else:
            cv.create_line(X(0.25), Y(y), X(L - 0.25), Y(y), fill=PURLIN_C, width=2)
    cs = max(lay["tube"] / 12 * sc, 5) / 2
    for bx, y in lay["cols"]:                      # columns
        cv.create_rectangle(X(bx) - cs, Y(y) - cs, X(bx) + cs, Y(y) + cs, fill=COLUMN_C, outline="")

    dims_plan(cv, lay, X, Y)
    yb, xr = Y(-ov) + 22, X(L + ov) + 24           # projected size: below and right of the dashed outline
    extline(cv, X(-ov), Y(-ov), X(-ov), yb + 4)
    extline(cv, X(L + ov), Y(-ov), X(L + ov), yb + 4)
    dim(cv, X(-ov), yb, X(L + ov), yb, f"Projected {fmt(PL)}", bold=True, side=1)
    extline(cv, X(L + ov), Y(S + ov), xr + 4, Y(S + ov))
    extline(cv, X(L + ov), Y(-ov), xr + 4, Y(-ov))
    dim(cv, xr, Y(S + ov), xr, Y(-ov), f"Projected {fmt(PS)}", bold=True, side=1)

    slope_arrows(cv, lay, X, Y)
    legend(cv, [(f"Truss ({lay['n_truss']})", TRUSS_C, "line"), (f"Purlin ({lay['n_purlins']})", PURLIN_C, "line"),
                (f"Column ({lay['n_cols']})", COLUMN_C, "box"), ("Roof overhang", PAL["overhang"], "dash"),
                ("Slope (water runs this way)", SLOPE_C, "line")])


def draw_roofpanels(cv, lay):
    """Roof sheets seen from above: sheet strips, slope arrows, totals."""
    sz = start_drawing(cv, lay)
    if not sz:
        return
    W, H = sz
    L, S, ov = lay["L"], lay["S"], lay["ov"]
    gable = lay["gable"]
    ci = lay["cut_i"]
    per = f" ({lay['per_slope']} per slope)" if gable else ""
    if ci is not None:
        where = "placed in the middle, resting on the purlins" if lay["moved"] else "at the end"
        cut_txt = f"Cut sheets: {lay['slopes']} ({lay['rem_in']:.0f} in wide), {where}."
    else:
        cut_txt = "All sheets are full width."
    y_h = head(cv, "Roof panels (locked), true scale, seen from above.", ["The front wall is at the bottom. " + cut_txt, slope_txt(lay)],
               [f"{lay['sheets']} roof sheets, {fmt(lay['plen'])} long each{per}"])
    top, bot, side = y_h + 14, LEGEND_H + 34, 90
    avail_h = H - top - bot
    sc = _cap(cv, min((W - 2 * side) / (L + 2 * ov), avail_h / (S + 2 * ov)))
    x0 = (W - L * sc) / 2
    y0 = top + (avail_h - (S + 2 * ov) * sc) / 2 + ov * sc

    def X(ft):
        return x0 + ft * sc

    def Y(ft):
        return y0 + (S - ft) * sc

    bands = ([(-ov, S / 2, "#e8f1fb", "down"), (S / 2, S + ov, "#eef7ea", "up")] if gable
             else [(-ov, S + ov, "#e8f1fb", "up" if lay.get("hi_front") else "down")])
    tot = L + 2 * ov
    for ya, yb, col, dirn in bands:
        xa = -ov
        for i, w in enumerate(lay["sheet_w"]):
            cut = (i == ci)
            cv.create_rectangle(X(xa), Y(yb), X(xa + w), Y(ya), fill="#fde0b0" if cut else col, outline="#2d6cb5")
            xa += w
        xm, yc = X(-ov + tot * 0.25), (Y(ya) + Y(yb)) / 2
        d = 26 if dirn == "down" else -26
        cv.create_line(xm, yc - d, xm, yc + d, arrow=tk.LAST, fill="#c0392b", width=2, arrowshape=(12, 14, 5))
        cv.create_text(xm + 10, yc, anchor="w", text="slope", fill="#c0392b", font=F_TXT_B)
    if gable:
        cv.create_line(X(-ov), Y(S / 2), X(L + ov), Y(S / 2), fill="#111", width=3)
        cv.create_text(X(L + ov) + 6, Y(S / 2), anchor="w", text="Ridge", font=F_TXT)
    cv.create_rectangle(X(0), Y(S), X(L), Y(0), outline=PAL["wall"], dash=(4, 3))
    if ci is not None:                              # label the cut sheet under the roof
        xc = X(-ov + sum(lay["sheet_w"][:ci]) + lay["sheet_w"][ci] / 2)
        cv.create_line(xc, Y(-ov), xc, Y(-ov) + 12, fill="#a35a00")
        cv.create_text(xc, Y(-ov) + 22, text=f'cut {lay["rem_in"]:.0f}"', font=F_TXT_B, fill="#a35a00")
    xd = X(-ov) - 22
    dim(cv, xd, Y(S + ov), xd, Y(-ov), f"{fmt(lay['plen'] * lay['slopes'])} roof covered", bold=True)
    items = [("Roof sheet", "#e8f1fb", "box")]
    if gable:
        items.append(("Roof sheet, back slope", "#eef7ea", "box"))
    if ci is not None:
        items.append(("Cut sheet", "#fde0b0", "box"))
    if gable:
        items.append(("Ridge", "#111111", "line"))
    items += [("Slope (water runs this way)", "#c0392b", "line"), ("Wall line", PAL["wall"], "dash")]
    legend(cv, items)


# ----------------------------------------------------------------------------
# Elevations: Long walls tab (front, back) and End walls tab (left, partitions, right)
# ----------------------------------------------------------------------------
EL = dict(panel=PAL["panel"], panel2="#c9dcef", split="#cde8c4", cut="#ffcf8a", carried="#e6d5f5", store="#e6d5f5",
          ch="#d9822b", ch_o="#8a4f12", frame="#5b3a8c", leaf="#f4ecdc", win="#eaf6ff", col=PAL["column"],
          brick="#e3b9a9", brick_l="#b4553b", roof=PAL["roof"], roof_e="#7f97ab", roof_o=PAL["roof_o"], soffit="#c9d6e2")


def _elev_one(cv, e, ox, base, sc, small):
    """Draw one elevation. ox = left edge (px), base = floor line (px), sc = px per inch.
    e["mirror"]: drawn flipped left to right, so the wall is seen from outside (back wall, left end wall, partition)."""
    n0 = len(cv.find_all())
    W_, top, br = e["width"], e["top"], e["breaks"]
    X = lambda x: ox + x * sc
    Y = lambda h: base - h * sc
    f_t = F_TXT
    f_b = F_TXT_B
    chp = max(CH_IN * sc, 1.5)                        # 50 mm strip, at least 1.5 px

    def outline(a, b, down=0.0):                     # points along the top from a to b
        xs = [a] + [x for x in br if a < x < b] + [b]
        return [(X(x), Y(top(x) - down)) for x in xs]

    def piece(a, b, fill, outl="#7d93ab"):
        pts = [(X(a), Y(0)), (X(b), Y(0))] + list(reversed(outline(a, b)))
        cv.create_polygon(*[c for pt in pts for c in pt], fill=fill, outline=outl)

    lines = e["lines"]
    cols = col_spans(W_, lines)
    kind = e["kind"]
    if kind == "brick":
        piece(0, W_, EL["brick"], EL["brick_l"])
        hmax = max(top(0), top(W_), top(W_ / 2))
        for k in range(1, int(hmax / 8)):
            cv.create_line(X(0), Y(k * 8), X(W_), Y(k * 8), fill="#f3d9cf")
        cv.create_text(X(W_ / 2), Y(hmax / 2), text="Existing brick wall", fill="#7a3a28", font=f_b)
    elif kind == "open":
        pts = [(X(0), Y(0)), (X(W_), Y(0))] + list(reversed(outline(0, W_)))
        cv.create_polygon(*[c for pt in pts for c in pt], fill="", outline="#999", dash=(5, 4))
        cv.create_text(X(W_ / 2), Y(top(W_ / 2) / 2), text="Open (no wall)", fill="#888", font=f_b)
    else:
        lay = e["lay"]
        shade = 0
        for pc in lay["pieces"]:
            split = len(pc["parts"]) > 1
            for a, b in pc["parts"]:
                if pc["kind"] == "cut":
                    fill = EL["cut"]
                elif pc["kind"] in ("carried", "store"):
                    fill = EL["carried"]
                elif split:
                    fill = EL["split"]
                else:
                    fill = EL["panel"] if shade % 2 == 0 else EL["panel2"]
                piece(a, b, fill)
            shade += 1
        # channels: bottom U and top U (following the slope) per bay, vertical channel at each bay side
        for i in range(len(cols) - 1):
            a, b = cols[i][1], cols[i + 1][0]
            cv.create_rectangle(X(a), Y(0), X(b), Y(0) - chp, fill=EL["ch"], outline=EL["ch_o"])
            up = outline(a, b)
            dn = [(x, y + chp) for x, y in reversed(up)]
            cv.create_polygon(*[c for pt in up + dn for c in pt], fill=EL["ch"], outline=EL["ch_o"])
            for xx in (a, b - CH_IN):
                hh = min(top(xx), top(xx + CH_IN))
                cv.create_rectangle(X(xx), Y(0), X(xx) + chp, Y(hh), fill=EL["ch"], outline=EL["ch_o"])
        # doors: bent frame on 3 sides outside the opening; leaves with U channel on 4 sides
        for i, d in enumerate(e["doors"], 1):
            x0, w, h = d["x"], d["wi"], d["hi"]
            if d["type"] == "panel":
                lw = w / d["leaves"]
                for k in range(d["leaves"]):
                    a = x0 + k * lw
                    cv.create_rectangle(X(a), Y(0), X(a + lw), Y(h), fill=EL["leaf"], outline=EL["ch_o"], width=chp)
            elif d.get("make"):                     # aluminium / PVC door: leaves drawn in its colour
                lw = w / d["leaves"]
                for k in range(d["leaves"]):
                    a = x0 + k * lw
                    cv.create_rectangle(X(a), Y(0), X(a + lw), Y(h), fill=MAKE_FILL[d["make"]], outline=MAKE_C[d["make"]], width=max(chp, 2))
            else:
                cv.create_rectangle(X(x0), Y(0), X(x0 + w), Y(h), fill="white", outline="")
            fr = CLASH if d.get("clash") else EL["frame"]
            fw = max(chp, 3) if d.get("clash") else chp
            cv.create_rectangle(X(x0) - fw, Y(0), X(x0), Y(h) - fw, fill=fr, outline="")
            cv.create_rectangle(X(x0 + w), Y(0), X(x0 + w) + fw, Y(h) - fw, fill=fr, outline="")
            cv.create_rectangle(X(x0) - fw, Y(h) - fw, X(x0 + w) + fw, Y(h), fill=fr, outline="")
            dl = f"D{d.get('n', i)}{MAKE_TAG.get(d.get('make'), '')}" + (f"\n{fmt(d['w'])} x {fmt(d['h'])}" if w * sc >= 45 else "")
            if d.get("clash"):
                dl += "\nover column"
            cv.create_text(X(x0 + w / 2), Y(h * 0.5), text=dl, font=f_t, justify="center",
                           fill=CLASH if d.get("clash") else C_TXT)
        # windows: channel on 4 sides, sill height from the floor
        for i, w in enumerate(e["windows"], 1):
            x0, wi, hi, si = w["x"], w["wi"], w["hi"], w["si"]
            bad = w.get("clash")
            cv.create_rectangle(X(x0), Y(si), X(x0 + wi), Y(si + hi), fill=MAKE_FILL.get(w.get("make"), EL["win"]),
                                outline=CLASH if bad else EL["frame"], width=max(chp, 3) if bad else chp)
            wl = f"W{w.get('n', i)}{MAKE_TAG.get(w.get('make'), '')}" + (f"  {fmt(w['w'])} x {fmt(w['h'])}" if wi * sc >= 70 else "")
            if bad:
                wl += "\nover column"
            cv.create_text(X(x0 + wi / 2), Y(si + hi / 2), text=wl, font=f_t, justify="center",
                           fill=CLASH if bad else C_TXT)
            xs_ = X(x0 + wi) + 8
            dim(cv, xs_, Y(0), xs_, Y(si), f"sill {fmt(w['sill'])}", side=1, font=F_SMALL)
        # panel labels near the top
        for pc in lay["pieces"]:
            for j, (a, b) in enumerate(pc["parts"]):
                wpx = (b - a) * sc
                if wpx < 14:
                    continue
                lab = pc["lab"] + ("ab"[j] if len(pc["parts"]) > 1 and j < 2 else "")
                yy = Y(min(top(a), top(b))) + chp + 10
                cv.create_text(X((a + b) / 2), yy, text=lab, font=f_b, fill="#34495e")
                if wpx >= 26:
                    cv.create_text(X((a + b) / 2), yy + 13, text=f'{b - a:.4g}"', font=F_SMALL, fill=C_DIM)
                if pc["kind"] == "carried" and wpx >= 40:
                    cv.create_text(X((a + b) / 2), yy + 25, text="offcut", font=F_SMALL, fill="#6a3d9a")
                if pc["kind"] == "store" and wpx >= 30:
                    cv.create_text(X((a + b) / 2), yy + 25, text="store", font=F_SMALL, fill="#6a3d9a")
                if pc["kind"] == "cut" and wpx >= 40:
                    cv.create_text(X((a + b) / 2), yy + 25, text="cut", font=F_SMALL, fill="#a35a00")
    # columns (all wall kinds; a partition off the column line has no columns of its own)
    if not (e["key"] == "partition" and not e.get("on_col", True)):
        for i, (a, b) in enumerate(cols):
            if e["key"] == "partition" and 0 < i < len(cols) - 1 and not e.get("on_col"):
                continue
            hh = min(top(a), top(b))
            cv.create_rectangle(X(a), Y(0), max(X(b), X(a) + 2), Y(hh), fill=EL["col"], outline=PAL["column_o"])
    # roof panel (true size): long walls see the eave edge and the slope; end walls see it cut across
    rf = e.get("roof")
    if rf and rf["kind"] == "long":
        x0r, x1r, ed, tv = rf["x0"], rf["x1"], rf["edge"], rf["tr"]
        if rf["soffit"] < ed - 0.01:                 # high side: the underside of the overhang shows
            cv.create_rectangle(X(x0r), Y(ed), X(x1r), Y(rf["soffit"]), fill=EL["soffit"], outline=EL["roof_o"])
        if rf["top"] > ed + tv + 0.01:               # the roof surface rising away to the ridge / high side
            cv.create_rectangle(X(x0r), Y(rf["top"]), X(x1r), Y(ed + tv), fill=EL["roof"], outline=EL["roof_o"])
        cv.create_rectangle(X(x0r), Y(ed + tv), X(x1r), Y(ed), fill=EL["roof_e"], outline=EL["roof_o"])
        for xj in rf["joints"]:                       # roof sheet joints
            cv.create_line(X(xj), Y(rf["top"]), X(xj), Y(ed), fill=EL["roof_o"])
    elif rf:
        bot = [(X(x), Y(h)) for x, h in rf["pts"]]
        tp_ = [(X(x), Y(h + rf["tr"])) for x, h in reversed(rf["pts"])]
        cv.create_polygon(*[c for pt in bot + tp_ for c in pt], fill=EL["roof_e"], outline=EL["roof_o"])
    # dimensions
    yb = base + 16
    for i in range(len(lines) - 1):
        a, b = lines[i], lines[i + 1]
        dim(cv, X(a), yb, X(b), yb, fmt((b - a) / 12))
    if len(lines) > 2:
        dim(cv, X(0), yb + 18, X(W_), yb + 18, f"{fmt(W_ / 12)} overall", bold=True)
    xh = X(W_) + 10
    hr = top(W_)
    dim(cv, xh, base, xh, Y(hr), fmt(hr / 12), side=1)
    if e["gable_end"] and br:
        cv.create_text(X(br[0]), Y(top(br[0]) + (rf["tr"] if rf else 0)) - 9, text=f"ridge {fmt(top(br[0]) / 12)}", font=F_TXT, fill=C_TXT)
    if rf and rf["ov"] > 0:                          # overhang beyond the wall, at the left end
        xo = rf["x0"] if rf["kind"] == "long" else rf["pts"][0][0]
        yo = Y((rf["edge"] + rf["tr"]) if rf["kind"] == "long" else (rf["pts"][0][1] + rf["tr"])) - 8
        dim(cv, X(xo), yo, X(0), yo, fmt(rf["ov"] / 12), font=F_SMALL)
    cx2 = 2 * ox + W_ * sc
    fx = (lambda px: cx2 - px) if e.get("mirror") else (lambda px: px)
    for kk, lst in (("door", e["doors"]), ("win", e["windows"])):
        for o in lst:
            y_lo = Y(o.get("si", 0))
            mark(cv, f"{kk}:{o['n']}", fx(X(o["x"])), Y(o.get("si", 0) + o["hi"]), fx(X(o["x"] + o["wi"])), y_lo)
    if e.get("mirror"):                              # flip everything drawn so far; title and note stay as they are
        for i_ in cv.find_all()[n0:]:
            c_ = cv.coords(i_)
            cv.coords(i_, *[cx2 - v if k % 2 == 0 else v for k, v in enumerate(c_)])
    # title and the panel note
    hmax = max(top(0), top(W_), *(top(x) for x in br), rf["top"] if rf else 0)
    cv.create_text(ox, Y(hmax) - (30 if br else 22), anchor="w", text=e["name"], font=F_SUM, fill=C_TITLE)
    mark(cv, ("part:" + e["tag"][1:]) if e["key"] == "partition" else ("wall:" + e["key"]),
         ox - 6, Y(hmax) - 40, X(W_) + 40, base + 44)
    if kind == "panel":
        lay = e["lay"]
        nfrom = sum(1 for pc in lay["pieces"] if pc["kind"] == "carried")
        txt = f"{lay['count']} panels ({lay['rule']:.2f} by 45\")"
        if nfrom:
            txt += f", starts with the offcut from {lay['pieces'][0]['lab']}"
        if lay["cut"] is not None and lay.get("src"):
            sr = lay["src"]
            txt += (f", last {lay['cut']:.3g}\" piece from the stored offcut {sr['tag']} ({sr['w']:.3g}\"), "
                    f"no new panel")
        elif lay["cut"] is not None:
            txt += f", last cut to {lay['cut']:.3g}\" from a new panel"
        elif lay["stretch"] > 1e-6:
            txt += f", last {lay['stretch']:.3g}\" left in the U channels (a little hollow)"
        if lay["carry_out"]:
            txt += f", offcut {lay['carry_out']['w']:.3g}\" " + ("left over" if lay.get("last") else "goes on to the next wall")
        for o in lay.get("stored", []):
            txt += f", offcut {o['w']:.3g}\" ({o['tag']}) to the store"
        for o in lay.get("dropped", []):
            txt += f", {o['w']:.3g}\" left from {o['tag']} too thin, dropped"
        cv.create_text(ox, yb + (30 if len(lines) > 2 else 12), anchor="nw", text=txt, font=F_TXT, fill=C_TXT,
                       width=max(W_ * sc, 140))


def draw_elev(cv, lay, which):
    sz = start_drawing(cv, lay)
    if not sz:
        return
    W, H = sz
    els = lay["elev"]
    if which == "long":
        show = [e for e in els if e["key"] in ("front", "back")]
        title = "Long walls (locked), true scale, each seen from outside."
    else:
        show = ([e for e in els if e["key"] == "left"] + [e for e in els if e["key"] == "partition"]
                + [e for e in els if e["key"] == "right"])
        title = "End walls and partitions (locked), true scale, each seen from outside; partitions seen from the left end."
    top_y = head(cv, title, ["Panels 45 in, channels and frames 50 mm, drawn to scale."],
                 [f"Wall panels {lab}:  {n} pcs" for lab, n in lay["count_box"]])
    legend(cv, [("Panel 45\"", EL["panel"], "box"), ("Split at a column", EL["split"], "box"), ("Cut piece", EL["cut"], "box"),
                ("Offcut reused (\"store\" = from the offcut store)", EL["carried"], "box"), ("Channel 50 mm", EL["ch"], "box"),
                ("Door/window frame 50 mm", EL["frame"], "box"), ("Column", EL["col"], "box"),
                (f"Roof panel {lay['tr']:g}\"", EL["roof_e"], "box")])
    if not show:
        cv.create_text(W / 2, H / 2, text="Nothing to show on this tab.", fill="#888")
        return
    hmax_ft = max([max(lay["ridge"], lay["eave"]) * 12] + [e["roof"]["top"] for e in show if e.get("roof")])
    n = len(show)
    ovx = max([e["roof"]["ov"] for e in show if e.get("roof")] + [0])      # roof overhang past each end of the wall
    wid = show[0]["width"] + 2 * ovx
    avail_h = H - top_y - LEGEND_H                 # less the legend
    per_v = 95                                     # px per drawing for title, dimensions and note
    gap = 70
    sc_row = min((W - 48 - gap * n) / (n * wid), (avail_h - per_v) / hmax_ft)          # side by side
    sc_col = min((W - 90) / wid, (avail_h - per_v * n) / (n * hmax_ft))                # stacked
    if which == "end" and H > W * 1.1 and n > 1:      # upright page: two walls per row
        nr = (n + 1) // 2
        sc = min((W - 48 - gap * 2) / (2 * wid), (avail_h - per_v * nr) / (nr * hmax_ft))
        slot = avail_h / nr
        for i, e in enumerate(show):
            base = top_y + slot * (i // 2) + 38 + hmax_ft * sc
            _elev_one(cv, e, 38 + ovx * sc + (i % 2) * (wid * sc + gap), base, sc, sc < 1.2)
    elif which == "long" and sc_col >= sc_row:
        slot = avail_h / n
        for i, e in enumerate(show):
            base = top_y + slot * i + 38 + hmax_ft * sc_col
            _elev_one(cv, e, 30 + ovx * sc_col, base, sc_col, False)
    else:
        base = top_y + 38 + hmax_ft * sc_row
        for i, e in enumerate(show):
            _elev_one(cv, e, 38 + ovx * sc_row + i * (wid * sc_row + gap), base, sc_row, n > 3 or sc_row < 1.2)   # room for the height label


# ----------------------------------------------------------------------------
# Cross section tab: section through a column line, joint details, the truss and its cut list
# ----------------------------------------------------------------------------
def _truss_members(cv, g, T, clip=None, marks=False):
    """Draw the truss pieces with the transform T (truss inches -> px), clipped to a box if given."""
    for size in ("main", "brace"):
        for mk, nm, sz_, poly, u in g["members"]:
            if sz_ != size:
                continue
            pts = _clip_box(poly, clip) if clip else poly
            if len(pts) < 3:
                continue
            cv.create_polygon(*[c for p_ in pts for c in T(*p_)], fill=PAL["truss_fill" if size == "main" else "brace_fill"],
                              outline=PAL["truss"])
    if marks:
        for mk, nm, sz_, poly, u in g["members"]:
            cx = sum(p_[0] for p_ in poly) / len(poly)
            cy = sum(p_[1] for p_ in poly) / len(poly)
            if mk in ("BC", "BT", "T", "R", "B"):            # long tubes: mark part way along, inside the tube
                cx = min(p_[0] for p_ in poly) + (max(p_[0] for p_ in poly) - min(p_[0] for p_ in poly)) * (
                    0.12 if mk == "BC" else 0.3 if mk == "BT" else 0.55)
                ys_ = []
                for i in range(len(poly)):
                    (xa, ya), (xb, yb) = poly[i], poly[(i + 1) % len(poly)]
                    if (xa - cx) * (xb - cx) <= 0 and xa != xb:
                        ys_.append(ya + (yb - ya) * (cx - xa) / (xb - xa))
                if ys_:
                    cy = (min(ys_) + max(ys_)) / 2
            x, y = T(cx, cy)
            cv.create_text(x, y, text=mk, font=F_TXT_B, fill="#6b2a00")


def _top_at(g, x):
    """Top of the truss (truss inches) at x."""
    if g["kind"] in ("gable", "tri"):
        return g["yt"](x)
    t_ = math.tan(g["ang"])
    return t_ * x + (g["dv"] if g["kind"] == "beam" else g["depth"])


def _zoom(cv, box, reg, title):
    """Enlarged view: box (px) on the canvas, reg = (x0, x1, y0, y1) truss inches. Returns the transform and clip."""
    bx0, by0, bx1, by1 = box
    x0, x1, y0, y1 = reg
    s = min((bx1 - bx0 - 150) / (x1 - x0), (by1 - by0 - 112) / (y1 - y0))
    ox = bx0 + 80 + ((bx1 - bx0 - 150) - (x1 - x0) * s) / 2
    oy = by0 + 14 + ((by1 - by0 - 112) - (y1 - y0) * s) / 2
    Z = lambda x, y: (ox + (x - x0) * s, oy + (y1 - y) * s)
    cv.create_rectangle(bx0, by0, bx1, by1, outline="#cccccc")
    cv.create_text(bx0, by0 - 4, anchor="sw", text=title, font=F_SUM, fill=C_TITLE)
    return Z, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], s


def draw_section(cv, lay):
    sz = start_drawing(cv, lay)
    if not sz:
        return
    W, H = sz
    g = lay["truss"]
    gable, kind = g["gable"], g["kind"]
    S, ov, eave = lay["S"] * 12, lay["ov"] * 12, lay["eave"] * 12
    rise, ang, deg, col, pd, w = g["rise"], g["ang"], g["angle"], g["col"], g["pd"], g["w"]
    ta = math.tan(ang)
    pw = g.get("pw", 1.5)
    pdv = pd / math.cos(ang)                       # purlin turned to the slope: its depth measured plumb
    t2t = bool(lay.get("t2t"))
    drop = 0.0 if t2t else pdv                     # truss top below the column top (purlins on top of the truss)
    p_st = dict(fill="", outline=PAL["purlin"], width=1.5, dash=(3, 2)) if t2t else \
        dict(fill=PAL["purlin"], outline=PAL["purlin_o"])     # truss to truss: purlin beside the truss, dashed

    pcw = lay.get("purlin_c")

    def purlins(x, y, up=True):                    # the purlin sitting square on the slope at (x, y): a list of polygons
        u = (math.cos(ang), math.sin(ang) * (1 if up else -1))
        n = (-u[1], u[0])
        P = lambda s_, n_: (x + s_ * u[0] + n_ * n[0], y + s_ * u[1] + n_ * n[1])
        h = pw / 2
        if not pcw:                                # tube
            return [[P(-h, 0), P(h, 0), P(h, pd), P(-h, pd)]]
        th = max(PC_TH / 25.4, 0.1)
        k = 1 if up else -1                        # C channel: web on the low side, open side facing up the slope
        rect = lambda s0, s1, n0, n1: [P(k * s0, n0), P(k * s1, n0), P(k * s1, n1), P(k * s0, n1)]
        return [rect(-h, -h + th, 0, pd), rect(-h, h, 0, th), rect(-h, h, pd - th, pd),
                rect(h - th, h, 0, PC_LIP), rect(h - th, h, pd - PC_LIP, pd)]
    if gable:
        R = lambda x: eave + rise * (1 - abs(x - S / 2) / (S / 2))
    else:
        R = lambda x: eave + rise * x / S
    rows = g["cut_rows"]
    size_name = {"main": g["tube_t"], "brace": g["brace_t"]}
    if kind == "gable":
        what = (f"Gable truss in {g['tube_t']}" + (f", verticals {fmt(g['sp'] / 12)} apart and diagonal braces "
                                                   f"{g['brace_t']}" if g["big"] else ": bottom tube, two top tubes, centre post"))
    elif kind == "beam":
        what = f"Single slope: one {g['tube_t']} tube from the low column to the high column"
    elif kind == "tri":
        what = (f"Single slope triangle truss in {g['tube_t']}" + (f", verticals {fmt(g['sp'] / 12)} apart, zig-zag braces"
                                                                   if g["big"] else ": bottom tube, top tube, high post"))
    else:
        what = (f"Single slope: two {g['tube_t']} tubes, {fin(g['depth'])} high, verticals {fmt(g['sp'] / 12)} apart, "
                f"zig-zag braces")
    per = f"{g['each']:.1f} ft of {g['tube_t']}" + (f" + {g['brace_each']:.1f} ft of {g['brace_t']}" if g["brace_each"] else "")
    y_h = head(cv, "Cross section and truss (locked), true scale.",
               ["Section through a column line, " + ("seen from the right end: the back of the room on the left (the low side)."
                if lay.get("hi_front") else "the front of the room on the left.") + " Truss drawn for one column line."],
               [f"{what}.  {g['n']} trusses, each {per}."])
    legend(cv, [("Column", PAL["column"], "box"), (f"Truss tube {g['tube_t']}", PAL["truss_fill"], "box")]
           + ([(f"Brace {g['brace_t']}", PAL["brace_fill"], "box")] if g["brace_each"] else [])
           + [("Purlin", PAL["purlin"], "box"), ("Roof sheet", PAL["roof"], "box"), ("Wall panel", PAL["panel"], "box")])
    tab_h = CUT_ROW * (len(rows) + 2) + 26
    avail = H - y_h - LEGEND_H - tab_h
    tall = H > W * 1.1                            # upright page
    if tall:
        sec_h, jt_h, tr_h = avail * 0.38, avail * 0.32, avail * 0.30
        top_h = sec_h + jt_h
    else:
        top_h, tr_h = avail * 0.55, avail * 0.45
        sec_h = top_h
    top0 = _top_at(g, 0)
    gmax = max(p_[1] for m_ in g["members"] for p_ in m_[3])

    # ---- 1. section
    sx1 = W if tall else W * 0.38
    sc = min((sx1 - 110) / (S + 2 * ov), (sec_h - 70) / (eave + rise + 12))
    base = y_h + sec_h - (44 if tall else 30)
    sx0 = 12 + 60 + ((sx1 - 110) - (S + 2 * ov) * sc) / 2
    X = lambda x: sx0 + (x + ov) * sc
    Y = lambda h_: base - h_ * sc
    cv.create_text(12, y_h + 16, anchor="sw", text="Section", font=F_SUM, fill=C_TITLE)
    cv.create_line(X(-ov) - 10, Y(0), X(S + ov) + 10, Y(0), fill=PAL["wall"], width=2)
    for k in range(int((S + 2 * ov) * sc / 8) + 3):
        xx = X(-ov) - 10 + k * 8
        cv.create_line(xx, Y(0), xx - 6, Y(0) + 6, fill="#aaaaaa")
    t_in, wt = lay["t"], lay["wall_types"]
    rest_ = lay.get("rest") or {}
    lo_w, hi_w = lay.get("lo_wall", "front"), lay.get("hi_wall", "back")
    for x0_, wall in ((-t_in, lo_w), (S, hi_w)):
        kind_w = wt.get(wall, "panel")
        if kind_w == "open":
            continue
        if rest_.get(wall):                        # brick wall carrying the truss: up to the column top, no column
            a_, b_ = (-t_in, col) if x0_ < 0 else (S - col, S + t_in)
            cv.create_polygon(X(a_), Y(0), X(b_), Y(0), X(b_), Y(R(b_)), X(a_), Y(R(a_)),
                              fill="#e3b9a9", outline=PAL["brick"])
            continue
        hh = R(max(0, min(S, x0_))) - pdv
        cv.create_rectangle(X(x0_), Y(0), X(x0_ + t_in), Y(hh), fill=PAL["panel"] if kind_w == "panel" else "#e3b9a9",
                            outline=PAL["panel_o"] if kind_w == "panel" else PAL["brick"])
    for x0_, wall in ((0, lo_w), (S - col, hi_w)):
        if rest_.get(wall):
            continue
        cv.create_polygon(X(x0_), Y(0), X(x0_ + col), Y(0), X(x0_ + col), Y(R(x0_ + col)), X(x0_), Y(R(x0_)),
                          fill=PAL["column"], outline=PAL["column_o"])
    hb = R(col) - drop - top0                                   # height of the truss underside at the column face
    _truss_members(cv, g, lambda x, y: (X(col + x), Y(hb + y)))
    for yf, _ in lay["sec_purlins"]:
        x = yf * 12
        for pts_ in purlins(x, R(x) - pdv, up=(not gable) or x < S / 2):
            cv.create_polygon(*[c for p_ in pts_ for c in (X(p_[0]), Y(p_[1]))], **p_st)
    xs_ = [-ov] + ([S / 2] if gable else []) + [S + ov]
    tr_ = lay["tr"]
    pts = [(X(x), Y(R(x) + tr_)) for x in xs_] + [(X(x), Y(R(x))) for x in reversed(xs_)]
    cv.create_polygon(*[c for p_ in pts for c in p_], fill=PAL["roof"], outline=PAL["roof_o"])
    dim(cv, X(0), base + 14, X(S), base + 14, f"span {fmt(S / 12)}", side=1)
    dim(cv, X(-ov) - 14, Y(0), X(-ov) - 14, Y(R(0)), f"eave {fmt(R(0) / 12)}")
    if gable:
        cv.create_text(X(S / 2), Y(R(S / 2) + tr_) - 4, anchor="s", font=F_TXT, fill=C_TXT,
                       text=f"ridge {fmt(R(S / 2) / 12)}, roof angle {deg:.1f} deg")
    else:
        dim(cv, X(S + ov) + 14, Y(0), X(S + ov) + 14, Y(R(S)), f"high side {fmt(R(S) / 12)}", side=1)
        cv.create_text(X(S / 2), Y(R(S / 2) + tr_) - 8, anchor="s", font=F_TXT, fill=C_TXT, text=f"roof angle {deg:.1f} deg")

    # ---- 2 and 3. joint details
    dx0, dgap = (12, 16) if tall else (sx1 + 14, 16)
    dw = (W - 12 - dx0 - dgap) / 2
    box_t, box_b = (y_h + sec_h + 16, y_h + top_h - 8) if tall else (y_h + 22, y_h + top_h - 8)
    mark(cv, "section", 4, y_h, sx1, y_h + sec_h)
    mark(cv, "joint", dx0 - 4, box_t - 18, dx0 + dw + 4, box_b + 4)
    mark(cv, "joint2", dx0 + dw + dgap - 4, box_t - 18, dx0 + 2 * dw + dgap + 4, box_b + 4)
    mark(cv, "truss", 4, y_h + top_h, W - 4, y_h + top_h + tr_h)
    # column joint (left, or the low end of a single slope)
    xr = max(12.0, g.get("xm", 0) + 3)
    Z, clip, zs = _zoom(cv, (dx0, box_t, dx0 + dw, box_b), (-col - 1.5, xr, -1.5, top0 + max(drop, pdv * 0.4) + 1.5),
                        "Joint at the " + ("column" if gable else "low column"))
    colp = [(-col, -50), (0, -50), (0, top0 + drop), (-col, top0 + drop - ta * col)]
    cpts = _clip_box(colp, clip)
    cv.create_polygon(*[c for p_ in cpts for c in Z(*p_)], fill=PAL["column"], outline=PAL["column_o"])
    _truss_members(cv, g, Z, clip)
    for yf, _ in lay["sec_purlins"]:
        x = yf * 12 - col
        for pp in purlins(x, _top_at(g, x) - pdv + drop):
            pp = _clip_box(pp, clip)
            if len(pp) >= 3:
                cv.create_polygon(*[c for p_ in pp for c in Z(*p_)], **p_st)
    xl = Z(-col, 0)[0] - 14
    xg = Z(xr, 0)[0] + 12
    extline(cv, xl - 4, Z(0, 0)[1], Z(0, 0)[0], Z(0, 0)[1])
    extline(cv, xl - 4, Z(0, top0)[1], xg + 4, Z(0, top0)[1])
    dim(cv, xl, Z(0, 0)[1], xl, Z(0, top0)[1], fin(top0))
    if drop:
        extline(cv, xl - 4, Z(0, top0 + pdv)[1], Z(0, top0 + pdv)[0], Z(0, top0 + pdv)[1])
        dim(cv, xl, Z(0, top0)[1], xl, Z(0, top0 + pdv)[1], f'{pdv:.2f}"')
    notes_d = []
    if kind in ("gable", "tri"):
        d = g["d"]
        extline(cv, Z(0, d)[0], Z(0, d)[1], xg + 4, Z(0, d)[1])
        extline(cv, Z(0, 0)[0], Z(0, 0)[1], xg + 4, Z(0, 0)[1])
        dim(cv, xg, Z(0, 0)[1], xg, Z(0, d)[1], f'{d:g}"', side=1)
        dim(cv, xg, Z(0, d)[1], xg, Z(0, top0)[1], fin(top0 - d), side=1)
        if g["xm"] > 0.05:
            yy = Z(0, -1.2)[1]
            extline(cv, Z(g["xm"], d)[0], Z(g["xm"], d)[1], Z(g["xm"], d)[0], yy + 4)
            dim(cv, Z(0, 0)[0], yy, Z(g["xm"], 0)[0], yy, f"level cut {fin(g['xm'])}", side=1)
        notes_d = [f"Top tube: plumb cut {deg:.1f} deg, bottom cut level where it sits on the bottom tube; welded.",
                   f"Tubes merge into a {fin(top0)} joint on the column face: {_merge_txt(g['merge'])}. "
                   f"Column top cut on the roof slope."]
    elif kind == "beam":
        dim(cv, xg, Z(xr, ta * xr)[1], xg, Z(xr, ta * xr + g["dv"])[1], f'{g["d"]:g}" tube', side=1)
        notes_d = [f"Beam ends cut plumb, {deg:.1f} deg off square, against the column face.",
                   "Column top cut on the roof slope."]
    else:
        d, dv = g["d"], g["dv"]
        yb_ = ta * xr
        dim(cv, xg, Z(xr, yb_)[1], xg, Z(xr, yb_ + g["depth"])[1], fin(g["depth"]), side=1)
        notes_d = [f"Both tubes and the end vertical cut plumb, {deg:.1f} deg off square, against the column.",
                   f"Verticals {SS_VERT_W:g} in wide, both ends cut {deg:.1f} deg. Column top cut on the roof slope."]
    if t2t:
        notes_d.append(f"Truss top flush with the column top and the roof. Purlins (dashed) welded between the trusses, "
                       f"top flush, turned to the slope ({pd:g} in square, {pdv:.2f} in plumb).")
    else:
        notes_d.append(f"Purlin C channel {pd:g} in ({PC_LIP:g}+{PC_FLANGE:g}+{pd:g}+{PC_FLANGE:g}+{PC_LIP:g}): web square to "
                       f"the slope ({pdv:.2f} in plumb), open side facing up the slope." if pcw else
                       f"Purlin turned to the slope: {pd:g} in square to it, {pdv:.2f} in plumb.")
    cv.create_text(dx0 + 8, box_b - 6, anchor="sw", text="\n".join(notes_d), font=F_SMALL, fill=C_TXT, width=dw - 16)
    # second detail: the ridge, or the high column of a single slope
    bx = dx0 + dw + dgap
    if kind == "gable":
        h2 = g["half"]
        cp = next((r_ for r_ in rows if r_[0] == "CP"), None)
        Z2, clip2, _ = _zoom(cv, (bx, box_t, bx + dw, box_b), (h2 - 12, h2 + 12, -1.5, g["top"] + 1.5),
                             "Joint at the ridge and centre post")
        _truss_members(cv, g, Z2, clip2)
        p_ = g["d"] / 2
        yy = Z2(0, -1.2)[1]
        dim(cv, Z2(h2 - p_, 0)[0], yy, Z2(h2 + p_, 0)[0], yy, f'{g["d"]:g}"', side=1)
        xa = Z2(h2 + 12, 0)[0] + 12
        extline(cv, Z2(h2, g["top"])[0], Z2(h2, g["top"])[1], xa + 4, Z2(h2, g["top"])[1])
        extline(cv, Z2(h2, 0)[0], Z2(h2, 0)[1], xa + 4, Z2(h2, 0)[1])
        dim(cv, xa, Z2(0, 0)[1], xa, Z2(0, g["top"])[1], f"{fin(g['top'])} overall", side=1)
        xb_ = Z2(h2 - 12, 0)[0] - 14
        extline(cv, xb_ - 4, Z2(0, g["d"])[1], Z2(h2 - p_, g["d"])[0], Z2(0, g["d"])[1])
        extline(cv, xb_ - 4, Z2(0, g["yu"](h2))[1], Z2(h2 - p_, 0)[0], Z2(0, g["yu"](h2))[1])
        if cp:
            dim(cv, xb_, Z2(0, g["d"])[1], xb_, Z2(0, g["yu"](h2))[1], f"post {fin(cp[4])}")
        n2 = [f"Top tubes: plumb mitre {deg:.1f} deg each. Centre post {g['d']:g} in wide, top cut to a peak, {deg:.1f} deg each side."]
    else:
        top_w = _top_at(g, w)
        y_lo = -1.5 if kind == "tri" else ta * (w - xr) - 1.5
        Z2, clip2, _ = _zoom(cv, (bx, box_t, bx + dw, box_b), (w - xr, w + col + 1.5, y_lo, top_w + max(drop, pdv * 0.4) + 1.5),
                             "Joint at the high column")
        colp = [(w, y_lo - 50), (w + col, y_lo - 50), (w + col, top_w + drop + ta * col), (w, top_w + drop)]
        cpts = _clip_box(colp, clip2)
        cv.create_polygon(*[c for p_ in cpts for c in Z2(*p_)], fill=PAL["column"], outline=PAL["column_o"])
        _truss_members(cv, g, Z2, clip2)
        xa = Z2(w + col, 0)[0] + 14
        extline(cv, Z2(w, top_w)[0], Z2(w, top_w)[1], xa + 4, Z2(w, top_w)[1])
        for yf, _ in lay["sec_purlins"]:
            for pp in purlins(yf * 12 - col, _top_at(g, yf * 12 - col) - pdv + drop):
                pp = _clip_box(pp, clip2)
                if len(pp) >= 3:
                    cv.create_polygon(*[c for p_ in pp for c in Z2(*p_)], **p_st)
        if drop:
            extline(cv, Z2(w, top_w + pdv)[0], Z2(w, top_w + pdv)[1], xa + 4, Z2(w, top_w + pdv)[1])
            dim(cv, xa, Z2(0, top_w)[1], xa, Z2(0, top_w + pdv)[1], f'{pdv:.2f}" plumb', side=1)
            n2 = [f"Truss top {pdv:.2f} in below the column top (purlin {pd:g} in square to the slope), purlins sit on it. "
                  f"Ends cut plumb, {deg:.1f} deg off square."]
        else:
            n2 = [f"Truss top flush with the column top and the roof; purlins (dashed) between the trusses, top flush. "
                  f"Ends cut plumb, {deg:.1f} deg off square."]
    cv.create_text(bx + 8, box_b - 6, anchor="sw", text="\n".join(n2), font=F_SMALL, fill=C_TXT, width=dw - 16)

    # ---- 4. the truss, true scale
    ty0 = y_h + top_h + 14
    cv.create_text(12, ty0, anchor="sw", font=F_SUM, fill=C_TITLE,
                   text="Truss for one column line, true scale. Marks as in the cut list.")
    ts = min((W - 140) / w, (tr_h - 72) / gmax)
    tx0 = 60
    tb = ty0 + 10 + gmax * ts
    T = lambda x, y: (tx0 + x * ts, tb - y * ts)
    _truss_members(cv, g, T, marks=True)
    yd = tb + 16
    if kind == "gable":
        stops = [0] + g["verts"] + [g["half"]]
    elif kind == "double":
        stops = list(g["verts"])
    elif kind == "tri":
        stops = [0] + g["verts"] + [w - g["d"] / 2]
    else:
        stops = []
    for a, b in zip(stops[:-1], stops[1:]):
        dim(cv, T(a, 0)[0], yd, T(b, 0)[0], yd, fin(b - a), side=1)
    if kind == "gable":
        cv.create_text(T(g["half"], 0)[0] + 6, yd + 2, anchor="nw", text="to the centre line", font=F_SMALL, fill=C_SUB)
    elif kind == "double":
        cv.create_text(T(w, 0)[0] + 4, yd + 2, anchor="nw", text="vertical centres", font=F_SMALL, fill=C_SUB)
    elif kind == "tri":
        cv.create_text(T(w, 0)[0] + 4, yd + 2, anchor="nw", text="to the post centre", font=F_SMALL, fill=C_SUB)
    ydo = yd + (24 if stops else 4)
    dim(cv, T(0, 0)[0], ydo, T(w, 0)[0], ydo, f"{fin(w)}, column face to column face", bold=True, side=1)
    xe = T(w, 0)[0] + 18
    y_end = ta * w if kind in ("beam", "double") else 0
    dim(cv, xe, T(0, y_end)[1], xe, T(0, _top_at(g, w))[1], fin(_top_at(g, w) - y_end), side=1)
    if kind == "gable":
        xc = T(g["half"], 0)[0] - 26
        dim(cv, xc, T(0, 0)[1], xc, T(0, g["top"])[1], fin(g["top"]))

    # ---- 5. cut list
    ty = min(H - LEGEND_H - tab_h + 14, ydo + 46)
    cv.create_text(12, ty, anchor="sw", font=F_SUM, fill=C_TITLE,
                   text="Cut list for one truss (long point / short point; cut angles off square)")
    hdr = ["Mark", "Member", "Tube", "Qty", "Long point", "Short point", "Cut at end A", "Cut at end B"]
    table = [[r_[0], r_[1], size_name[r_[2]], str(r_[3]), fin(r_[4]), fin(r_[5]), r_[6], r_[7]] for r_ in rows]
    fonts = [tkfont.Font(root=cv, font=F_TXT), tkfont.Font(root=cv, font=F_TXT_B),
             tkfont.Font(root=cv, family="Helvetica", size=8), tkfont.Font(root=cv, family="Helvetica", size=8, weight="bold")]
    widths = [max(f_.measure(str(v)) for f_ in fonts for v in [hdr[c]] + [rw[c] for rw in table]) for c in range(len(hdr))]
    xs, x = [], 16
    for wd in widths:
        xs.append(x)
        x += wd + 18
    cv.create_rectangle(8, ty + 4, max(W - 8, x), ty + 10 + CUT_ROW * (len(rows) + 2), fill="#fafafa", outline="#cccccc")
    y = ty + 18
    for x, t_ in zip(xs, hdr):
        cv.create_text(x, y, anchor="w", text=t_, font=F_TXT_B, fill=C_TXT)
    for vals in table:
        y += CUT_ROW
        for x, t_ in zip(xs, vals):
            cv.create_text(x, y, anchor="w", text=t_, font=F_TXT, fill=C_TXT)
    y += CUT_ROW
    cv.create_text(16, y, anchor="w", font=F_TXT_B, fill=C_TITLE,
                   text=f"Per truss: {per}.   {g['n']} trusses: {g['n'] * g['each']:.1f} ft of {g['tube_t']}"
                        + (f" + {g['n'] * g['brace_each']:.1f} ft of {g['brace_t']}" if g["brace_each"] else "")
                        + " (before rounding to 20 ft lengths).")
    cv.configure(scrollregion=(0, 0, W, H))


# ----------------------------------------------------------------------------
# Arrow keys in the boxes: Up/Down = 1, Ctrl+Up/Down = 0.1 (1 inch in a feet-inches box like 9'-3")
# ----------------------------------------------------------------------------
def _plain(v):
    return f"{v:.3f}".rstrip("0").rstrip(".") or "0"


def nudge(entry, var, mode, up, fine, blank=None):
    """Step the number under the cursor. mode: 'len' (feet), 'num' (plain number), 'int' (whole number)."""
    s = var.get()
    try:
        pos = entry.index("insert")
    except tk.TclError:
        pos = len(s)
    spans = [(m.start(), m.end()) for m in re.finditer(r"[^,;]+", s)] or [(len(s), len(s))]
    a, b = next(((x, y) for x, y in spans if x <= pos <= y), spans[-1])
    tok = s[a:b]
    core = tok.strip()
    lead = tok[:len(tok) - len(tok.lstrip())]
    trail = tok[len(tok.rstrip()):] if core else ""
    sign = 1 if up else -1
    try:
        if mode == "int":
            if fine:
                return "break"
            new = str(max(int(float(core or 0)) + sign, 0))
        elif mode == "num":
            v = float(core.replace('"', "").replace("in", "").strip() or (blank or 0))
            new = _plain(max(round(v + sign * (0.1 if fine else 1), 4), 0))
        else:
            feet_style = bool(re.search(r"['\"′″]|\d\s+\d|\d-\s*\d", core)) or (not core and blank is not None)
            v = parse_len(core) if core else (blank or 0.0)
            if feet_style:
                v = max(v + sign * (1 / 12 if fine else 1), 0)
                new = fmt(v)
            else:
                new = _plain(max(round(v + sign * (0.1 if fine else 1), 4), 0))
    except ValueError:
        return "break"
    var.set(s[:a] + lead + new + trail + s[b:])
    entry.icursor(a + len(lead) + len(new))
    return "break"


def bind_nudge(entry, var, mode, blank_fn=None):
    for key, up, fine in (("<Up>", True, False), ("<Down>", False, False),
                          ("<Control-Up>", True, True), ("<Control-Down>", False, True)):
        entry.bind(key, lambda e, u=up, f=fine: nudge(entry, var, mode, u, f, blank_fn() if blank_fn else None))


# ----------------------------------------------------------------------------
# PDF export: the drawings are copied from Tk canvases into a PDF written here (no extra installs)
# ----------------------------------------------------------------------------
import tkinter.font as tkfont
import zlib
import datetime

PAGE_W, PAGE_H, PAGE_M = 595.0, 842.0, 24.0       # A4 portrait (upright), points: every PDF page
QUOTE_W, QUOTE_H = 595.0, 842.0                   # quotation page: A4 portrait, like every page
SUB_FILL = (0.827, 0.941, 0.863)                   # light green behind subtotal lines (screen #d3f0dc)
QUOTE_NOTES = ("Rs. 10000 visiting charges payable upfront and adjustable in final invoice.\n"
               "50% at team mobilization, 30% on Panel Installation, 20% on final inspection.")
COMPANY = dict(                                    # letterhead, fixed for now (the phone is typed in the PDF window)
    name="ALI ABBAS Engineering Services",
    address=["Plot # 7, Abid Homes, Phase II, Dhamyal,", "Adyala Link Road, Kalyal, Rawalpindi."],
    email="aliabbas.es@gmail.com",
    sign=["For ALI ABBAS Engineering Services", "Ali Abbas"])
PREP_DEFAULT = "Ali Abbas"                         # name used wherever "prepared by" is blank
OLD_CONTACT = dict(phone=("0336-9474852", "03369474852", "0336 9474852"), email=("huzaifaliabbas2002@gmail.com",))


def fmt_phone(s):
    """Pakistani numbers as 0321 1234567: 03211234567, 0321-1234567, +92 321 1234567 -> 0321 1234567. Anything else as typed."""
    s = str(s or "").strip()
    d = re.sub(r"[\s\-().]", "", s)
    if d.startswith("+92"):
        d = "0" + d[3:]
    elif d.startswith("0092"):
        d = "0" + d[4:]
    elif d.startswith("92") and len(d) == 12:
        d = "0" + d[2:]
    if re.fullmatch(r"0\d{10}", d):
        return f"{d[:4]} {d[4:]}"
    return s


def migrate_cfg(cfg):
    """Saved settings from older versions: the old company phone / email become the new ones; phones in 0321 1234567 form."""
    if cfg.get("phone", "").strip() in OLD_CONTACT["phone"]:
        cfg["phone"] = QUOTE_CFG["phone"]
    if cfg.get("email", "").strip().lower() in OLD_CONTACT["email"]:
        cfg["email"] = QUOTE_CFG["email"]
    for k in ("phone", "prep_mob"):
        if cfg.get(k):
            cfg[k] = fmt_phone(cfg[k])
    return cfg


def prep_name(cfg):
    return (cfg.get("prep_name") or "").strip() or PREP_DEFAULT


QUOTE_POINTS = [("size", "Size"), ("walls", "Walls"), ("roof", "Roof"), ("structure", "Roof structure"),
                ("partition", "Partition"), ("doors", "Doors"), ("windows", "Windows"), ("finishing", "Finishing")]
QUOTE_CFG = dict(                                  # saved in eps_rates.json; all typed in the PDF window
    phone="0339 0101852", email="aliabbas.es@gmail.com", prep_name="", prep_desig="", prep_mob="",
    notes=QUOTE_NOTES,
    validity="This quotation is valid for 15 days from the date above.",
    completion="",
    exclusions="Civil work, foundation, flooring, electrical and plumbing are not included.",
    tax="", bank="",
    area_mode="floor",                                 # area for the rate: "floor" or "projected" (quotation only)
    inv_next="1", inv_prefix="INV-", inv_width="3", inv_at="", inv_notes="",      # invoice maker: next number, prefix, notes printed on it
    spec=dict(size="", walls="EPS 14-15 density between 0.4-0.5 mm PPGI sheets, fixed in 1.5 mm U channel",
              roof="EPS 15 density, 0.45 mm PPGI both sides", structure="", partition="",
              doors="1.5 mm bent door frame", windows="1.5 mm channel frame", finishing=""))
EXPORT_W = 1000                                    # canvas width the drawings are made at for the PDF (height per page)
AREA_MODES = {"floor": "Floor area", "projected": "Projected area"}


def quote_area(lay, mode="floor"):
    """Area the customer's rate is charged on (quotation only, never the materials): floor = length x span;
    projected = the roof seen from above, overhang included on all four sides: (length + 2 x overhang) x
    (span + 2 x overhang), gable and single slope alike."""
    L, S = lay["L"], lay["S"]
    if mode == "projected":
        ov = lay["ov"]
        return (L + 2 * ov) * (S + 2 * ov)
    return L * S


def area_how(lay, mode="floor"):
    L, S = lay["L"], lay["S"]
    if mode == "projected":
        ov = lay["ov"]
        return f"({fmt(L)} + 2 x {fmt(ov)}) x ({fmt(S)} + 2 x {fmt(ov)}), overhang included"
    return f"{fmt(L)} long x {fmt(S)} span"


class MinCanvas(tk.Canvas):
    """Canvas that draws at least min_w x min_h and scrolls when the window is smaller."""
    def __init__(self, master, min_w, min_h, **kw):
        super().__init__(master, **kw)
        self._min = (min_w, min_h)

    def winfo_width(self):
        w = super().winfo_width()
        return w if w <= 1 else max(w, self._min[0])

    def winfo_height(self):
        h = super().winfo_height()
        return h if h <= 1 else max(h, self._min[1])


class FixedCanvas(tk.Canvas):
    """A canvas that is never shown but reports a fixed size, so the draw functions can draw on it."""
    def __init__(self, master, w, h):
        super().__init__(master, width=w, height=h)
        self._fixed = (w, h)
        self.export = True              # drawings leave out the on-screen hints

    def winfo_width(self):
        return self._fixed[0]

    def winfo_height(self):
        return self._fixed[1]


def _pdf_str(t):
    b = t.encode("cp1252", "replace")
    return b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)").decode("latin-1")


# ----------------------------------------------------------------------------
# Drywall job: C channel studs 16 in apart (an 8 x 4 ft sheet rests on 4 of them), U channel top and bottom
DW_SPACING = 16.0                 # in, C channel centres
DW_SHEET_W, DW_SHEET_H = 4.0, 8.0  # ft, sheet stood upright
DW_STOCK = 10.0                   # ft, channel length bought
DW_BOARD = "Gypsum Board 8x4"
DW_C, DW_U = "Drywall C Channel", "Drywall U Channel"
DW_SIDES = ["Both sides", "One side"]


def dw_studs(length_ft):
    """C channel positions (in from the wall start): every 16 in, plus one at the end of the wall."""
    w = length_ft * 12
    xs = [k * DW_SPACING for k in range(int(math.floor(w / DW_SPACING + 1e-9)) + 1)]
    if w - xs[-1] > 1e-6:
        xs.append(w)
    return xs


def compute_drywall(p):
    walls = [float(x) for x in p.get("walls") or []]
    if not walls:
        raise ValueError("Type the wall lengths (ft), e.g. 12, 10")
    if any(w <= 0 for w in walls):
        raise ValueError("Wall lengths must be greater than zero.")
    H = float(p.get("h") or 0)
    if H <= 0:
        raise ValueError("Type the wall height.")
    sides = 2 if p.get("sides", 2) == 2 else 1
    board = (p.get("board") or DW_BOARD).strip() or DW_BOARD
    stock = DW_STOCK
    notes, rows, elev = [], [], []
    tot_len = sum(walls)
    rows_h = int(math.ceil(H / DW_SHEET_H - 1e-9))         # sheets stacked up the wall
    n_c = n_c_len = 0
    sheets = 0
    for i, L in enumerate(walls, 1):
        xs = dw_studs(L)
        cols = int(math.ceil(L / DW_SHEET_W - 1e-9))
        per_side = cols * rows_h
        sheets += per_side * sides
        n_c += len(xs)
        n_c_len += len(xs) * int(math.ceil(H / stock - 1e-9))   # a stud taller than one length is two lengths
        elev.append(dict(n=i, L=L, studs=xs, cols=cols, per_side=per_side))
    u_ft = 2 * tot_len                                     # top and bottom
    u_len = int(math.ceil(u_ft / stock - 1e-9))
    area = tot_len * H
    if H > stock:
        notes.append(f"Wall height {fmt(H)} is more than one {fmt(stock)} channel length: each C channel is two lengths joined.")
    if rows_h > 1:
        notes.append(f"Wall height {fmt(H)}: sheets in {rows_h} rows up the wall; the top row is cut to fit.")
    for e in elev:
        if (e["L"] * 12) % (DW_SHEET_W * 12) > 1e-6:
            notes.append(f"Wall {e['n']} ({fmt(e['L'])}): the last sheet in each row is cut to width.")
    notes.append(f"C channels {DW_SPACING:g} in apart: an {DW_SHEET_H:g}' x {DW_SHEET_W:g}' sheet rests on 4 of them "
                 f"(both edges and two in between). Each wall has a C channel at both ends.")
    notes.append("U channel at the top and the bottom of every wall holds the C channels.")
    notes.append("Not counted: screws, joint tape and compound, doors and windows in the drywall. Add them from the product list.")
    side_t = "both sides" if sides == 2 else "one side"
    mats = [(board, "units", sheets, f"{sum(e['per_side'] for e in elev)} per side x {sides} ({side_t})"),
            (DW_C, "ft", n_c_len * stock, f"{n_c} C channels {fmt(H)} high, {n_c_len} lengths of {fmt(stock)}"),
            (DW_U, "ft", u_len * stock, f"top and bottom: {u_ft:g} ft, {u_len} lengths of {fmt(stock)}"),
            ("Fabrication Charges", "ft²", cl(area), f"wall area {fmt(tot_len)} x {fmt(H)}"),
            ("Transport", "units", 1, "amount typed for this job")]
    rows.append(("head", "Drywall", "", ""))
    rows.append(("row", "Walls", f"{len(walls)}", ", ".join(fmt(w) for w in walls) + f" = {fmt(tot_len)} long"))
    rows.append(("row", "Height", fmt(H), f"sheets {rows_h} row(s) up the wall"))
    rows.append(("row", "Wall area", f"{nice(round(area, 1)):,} ft²", f"{fmt(tot_len)} x {fmt(H)}, boarded {side_t}"))
    rows.append(("row", board, f"{sheets} sheets", f"{DW_SHEET_W:g}' x {DW_SHEET_H:g}' upright"))
    rows.append(("row", DW_C, f"{n_c} pcs", f"{DW_SPACING:g} in apart, {n_c_len} lengths of {fmt(stock)}"))
    rows.append(("row", DW_U, f"{nice(u_ft)} ft", f"top and bottom, {u_len} lengths of {fmt(stock)}"))
    install = [(f"{board}", sheets, "pcs", f"{side_t}")]
    for e in elev:
        install.append((f"Wall {e['n']}: {fmt(e['L'])} x {fmt(H)}", len(e["studs"]), "pcs",
                        f"C channels; {e['per_side']} sheets per side"))
    install.append((f"{DW_C}, {fmt(H)} long", n_c, "pcs", f"{n_c_len} lengths of {fmt(stock)}"))
    install.append((f"{DW_U}", nice(u_ft), "ft", f"{u_len} lengths of {fmt(stock)}, top and bottom"))
    layout = dict(kind="drywall", L=tot_len, S=H, ov=0.0, H=H, walls=walls, elev=elev, sides=sides, board=board,
                  n_c=n_c, sheets=sheets, rows_h=rows_h, doors=[], windows=[], wall_types={}, area_mode="floor")
    info = dict(kind="drywall")
    return dict(rows=rows, notes=notes, layout=layout, info=info, csv=mats, install=install)


def drywall_points(lay):
    side_t = "both sides" if lay["sides"] == 2 else "one side"
    return [("size", f"{len(lay['walls'])} wall(s), {fmt(lay['L'])} total length x {fmt(lay['H'])} high, "
                     f"wall area {nice(round(lay['L'] * lay['H'], 1)):,} sq ft"),
            ("walls", f"{lay['board']} on {side_t}, {DW_C} at {DW_SPACING:g} in centres, "
                      f"{DW_U} at the top and bottom")]


def draw_drywall(cv, lay):
    """Every drywall wall, true scale: C channels, U channel top and bottom, sheet joints."""
    sz = start_drawing(cv, lay)
    if not sz:
        return
    W, H_ = sz
    H = lay["H"]
    side_t = "both sides" if lay["sides"] == 2 else "one side"
    top_y = head(cv, "Drywall walls, true scale.",
                 [f"C channels {DW_SPACING:g} in apart, U channel top and bottom, {lay['board']} "
                  f"{DW_SHEET_W:g}' x {DW_SHEET_H:g}' upright, {side_t}."],
                 [f"{len(lay['walls'])} wall(s), {lay['n_c']} C channels, {lay['sheets']} sheets"])
    legend(cv, [("C channel", PAL["purlin"], "line"), ("U channel", PAL["column"], "line"),
                ("Sheet 4' x 8'", "#f4f1ea", "box"), ("Cut sheet", "#f7e0c8", "box")])
    els = lay["elev"]
    gap, avail_h = 56, H_ - top_y - 40
    wmax = max(e["L"] for e in els)
    sc = min((W - 70) / wmax, (avail_h - gap * len(els)) / (H * len(els))) if els else 1
    sc = max(sc, 0.5)
    y = top_y + 18
    for e in els:
        L = e["L"]
        x0 = 40
        X = lambda f_: x0 + f_ * sc
        Yb = y + H * sc
        cv.create_text(x0, y - 4, anchor="sw", text=f"Wall {e['n']}: {fmt(L)} x {fmt(H)}, {len(e['studs'])} C channels, "
                       f"{e['per_side']} sheets per side", font=F_TXT_B, fill=C_TITLE)
        for k in range(e["cols"]):                   # sheets 4 ft wide, shaded in turn so each one shows
            for r in range(lay["rows_h"]):
                a, b = k * DW_SHEET_W, min((k + 1) * DW_SHEET_W, L)
                lo, hi = r * DW_SHEET_H, min((r + 1) * DW_SHEET_H, H)
                cut = b - a < DW_SHEET_W - 1e-6 or hi - lo < DW_SHEET_H - 1e-6
                cv.create_rectangle(X(a), Yb - hi * sc, X(b), Yb - lo * sc, outline="#9a8f78",
                                    fill="#f7e0c8" if cut else ("#f4f1ea" if (k + r) % 2 == 0 else "#e6dfcf"))
        for xs in e["studs"]:
            xx = X(xs / 12)
            cv.create_line(xx, y + 2, xx, Yb - 2, fill=PAL["purlin"], width=2)
        for yy in (y, Yb):
            cv.create_line(X(0), yy, X(L), yy, fill=PAL["column"], width=3)
        dim(cv, X(0), Yb + 22, X(L), Yb + 22, fmt(L))
        dim(cv, X(0) - 14, y, X(0) - 14, Yb, fmt(H))
        y = Yb + gap


class PdfPage:
    def __init__(self, w=None, h=None):
        self.ops = []
        self.w, self.h = w or PAGE_W, h or PAGE_H     # points; drawing pages are A4 landscape
        self.images = set()

    def image(self, x, y, w, h, key):
        """Place an embedded picture (PDF_IMAGES[key]); x, y = top-left in points."""
        self.images.add(key)
        self.add(f"q {w:.2f} 0 0 {h:.2f} {x:.2f} {self.h - y - h:.2f} cm /{key} Do Q")

    def add(self, s):
        self.ops.append(s)

    def text(self, x, y, t, size=9, font="F1", rgb=(0, 0, 0)):
        """x, y in points from the top-left of the page."""
        self.add(f"BT {rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} rg /{font} {size:.2f} Tf "
                 f"1 0 0 1 {x:.2f} {self.h - y:.2f} Tm ({_pdf_str(t)}) Tj ET")

    def rect(self, x, y, w, h, fill=(1, 1, 1), stroke=(0.4, 0.4, 0.4), lw=0.8):
        """x, y = top-left in points from the top-left of the page."""
        self.add(f"{fill[0]:.3f} {fill[1]:.3f} {fill[2]:.3f} rg {stroke[0]:.3f} {stroke[1]:.3f} {stroke[2]:.3f} RG "
                 f"{lw:.2f} w [] 0 d {x:.2f} {self.h - y - h:.2f} {w:.2f} {h:.2f} re B")

    def line(self, x1, y1, x2, y2, w=0.5, rgb=(0.6, 0.6, 0.6)):
        self.add(f"{rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} RG {w:.2f} w [] 0 d "
                 f"{x1:.2f} {self.h - y1:.2f} m {x2:.2f} {self.h - y2:.2f} l S")


def write_pdf(path, pages, title="EPS room"):
    fonts = {"F1": "Helvetica", "F2": "Helvetica-Bold", "F3": "Helvetica-Oblique",
             "T1": "Times-Roman", "T2": "Times-Bold"}
    objs = []                                       # object bodies (bytes), object n is objs[n-1]

    def new(body=b""):
        objs.append(body)
        return len(objs)
    cat, pgs = new(), new()
    font_ids = {k: new(f"<< /Type /Font /Subtype /Type1 /BaseFont /{v} /Encoding /WinAnsiEncoding >>".encode())
                for k, v in fonts.items()}
    fres = " ".join(f"/{k} {n} 0 R" for k, n in font_ids.items())
    img_ids = {}
    for key in sorted(set().union(*[pg.images for pg in pages])):
        w_, h_, data = PDF_IMAGES[key]()
        img_ids[key] = new(f"<< /Type /XObject /Subtype /Image /Width {w_} /Height {h_} /ColorSpace /DeviceRGB "
                           f"/BitsPerComponent 8 /Filter /FlateDecode /Length {len(data)} >>\nstream\n".encode()
                           + data + b"\nendstream")
    kids = []
    for pg in pages:
        data = zlib.compress("\n".join(pg.ops).encode("latin-1"))
        cid = new(f"<< /Length {len(data)} /Filter /FlateDecode >>\nstream\n".encode() + data + b"\nendstream")
        xo = (" /XObject << " + " ".join(f"/{k} {img_ids[k]} 0 R" for k in sorted(pg.images)) + " >>") if pg.images else ""
        kids.append(new(f"<< /Type /Page /Parent {pgs} 0 R /MediaBox [0 0 {pg.w:g} {pg.h:g}] "
                        f"/Resources << /Font << {fres} >>{xo} >> /Contents {cid} 0 R >>".encode()))
    objs[cat - 1] = f"<< /Type /Catalog /Pages {pgs} 0 R >>".encode()
    objs[pgs - 1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>".encode()
    info = new(f"<< /Title ({_pdf_str(title)}) /Producer (EPS Panel Room Calculator) >>".encode("latin-1"))
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offs = []
    for i, body in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for o in offs:
        out += f"{o:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root {cat} 0 R /Info {info} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    with open(path, "wb") as f:
        f.write(out)


class CanvasToPdf:
    """Copy the items of a Tk canvas (rectangles, polygons, lines, arcs, ovals, text) onto a PDF page."""

    def __init__(self, cv, page, x0, y0, s):
        self.cv, self.pg, self.x0, self.y0, self.s = cv, page, x0, y0, s
        self.scaling = float(cv.tk.call("tk", "scaling"))
        self.fonts = {}

    def P(self, x, y):                              # canvas px -> PDF user space
        return self.x0 + x * self.s, PAGE_H - (self.y0 + y * self.s)

    def rgb(self, c):
        if not c:
            return None
        r, g, b = self.cv.winfo_rgb(c)
        return r / 65535, g / 65535, b / 65535

    def style(self, fill, stroke, width, dash):
        out = []
        if fill:
            out.append(f"{fill[0]:.3f} {fill[1]:.3f} {fill[2]:.3f} rg")
        if stroke:
            out.append(f"{stroke[0]:.3f} {stroke[1]:.3f} {stroke[2]:.3f} RG {max(width, 0.4) * self.s:.2f} w")
            d = [float(x) * self.s for x in re.findall(r"[\d.]+", dash or "")]
            out.append(f"[{' '.join(f'{x:.2f}' for x in d)}] 0 d" if d else "[] 0 d")
        return " ".join(out)

    def path(self, pts, close):
        x, y = self.P(*pts[0])
        ops = [f"{x:.2f} {y:.2f} m"] + [f"{a:.2f} {b:.2f} l" for a, b in (self.P(*p) for p in pts[1:])]
        if close:
            ops.append("h")
        return " ".join(ops)

    def paint(self, pts, close, fill, stroke, width, dash=""):
        if len(pts) < 2 or not (fill or stroke):
            return
        op = "B" if (fill and stroke) else ("f" if fill else "S")
        if not close and op != "S":
            op = "S" if stroke else None
            if op is None:
                return
        self.pg.add(f"q 1 J 1 j {self.style(fill, stroke, width, dash)} {self.path(pts, close)} {op} Q")

    def font_for(self, fstr):
        if fstr not in self.fonts:
            a = tkfont.Font(root=self.cv, font=fstr).actual()
            size = a["size"]
            px = -size if size < 0 else size * self.scaling
            bold, ital = a["weight"] == "bold", a["slant"] == "italic"
            meas = tkfont.Font(root=self.cv, family="Helvetica", size=-max(int(round(px)), 1),
                               weight="bold" if bold else "normal")
            self.fonts[fstr] = (px, "F2" if bold else ("F3" if ital else "F1"), meas)
        return self.fonts[fstr]

    def wrap(self, text, meas, width):
        lines = []
        for para in text.split("\n"):
            if width <= 0:
                lines.append(para)
                continue
            cur = ""
            for word in para.split(" "):
                tryl = (cur + " " + word) if cur else word
                if cur and meas.measure(tryl) > width:
                    lines.append(cur)
                    cur = word
                else:
                    cur = tryl
            lines.append(cur)
        return lines

    def text(self, i):
        cv = self.cv
        t = cv.itemcget(i, "text")
        if not t.strip():
            return
        x, y = cv.coords(i)[:2]
        px, fid, meas = self.font_for(cv.itemcget(i, "font"))
        col = self.rgb(cv.itemcget(i, "fill")) or (0, 0, 0)
        lines = self.wrap(t, meas, float(cv.itemcget(i, "width") or 0))
        ls, asc = meas.metrics("linespace"), meas.metrics("ascent")
        widths = [meas.measure(ln) for ln in lines]
        bw, bh = max(widths), ls * len(lines)
        anc = cv.itemcget(i, "anchor")
        ax = 0 if "w" in anc else (bw if "e" in anc else bw / 2)
        ay = 0 if anc.startswith("n") else (bh if anc.startswith("s") else bh / 2)
        just = cv.itemcget(i, "justify")
        ang = math.radians(float(cv.itemcget(i, "angle") or 0))
        ca, sa = math.cos(ang), math.sin(ang)
        size = px * self.s
        for k, (ln, w) in enumerate(zip(lines, widths)):
            lx = -ax + (0 if just == "left" else ((bw - w) if just == "right" else (bw - w) / 2))
            ly = -ay + k * ls + asc
            sx, sy = x + lx * ca + ly * sa, y - lx * sa + ly * ca      # rotate on screen (y down)
            X_, Y_ = self.P(sx, sy)
            self.pg.add(f"BT {col[0]:.3f} {col[1]:.3f} {col[2]:.3f} rg /{fid} {size:.2f} Tf "
                        f"{ca:.4f} {sa:.4f} {-sa:.4f} {ca:.4f} {X_:.2f} {Y_:.2f} Tm ({_pdf_str(ln)}) Tj ET")

    def arrow(self, tip, back, shape, width, col):
        d1, d2, d3 = shape
        dx, dy = tip[0] - back[0], tip[1] - back[1]
        L = math.hypot(dx, dy) or 1
        ux, uy = dx / L, dy / L
        bx, by = tip[0] - ux * d2, tip[1] - uy * d2
        hw = d3 + width / 2
        pts = [tip, (bx - uy * hw, by + ux * hw), (tip[0] - ux * d1, tip[1] - uy * d1), (bx + uy * hw, by - ux * hw)]
        self.paint(pts, True, col, None, 0)

    def run(self):
        cv = self.cv
        for i in cv.find_all():
            kind = cv.type(i)
            c = cv.coords(i)
            g = lambda o: cv.itemcget(i, o)
            if kind == "text":
                self.text(i)
            elif kind in ("rectangle", "oval"):
                x1, y1, x2, y2 = c
                if kind == "rectangle":
                    pts = [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
                else:
                    cx, cy, rx, ry = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) / 2, (y2 - y1) / 2
                    pts = [(cx + rx * math.cos(a / 24 * 2 * math.pi), cy + ry * math.sin(a / 24 * 2 * math.pi)) for a in range(24)]
                self.paint(pts, True, self.rgb(g("fill")), self.rgb(g("outline")), float(g("width")), g("dash"))
            elif kind == "polygon":
                pts = list(zip(c[0::2], c[1::2]))
                self.paint(pts, True, self.rgb(g("fill")), self.rgb(g("outline")), float(g("width")), g("dash"))
            elif kind == "line":
                pts = list(zip(c[0::2], c[1::2]))
                col = self.rgb(g("fill"))
                wd = float(g("width"))
                self.paint(pts, False, None, col, wd, g("dash"))
                arr = g("arrow")
                if col and arr != "none" and len(pts) >= 2:
                    shape = [float(v) for v in g("arrowshape").split()] or [8, 10, 3]
                    if arr in ("last", "both"):
                        self.arrow(pts[-1], pts[-2], shape, wd, col)
                    if arr in ("first", "both"):
                        self.arrow(pts[0], pts[1], shape, wd, col)
            elif kind == "arc":
                x1, y1, x2, y2 = c
                cx, cy, rx, ry = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) / 2, (y2 - y1) / 2
                st, ex = float(g("start")), float(g("extent"))
                pts = [(cx + rx * math.cos(math.radians(st + ex * k / 24)), cy - ry * math.sin(math.radians(st + ex * k / 24)))
                       for k in range(25)]
                self.paint(pts, False, None, self.rgb(g("outline")), float(g("width")), g("dash"))


def page_frame(pg, title, sub, n, total):
    pg.text(PAGE_M, PAGE_M - 6, title, 11, "F2")
    pg.text(PAGE_M, PAGE_M + 7, sub, 7.5, "F1", (0.4, 0.4, 0.4))
    pg.text(PAGE_W - PAGE_M - 60, PAGE_H - 10, f"Page {n} of {total}", 7.5, "F1", (0.4, 0.4, 0.4))
    pg.text(PAGE_M, PAGE_H - 10, f"EPS calculator v{VERSION_TXT}", 6.5, "F1", (0.6, 0.6, 0.6))
    pg.line(PAGE_M, PAGE_M + 12, PAGE_W - PAGE_M, PAGE_M + 12)


# ----------------------------------------------------------------------------
# The window
# ----------------------------------------------------------------------------
WALL_TYPES = ["Panel wall", "Existing brick wall", "Open (no wall)"]
TUBE_SIZES = ["3x1.5", "4x2", "4x1.5", "3x2"]
PC_WEBS = ["3", "4", "5", "6"]                 # C channel purlin web sizes offered (any can be typed)
DOOR_TYPES = ["Frame only", "1 leaf door", "2 leaf door", "Aluminium door", "PVC door"]
WIN_TYPES = ["Window frame", "Aluminium window", "PVC window"]      # frame only = the customer's window or none
MAKES = {"alu": "Aluminium", "pvc": "PVC"}                             # supplied doors / windows, priced per ft²
HINGES = ["Auto", "Left", "Right"]
SWINGS = ["Inside", "Outside"]
DEF_DOORS = [("5.5", "7", "2 leaf door", "front", "19.75", "Auto", "Inside"),
             ("3", "7", "1 leaf door", "front", "6.5", "Auto", "Inside")]
DEF_WINDOWS = [("4", "3", "back", "8", "3", "Window frame"), ("4", "3", "back", "20", "3", "Window frame")]
NEW_DOOR = ("3", "7", "1 leaf door", "front", "3", "Auto", "Inside")
NEW_WINDOW = ("4", "3", "front", "3", "3", "Window frame")


class Openings(ttk.Frame):
    """Rows of boxes for doors or windows: one row per opening, with Add and Remove."""

    def __init__(self, parent, app, kind, defaults):
        super().__init__(parent)
        self.app, self.kind = app, kind
        self.rows = []
        self.body = ttk.Frame(self)
        self.body.grid(row=0, column=0, sticky="w")
        ttk.Button(self, text=f"Add {kind}", command=self.add).grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.set_rows(defaults, notify=False)

    def _mk(self, d):
        r = [tk.StringVar(value=x) for x in d]
        for var in r:
            var.trace_add("write", self.app.schedule)
        return r

    def values(self):
        return tuple(tuple(v.get() for v in r) for r in self.rows)

    def set_rows(self, vals, notify=True):
        pad = (lambda d: tuple(d) + ("Auto", "Inside")[len(d) - 5:] if len(d) < 7 else tuple(d)) if self.kind == "door" \
            else (lambda d: (tuple(d) + ("3", "Window frame")[len(d) - 4:]) if len(d) < 6 else tuple(d))
        self.rows = [self._mk(pad(d)) for d in vals]
        self.render()
        if notify:
            self.app.schedule()

    def add(self):
        self.rows.append(self._mk(NEW_DOOR if self.kind == "door" else NEW_WINDOW))
        self.render()
        self.app.schedule()

    def remove(self, r):
        self.rows.remove(r)
        self.render()
        self.app.schedule()

    def render(self):
        for w in self.body.winfo_children():
            w.destroy()
        door = self.kind == "door"
        heads = (["W (ft)", "H (ft)", "Type", "Wall", "Centre from\nleft (ft)", "Hinge", "Opens"] if door
                 else ["W (ft)", "H (ft)", "Wall", "Centre from\nleft (ft)", "Sill (ft)", "Type"])
        for c, h in enumerate(heads):
            ttk.Label(self.body, text=h, foreground="#777", font=("Segoe UI", 8)).grid(row=0, column=c, sticky="w", padx=2)
        walls = ["front", "back", "left", "right"]
        for i, r in enumerate(self.rows, 1):
            c = 0
            for j, var in enumerate(r):
                if door and j == 2:
                    w = ttk.Combobox(self.body, textvariable=var, values=DOOR_TYPES, state="readonly", width=11)
                elif j == (3 if door else 2):
                    w = ttk.Combobox(self.body, textvariable=var, values=walls, state="readonly", width=6)
                elif door and j == 5:
                    w = ttk.Combobox(self.body, textvariable=var, values=HINGES, state="readonly", width=6)
                elif door and j == 6:
                    w = ttk.Combobox(self.body, textvariable=var, values=SWINGS, state="readonly", width=7)
                elif not door and j == 5:
                    w = ttk.Combobox(self.body, textvariable=var, values=WIN_TYPES, state="readonly", width=15)
                else:
                    w = ttk.Entry(self.body, textvariable=var, width=6)
                    bind_nudge(w, var, "len")
                w.grid(row=i, column=c, padx=2, pady=1)
                c += 1
            ttk.Button(self.body, text="x", width=2, command=lambda r=r: self.remove(r)).grid(row=i, column=c, padx=2)

    def get(self):
        out = []
        for n, r in enumerate(self.rows, 1):
            name = f"{'Door' if self.kind == 'door' else 'Window'} {n}"
            vals = [v.get().strip() for v in r]
            try:
                w, h = parse_len(vals[0]), parse_len(vals[1])
                if self.kind == "door":
                    typ, wall, c = vals[2], vals[3], parse_len(vals[4] or "0")
                    make = {"Aluminium door": "alu", "PVC door": "pvc"}.get(typ)
                    if make:                       # supplied door in the bent frame: drawn with 1 leaf up to 4 ft, else 2
                        leaves, kind_ = (1 if w <= 4 else 2), make
                    else:
                        leaves = {"Frame only": 0, "1 leaf door": 1, "2 leaf door": 2}[typ]
                        kind_ = "frame" if leaves == 0 else "panel"
                    hinge = (vals[5] if len(vals) > 5 else "Auto").lower()
                    opens = "out" if (len(vals) > 6 and vals[6] == "Outside") else "in"
                    out.append(dict(w=w, h=h, type=kind_, make=make,
                                    leaves=max(leaves, 1), wall=WALLS[wall], c=c, pos=c - w / 2,
                                    hinge=hinge, opens=opens))
                else:
                    sill = parse_len(vals[4]) if len(vals) > 4 and vals[4] else 3.0
                    c = parse_len(vals[3] or "0")
                    make = {"Aluminium window": "alu", "PVC window": "pvc"}.get(vals[5] if len(vals) > 5 else "")
                    out.append(dict(w=w, h=h, wall=WALLS[vals[2]], c=c, pos=c - w / 2, sill=sill, make=make))
            except ValueError as e:
                raise ValueError(f"{name}: {e}")
        return out


def num(x):
    try:
        return float(str(x).replace(",", "").strip())
    except ValueError:
        return None


def nice(x):
    x = round(x, 2)
    return int(x) if abs(x - round(x)) < 1e-9 else x


class RatesTab(ttk.Frame):
    """Price list: one row per material, one rate each. A rate is typed once and used wherever that
    material is used. Rates are saved in eps_rates.json; the transport amount is for this job only."""
    FILE = os.path.join(DATA_DIR, "eps_rates.json")
    JOB_ONLY = ("Transport",)

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.saved = {}                 # material name -> rate text
        self.vars = {}                  # material name -> StringVar
        self.custom = []                # added rows: dicts of StringVars
        self.qcfg = dict(QUOTE_CFG)     # quotation page settings typed in the PDF window (saved)
        self.qcfg["spec"] = dict(QUOTE_CFG["spec"])
        self.misc_saved = []            # misc items for the Quotation tab: [{"name", "rate"}] (rate per sq ft)
        self.cost = dict(panel=0.0, roof=0.0, other=0.0, missing=[])
        self.items = []                 # (name, uom, qty, made from) from the calculation
        self.meta = []                  # per row: (name, uom, qty, how, amount var)
        self.sig = None
        self.pipe_rows = {}             # pipe name -> (kg-rate text var, made-from var, base made-from text)
        self.pipe_saved = {}            # pipe name -> own rate per ft typed by the user (blank = from the kg rate)
        self.pipe_vars = {}
        self.kg = tk.StringVar(value=str(PIPE_RATE_KG))
        self._load()
        self.kg.trace_add("write", lambda *a: (self.refresh(), self.save()))
        top = ttk.Frame(self)
        top.pack(fill="x", padx=6, pady=4)
        ttk.Button(top, text="Add item", command=self.add_custom).pack(side="left")
        ttk.Label(top, text="M.S. tube rate per kg").pack(side="left", padx=(12, 4))
        tk.Entry(top, textvariable=self.kg, width=8, justify="right", bg="#fff4c2").pack(side="left")
        ttk.Label(top, text="Pipes: grey = rate per ft from the weight (rounded up to the next 10); type your own rate "
                            "in the box to use it instead, clear it to go back. Transport is typed for each job.",
                  foreground="#777", font=("Segoe UI", 8)).pack(side="left", padx=8)
        self.tot = ttk.Label(self, font=("Segoe UI", 9, "bold"))
        self.tot.pack(side="bottom", anchor="w", padx=6, pady=4)
        wrap = ttk.Frame(self)
        wrap.pack(fill="both", expand=True)
        self.cvs = tk.Canvas(wrap, highlightthickness=0, bg="white")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.cvs.yview)
        self.cvs.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.cvs.pack(side="left", fill="both", expand=True)
        self.gf = ttk.Frame(self.cvs)
        self.cvs.create_window((0, 0), window=self.gf, anchor="nw")
        self.gf.bind("<Configure>", lambda e: self.cvs.configure(scrollregion=self.cvs.bbox("all")))
        self.cvs.bind("<Enter>", lambda e: self.cvs.bind_all("<MouseWheel>", lambda ev: self.cvs.yview_scroll(-1 * (ev.delta // 120), "units")))
        self.cvs.bind("<Leave>", lambda e: self.cvs.unbind_all("<MouseWheel>"))

    # ---- file
    @staticmethod
    def _from_v6(old):
        """Turn version 6 rates (item -> {panel size: rate}) into material rates."""
        out = {}
        for name, sizes in old.items():
            if not isinstance(sizes, dict):
                continue
            for sz, val in sizes.items():
                if not str(val).strip():
                    continue
                try:
                    s_ = float(sz)
                except ValueError:
                    continue
                if name in ("Wall Panel Required", "Partition Panel Required"):
                    new = f"Wall Panel {s_:g} in"
                elif name == "Roof Panel Required":
                    new = f"Roof Panel {s_:g} in"
                elif name.startswith("Column Square Pipe "):
                    new = "Square Pipe " + name[len("Column Square Pipe "):]
                elif name.endswith("(C)") and ("Vertical" in name or "Window" in name):
                    new = f"C Channel {s_ + 1:g} in"
                elif name.endswith("(U)") or name == "Door Edge U Channel":
                    new = f"U Channel {s_:g} in"
                elif name.startswith("Tube for Truss "):
                    new = "Tube " + name[len("Tube for Truss "):]
                elif name.startswith("Purlin "):
                    new = "Tube " + name[len("Purlin "):]
                elif name == "Door frame":
                    new = "Door Frame (bent)"
                elif name == "Transport":
                    continue
                else:
                    new = name
                out.setdefault(new, str(val))
        return out

    def _load(self):
        try:
            with open(self.FILE, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        try:
            if d.get("format") == 7:
                self.saved = {k: str(v) for k, v in d.get("rates", {}).items()}
                self.pipe_saved = {k: str(v) for k, v in d.get("pipe_rates", {}).items()}
                if str(d.get("kg_rate", "")).strip():
                    self.kg.set(str(d["kg_rate"]))
            else:                                      # a version 6 file: keep a copy, then convert
                bak = os.path.join(os.path.dirname(self.FILE), "eps_rates_v6_backup.json")
                if not os.path.exists(bak):
                    with open(bak, "w", encoding="utf-8") as f:
                        json.dump(d, f, indent=1)
                self.saved = self._from_v6(d.get("rates", {}))
            for c in d.get("custom", []):
                self.custom.append(self._mk_custom(c))
            if isinstance(d.get("quote_notes"), str):         # version 16 kept only the notes
                self.qcfg["notes"] = d["quote_notes"]
            qc = d.get("quote_cfg")
            if isinstance(qc, dict):
                for k, v in qc.items():
                    if k == "spec" and isinstance(v, dict):
                        self.qcfg["spec"].update({a: str(b) for a, b in v.items()})
                    elif k in QUOTE_CFG and isinstance(v, str):
                        self.qcfg[k] = v
            migrate_cfg(self.qcfg)
            self.misc_saved = [dict(name=str(c.get("name", "")), rate=str(c.get("rate", "")))
                               for c in d.get("misc", []) if isinstance(c, dict)]
        except (OSError, AttributeError, TypeError):
            pass

    def save(self):
        for name, v in self.vars.items():
            if name not in self.JOB_ONLY:
                self.saved[name] = v.get()
        for name, v in self.pipe_vars.items():
            self.pipe_saved[name] = v.get()
        quote = getattr(self.app, "quote", None)
        if quote is not None:
            self.misc_saved = quote.misc_data()
        d = dict(format=7, rates=self.saved, kg_rate=self.kg.get(),
                 custom=[{k: v.get() for k, v in c.items() if k != "amt"} for c in self.custom],
                 misc=self.misc_saved, pipe_rates={k: v for k, v in self.pipe_saved.items() if v.strip()},
                 quote_cfg=self.qcfg)
        try:
            os.makedirs(os.path.dirname(self.FILE), exist_ok=True)
            with open(self.FILE, "w", encoding="utf-8") as f:
                json.dump(d, f, indent=1)
        except OSError:
            pass

    # ---- variables
    def _mk_custom(self, c):
        row = {k: tk.StringVar(value=str(c.get(k, ""))) for k in ("name", "uom", "qty", "rate")}
        for v in row.values():
            v.trace_add("write", lambda *a: (self.refresh(), self.save()))
        return row

    def _pipe_var(self, name):                     # own rate per ft for a pipe; blank = from the kg rate
        if name not in self.pipe_vars:
            v = tk.StringVar(value=self.pipe_saved.get(name, ""))
            v.trace_add("write", lambda *a: (self.refresh(), self.save()))
            self.pipe_vars[name] = v
        return self.pipe_vars[name]

    def _rate_var(self, name):
        if name not in self.vars:
            old = re.sub(r" x [\d.]+ mm$", "", name)          # rate saved before the wall thickness was in the name
            if name.startswith("End Channel "):                # before version 15 there was one end channel
                old = "End Channel"
            v = tk.StringVar(value="" if name in self.JOB_ONLY else self.saved.get(name, self.saved.get(old, "")))
            v.trace_add("write", lambda *a: (self.refresh(), self.save()))
            self.vars[name] = v
        return self.vars[name]

    # ---- buttons
    def add_custom(self):
        self.custom.append(self._mk_custom({"name": "", "uom": "units", "qty": "1", "rate": ""}))
        self.sig = None
        self.update(self.items)
        self.save()

    def remove_custom(self, row):
        self.custom.remove(row)
        self.sig = None
        self.update(self.items)
        self.save()

    # ---- showing
    def update(self, items):
        self.items = list(items)
        sig = (tuple((i[0], i[2], i[3]) for i in self.items), len(self.custom))
        if sig != self.sig:
            self.sig = sig
            self.rebuild()
        self.refresh()

    def rebuild(self):
        for w in self.gf.winfo_children():
            w.destroy()
        heads = ["Material", "UoM", "Qty", "Rate", "Amount", "Made from"]
        for c, h in enumerate(heads):
            ttk.Label(self.gf, text=h, font=("Segoe UI", 9, "bold")).grid(row=0, column=c, sticky="w", padx=4, pady=2)
        self.meta = []
        self.pipe_rows = {}
        r = 1
        for name, uom, qty, how in self.items:
            job = name in self.JOB_ONLY
            ttk.Label(self.gf, text=name + ("  (this job)" if job else "")).grid(row=r, column=0, sticky="w", padx=4)
            ttk.Label(self.gf, text=uom).grid(row=r, column=1, sticky="w", padx=4)
            ttk.Label(self.gf, text=f"{qty:,}" if isinstance(qty, int) else f"{qty:,.2f}").grid(row=r, column=2, sticky="e", padx=4)
            if pipe_kg_ft(name) is not None:            # pipe: own rate typed, or blank = from the weight
                rv, hv = tk.StringVar(), tk.StringVar(value=how)
                self.pipe_rows[name] = (rv, hv, how)
                fr = ttk.Frame(self.gf)
                fr.grid(row=r, column=3, padx=2, pady=1, sticky="e")
                ttk.Label(fr, textvariable=rv, foreground="#999", width=6, anchor="e").pack(side="left")
                tk.Entry(fr, textvariable=self._pipe_var(name), width=7, justify="right", bg="#fff4c2").pack(side="left")
                ttk.Label(self.gf, textvariable=hv, foreground="#666", font=("Segoe UI", 8)).grid(row=r, column=5, sticky="w", padx=4)
            else:
                tk.Entry(self.gf, textvariable=self._rate_var(name), width=10, justify="right",
                         bg="#e8f4ff" if job else "#fff4c2").grid(row=r, column=3, padx=2, pady=1)
                ttk.Label(self.gf, text=how, foreground="#666", font=("Segoe UI", 8)).grid(row=r, column=5, sticky="w", padx=4)
            av = tk.StringVar()
            ttk.Label(self.gf, textvariable=av, width=12, anchor="e").grid(row=r, column=4, padx=4)
            self.meta.append((name, uom, qty, how, av))
            r += 1
        for c in self.custom:
            tk.Entry(self.gf, textvariable=c["name"], width=26).grid(row=r, column=0, padx=4, pady=1, sticky="w")
            tk.Entry(self.gf, textvariable=c["uom"], width=6).grid(row=r, column=1, padx=4, sticky="w")
            tk.Entry(self.gf, textvariable=c["qty"], width=8, justify="right").grid(row=r, column=2, padx=4)
            tk.Entry(self.gf, textvariable=c["rate"], width=10, justify="right", bg="#fff4c2").grid(row=r, column=3, padx=2)
            c["amt"] = tk.StringVar()
            ttk.Label(self.gf, textvariable=c["amt"], width=12, anchor="e").grid(row=r, column=4, padx=4)
            ttk.Button(self.gf, text="x", width=2, command=lambda c=c: self.remove_custom(c)).grid(row=r, column=5, sticky="w")
            r += 1

    def _pipe(self, name):
        return pipe_rate(name, num(self.kg.get()))

    def _own(self, name):
        v = self.pipe_vars.get(name)
        return num(v.get()) if v is not None and v.get().strip() else None

    def _how(self, name, how):
        pr = self._pipe(name)
        if pipe_kg_ft(name) is None:
            return how
        own = self._own(name)
        kgtxt = (f"{pr[0]:.3f} kg/ft x {num(self.kg.get()):g} = {pr[1]:.2f}/ft, rounded up to {pr[2]:g}" if pr
                 else "no rate per kg")
        if own is not None:
            return f"{how}; your rate {own:g}/ft (kg rate would give {pr[2]:g})" if pr else f"{how}; your rate {own:g}/ft"
        return f"{how}; {kgtxt}"

    def _rate(self, name):
        if pipe_kg_ft(name) is not None:
            own = self._own(name)
            if own is not None:
                return own
            pr = self._pipe(name)
            return pr[2] if pr else None
        v = self.vars.get(name)
        return num(v.get()) if v is not None else None

    def refresh(self):
        for name, (rv, hv, how) in self.pipe_rows.items():
            pr = self._pipe(name)
            rv.set(f"{pr[2]:,.0f}" if pr else "")     # grey: what the kg rate gives
            hv.set(self._how(name, how))
        panel = roof = other = 0.0
        missing = []
        for name, uom, qty, how, av in self.meta:
            rate = self._rate(name)
            if rate is None:
                av.set("")
                missing.append(name)
                continue
            amt = qty * rate
            av.set(f"{amt:,.0f}")
            if name.startswith("Wall Panel"):
                panel += amt
            elif name.startswith("Roof Panel"):
                roof += amt
            else:
                other += amt
        for c in self.custom:
            q, rt = num(c["qty"].get()), num(c["rate"].get())
            if "amt" not in c:
                continue
            if q is not None and rt is not None:
                c["amt"].set(f"{q * rt:,.0f}")
                other += q * rt
            else:
                c["amt"].set("")
                if c["name"].get().strip():
                    missing.append(c["name"].get().strip())
        self.cost = dict(panel=panel, roof=roof, other=other, missing=missing)
        self.tot.configure(text=f"Wall panels: {panel:,.0f}     Roof panels: {roof:,.0f}     "
                                f"Everything else: {other:,.0f}     TOTAL: {panel + roof + other:,.0f}")
        quote = getattr(self.app, "quote", None)
        if quote is not None:
            quote.refresh()

    def export(self):
        out = []
        for name, uom, qty, how, av in self.meta:
            rate = self._rate(name)
            out.append([name, uom, qty, nice(rate) if rate is not None else "",
                        nice(qty * rate) if rate is not None else "", self._how(name, how)])
        for c in self.custom:
            if not c["name"].get().strip():
                continue
            q, rt = num(c["qty"].get()), num(c["rate"].get())
            out.append([c["name"].get().strip(), c["uom"].get().strip(), nice(q) if q is not None else "",
                        nice(rt) if rt is not None else "",
                        nice(q * rt) if q is not None and rt is not None else "", "added by hand"])
        return out

QUOTE_MARGIN = 20          # %, default profit margin on the total cost (typed per job)
QUOTE_ROUND = 50           # rate per sq ft rounded up to this


class QuoteTab(ttk.Frame):
    """Internal costing, never shown to the customer: materials at cost from the Rates tab, misc items charged
    per sq ft of floor, a profit margin on the total cost, and the rate per sq ft (rounded up to 50)."""

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.misc = []                  # rows: dict(name=StringVar, rate=StringVar, amt=StringVar)
        self.margin = tk.StringVar(value=str(QUOTE_MARGIN))
        self.margin.trace_add("write", lambda *a: self.refresh())
        self.amode = tk.StringVar(value=app.rates.qcfg.get("area_mode", "floor"))
        self.amode.trace_add("write", lambda *a: self._amode())
        self.result = {}                # last figures, used by the PDF dialog
        top = ttk.Frame(self, padding=(8, 6))
        top.pack(fill="x")
        ttk.Label(top, text="Quotation (internal only: never printed for the customer)",
                  font=("Segoe UI", 11, "bold"), foreground="#1f3b57").pack(side="left")
        self.sumv = tk.StringVar()
        ttk.Label(self, textvariable=self.sumv, font=("Segoe UI", 10, "bold"), foreground="#2b8a3e").pack(
            anchor="w", padx=8, pady=(0, 4))
        wrap = ttk.Frame(self)
        wrap.pack(fill="both", expand=True)
        self.cvs = tk.Canvas(wrap, highlightthickness=0, bg="white")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.cvs.yview)
        self.cvs.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.cvs.pack(side="left", fill="both", expand=True)
        self.gf = tk.Frame(self.cvs, bg="white", padx=10, pady=6)
        self.cvs.create_window((0, 0), window=self.gf, anchor="nw")
        self.gf.bind("<Configure>", lambda e: self.cvs.configure(scrollregion=self.cvs.bbox("all")))
        self.cvs.bind("<Enter>", lambda e: self.cvs.bind_all("<MouseWheel>", lambda ev: self.cvs.yview_scroll(-1 * (ev.delta // 120), "units")))
        self.cvs.bind("<Leave>", lambda e: self.cvs.unbind_all("<MouseWheel>"))
        for c in app.rates.misc_saved:
            self._mk(c)
        self.lab = {}
        self.rebuild()

    def _amode(self):
        self.app.rates.qcfg["area_mode"] = self.amode.get()
        self.app.rates.save()
        self.refresh()

    # ---- misc rows
    def _mk(self, c):
        row = dict(name=tk.StringVar(value=c.get("name", "")), rate=tk.StringVar(value=c.get("rate", "")),
                   amt=tk.StringVar())
        for k in ("name", "rate"):
            row[k].trace_add("write", lambda *a: (self.refresh(), self.app.rates.save()))
        self.misc.append(row)
        return row

    def misc_data(self):
        return [dict(name=r["name"].get(), rate=r["rate"].get()) for r in self.misc]

    def add_misc(self):
        self._mk({"name": "", "rate": ""})
        self.rebuild()
        self.app.rates.save()

    def remove_misc(self, row):
        self.misc.remove(row)
        self.rebuild()
        self.app.rates.save()

    # ---- layout
    def rebuild(self):
        for w in self.gf.winfo_children():
            w.destroy()
        g, bg = self.gf, "white"
        B, N, S_ = ("Segoe UI", 9, "bold"), ("Segoe UI", 9), ("Segoe UI", 8)
        self.lab = {}
        r = 0

        def head(text, hint=""):
            nonlocal r
            tk.Label(g, text=text, font=("Segoe UI", 10, "bold"), fg="#1f3b57", bg="#e8eef6", anchor="w").grid(
                row=r, column=0, columnspan=4, sticky="ew", pady=(10, 2))
            r += 1
            if hint:
                tk.Label(g, text=hint, font=S_, fg="#777", bg=bg, anchor="w").grid(row=r, column=0, columnspan=4, sticky="w")
                r += 1

        def line(key, text, bold=False, colour="#333"):
            nonlocal r
            tk.Label(g, text=text, font=B if bold else N, fg=colour, bg=bg, anchor="w").grid(row=r, column=0, columnspan=2, sticky="w")
            v = tk.StringVar()
            tk.Label(g, textvariable=v, font=B if bold else N, fg=colour, bg=bg, anchor="e", width=16).grid(row=r, column=2, sticky="e")
            h = tk.StringVar()
            tk.Label(g, textvariable=h, font=S_, fg="#777", bg=bg, anchor="w").grid(row=r, column=3, sticky="w", padx=(12, 0))
            self.lab[key] = (v, h)
            r += 1

        head("1. Materials at cost", "From the Rates tab (rates you typed, pipes from the weight, items you added).")
        line("panel", "Wall panels")
        line("roof", "Roof panels")
        line("other", "Everything else (channels, tubes, trim, fabrication, transport, door accessories, added items)")
        line("mat", "Materials total", bold=True)
        self.miss = tk.StringVar()
        tk.Label(g, textvariable=self.miss, font=S_, fg="#c0392b", bg=bg, anchor="w", justify="left", wraplength=760).grid(
            row=r, column=0, columnspan=4, sticky="w")
        r += 1
        head("2. Misc items, charged per sq ft", "Amount = rate per sq ft x the area chosen in 4 (floor or projected). "
                                                 "Names and rates are saved.")
        for c in self.misc:
            tk.Entry(g, textvariable=c["name"], width=34).grid(row=r, column=0, sticky="w", pady=1)
            fr = tk.Frame(g, bg=bg)
            fr.grid(row=r, column=1, sticky="w")
            tk.Entry(fr, textvariable=c["rate"], width=8, justify="right", bg="#fff4c2").pack(side="left", padx=(6, 2))
            tk.Label(fr, text="per sq ft", font=S_, fg="#777", bg=bg).pack(side="left")
            tk.Label(g, textvariable=c["amt"], font=N, bg=bg, anchor="e", width=16).grid(row=r, column=2, sticky="e")
            ttk.Button(g, text="x", width=2, command=lambda c=c: self.remove_misc(c)).grid(row=r, column=3, sticky="w", padx=(12, 0))
            r += 1
        ttk.Button(g, text="Add misc item", command=self.add_misc).grid(row=r, column=0, sticky="w", pady=(2, 0))
        r += 1
        line("misc", "Misc total", bold=True)
        head("3. Total cost and profit")
        line("cost", "Total cost (materials + misc)", bold=True)
        tk.Label(g, text="Profit margin (% of total cost)", font=N, bg=bg, anchor="w").grid(row=r, column=0, sticky="w")
        tk.Entry(g, textvariable=self.margin, width=8, justify="right", bg="#e8f4ff").grid(row=r, column=1, sticky="w", padx=6)
        tk.Label(g, text=f"default {QUOTE_MARGIN}%, this job only", font=S_, fg="#777", bg=bg).grid(
            row=r, column=3, sticky="w", padx=(12, 0))
        r += 1
        line("profit", "Profit")
        line("price", "Quoted price (cost + profit)", bold=True)
        head("4. Rate for the customer", "Rate = quoted price / area, "
             f"rounded up to the nearest {QUOTE_ROUND}. The area choice is for the quotation only; materials do not change.")
        fr = tk.Frame(g, bg=bg)
        fr.grid(row=r, column=0, columnspan=4, sticky="w", pady=(0, 2))
        tk.Label(fr, text="Area for the rate:", font=B, bg=bg).pack(side="left", padx=(0, 8))
        for val, txt in (("floor", "Floor area (length x span)"), ("projected", "Projected area (roof plan, overhang included)")):
            tk.Radiobutton(fr, text=txt, variable=self.amode, value=val, bg=bg, font=N, activebackground=bg).pack(side="left", padx=(0, 10))
        r += 1
        line("area", "Area (sq ft)")
        line("exact", "Rate per sq ft before rounding")
        line("rate", f"Rate per sq ft (rounded up to {QUOTE_ROUND})", bold=True, colour="#1f3b57")
        line("est", "Estimated total (area x rate)", bold=True, colour="#1f3b57")
        self.refresh()

    # ---- figures
    def refresh(self):
        if not self.lab:
            return
        lay = self.app.layout
        mode = self.amode.get()
        area = quote_area(lay, mode) if lay else 0.0
        c = self.app.rates.cost
        mat = c["panel"] + c["roof"] + c["other"]
        misc = 0.0
        for row in self.misc:
            rt = num(row["rate"].get())
            if rt is None:
                row["amt"].set("")
                continue
            row["amt"].set(f"{rt * area:,.0f}")
            misc += rt * area
        cost = mat + misc
        mg = num(self.margin.get())
        mg = QUOTE_MARGIN if mg is None else mg
        profit = cost * mg / 100
        price = cost + profit
        exact = price / area if area > 0 else 0.0
        rate = ceil_to(exact, QUOTE_ROUND) if exact > 0 else 0
        est = area * rate
        self.result = dict(area=area, cost=cost, margin=mg, price=price, rate=rate, est=est, area_mode=mode)

        def put(k, v, h=""):
            self.lab[k][0].set(v)
            self.lab[k][1].set(h)
        put("panel", f"{c['panel']:,.0f}")
        put("roof", f"{c['roof']:,.0f}")
        put("other", f"{c['other']:,.0f}")
        put("mat", f"{mat:,.0f}")
        put("misc", f"{misc:,.0f}", f"{len(self.misc)} item(s) x {area:,.0f} sq ft")
        put("cost", f"{cost:,.0f}")
        put("profit", f"{profit:,.0f}", f"{mg:g}% of {cost:,.0f}")
        put("price", f"{price:,.0f}")
        put("area", f"{area:,.2f}".rstrip("0").rstrip("."),
            f"{AREA_MODES[mode]}: {area_how(lay, mode)}" if lay else "enter the room first")
        put("exact", f"{exact:,.2f}", f"{price:,.0f} / {area:,.0f}" if area else "")
        put("rate", f"{rate:,.0f}")
        put("est", f"{est:,.0f}", f"{est - price:+,.0f} against the quoted price, from rounding" if area else "")
        self.sumv.set(f"Cost {cost:,.0f}   Price {price:,.0f}   Rate {rate:,.0f} per sq ft   Estimate {est:,.0f}")
        miss = c.get("missing", [])
        self.miss.set(f"No rate yet for {len(miss)} item(s), counted as 0: " + ", ".join(miss) if miss else "")


def spec_off(key, lay):
    """The saved spec text does not fit this job: doors without an EPS panel door (the spec is the bent frame),
    windows that are all supplied aluminium / PVC (no frame is mentioned then)."""
    if key == "doors":
        return not any(d["type"] == "panel" for d in lay["doors"])
    if key == "windows":
        return all(w.get("make") for w in lay["windows"])
    return False


def room_points(p, lay):
    """What the app works out for each point of the quotation: [(key, text)]; points with nothing are left out."""
    out = []
    L, S = lay["L"], lay["S"]
    if lay.get("area_mode") == "projected":
        out.append(("size", f"{fmt(L)} long x {fmt(S)} wide, projected area {nice(quote_area(lay, 'projected')):,} sq ft "
                            f"(roof plan, overhang included)"))
    else:
        out.append(("size", f"{fmt(L)} long x {fmt(S)} wide, covered area {nice(L * S):,} sq ft"))
    wt = lay["wall_types"]
    sides = [k for k in ("front", "back", "left", "right") if wt.get(k, "panel") == "panel"]
    if sides:
        where = "all four sides" if len(sides) == 4 else (", ".join(sides[:-1]) + " and " + sides[-1] if len(sides) > 1
                                                          else sides[0]) + " side" + ("s" if len(sides) > 1 else "")
        out.append(("walls", f'{lay["t"]:g}" EPS sandwich panels, {where}, {fmt(lay["eave"])} at the eaves'))
    roof = "gable" if lay["gable"] else "single slope"
    out.append(("roof", f'{lay["tr"]:g}" EPS roof panels, {roof}, ridge {fmt(lay["ridge"])}, {fmt(lay["ov"])} overhang'))
    out.append(("structure", f"{lay['n_cols']} columns {lay['tube']:g}x{lay['tube']:g} x {p.get('col_mm', 1.5):g} mm pipe, "
                             f"{lay['n_truss']} trusses {lay['truss_lbl']} tube, {lay['n_purlins']} purlins "
                             f"{lay['purlin_lbl']}" + ("" if lay.get("purlin_c") else " tube")))
    if lay["parts"]:
        n_ = len(lay["parts"])
        out.append(("partition", f'{n_} no., {lay["tp"]:g}" EPS panel, at ' +
                    ", ".join(fmt(x) for x in lay["parts"]) + " from the left"))
    ds = {}
    for d in lay["doors"]:
        kind = (("two-leaf" if d["leaves"] == 2 else "single leaf") if d["type"] == "panel" else
                {"alu": "aluminium door", "pvc": "PVC door"}[d["make"]] if d.get("make") else "opening with C channel frame")
        key = f"{fmt(d['w'])} x {fmt(d['h'])} {kind}"
        ds[key] = ds.get(key, 0) + 1
    if ds:
        out.append(("doors", ", ".join(f"{n_} no{'s' if n_ > 1 else ''}. {k}" for k, n_ in ds.items())
                    + (", EPS panel doors" if any(d["type"] == "panel" for d in lay["doors"]) else "")))
    ws = {}
    for w in lay["windows"]:
        key = f"{fmt(w['w'])} x {fmt(w['h'])} " + ({"alu": "aluminium window", "pvc": "PVC window"}.get(w.get("make")) or "window frame")
        ws[key] = ws.get(key, 0) + 1
    if ws:
        out.append(("windows", ", ".join(f"{n_} no{'s' if n_ > 1 else ''}. {k}" for k, n_ in ws.items())))
    fin_ = ["end channel on roof edges"] + (["ridge caps"] if lay["gable"] else []) + \
        (["rain gutter"] if lay.get("gutter") else []) + ["screws and caps"]
    out.append(("finishing", ", ".join(fin_)))
    return out


class PdfOptions(tk.Toplevel):
    """Ask what goes into the PDF: quotation (letterhead), drawings, material list (no prices),
    price summary (estimate box). The quotation settings are saved; the job fields are remembered while open."""

    def __init__(self, app, rate, area, defaults):
        super().__init__(app)
        self.title("What goes into the PDF")
        self.transient(app)
        self.resizable(False, False)
        self.app, self.result, self.area = app, None, area
        d, cfg = defaults, app.rates.qcfg
        SV = tk.StringVar
        self.qt, self.dw = tk.BooleanVar(value=d.get("quote", False)), tk.BooleanVar(value=d.get("drawings", True))
        self.ml, self.ps = tk.BooleanVar(value=d.get("materials", True)), tk.BooleanVar(value=d.get("price", False))
        self.rl = tk.BooleanVar(value=d.get("room_line", True))      # quotation line 1: the room, area x rate
        self.area_label = AREA_MODES.get(d.get("area_mode", "floor"), "Floor area")
        self.rate = SV(value=f"{rate:g}" if rate else "")
        today = datetime.date.today()
        self.f = {k: SV(value=d.get(k, v)) for k, v in
                  (("to", ""), ("att", ""), ("project", ""), ("date", f"{today.day}-{today:%b-%y}"),
                   ("heading", ""), ("sub", "Supply and installation, complete as below"))}
        self.f["heading"].set(d["heading"])
        self.c = {k: SV(value=cfg[k]) for k in ("phone", "email", "prep_name", "prep_desig", "prep_mob", "validity",
                                                "completion", "exclusions", "tax", "bank")}
        outer = ttk.Frame(self, padding=10)
        outer.pack(fill="both")
        L_ = ttk.Frame(outer)
        L_.grid(row=0, column=0, sticky="nw", padx=(0, 12))
        R_ = ttk.LabelFrame(outer, text="Quotation page (saved for the next job unless marked 'this job')", padding=6)
        R_.grid(row=0, column=1, sticky="nw")
        self.qf = R_
        r = 0
        ttk.Label(L_, text="Tick what to include. Costs, margin, misc items and\nmaterial rates are never printed.",
                  foreground="#555").grid(row=r, column=0, columnspan=2, sticky="w", pady=(0, 6))
        r += 1
        self.cb_ps = None
        for var, txt in ((self.qt, "Quotation (your letterhead, page 1)"),
                         (self.dw, "Drawings (plan, roof, walls, cross section)"),
                         (self.ml, "Material list (installer list, no prices)"),
                         (self.ps, "Price summary box (not used with the quotation)")):
            cb = ttk.Checkbutton(L_, text=txt, variable=var, command=self._show)
            cb.grid(row=r, column=0, columnspan=2, sticky="w")
            if var is self.ps:
                self.cb_ps = cb
            r += 1
        ttk.Separator(L_).grid(row=r, column=0, columnspan=2, sticky="ew", pady=6)
        r += 1
        self.cb_rl = ttk.Checkbutton(L_, text="Room line on the quotation (line 1: area x rate, with the room points)",
                                     variable=self.rl, command=self._show)
        self.cb_rl.grid(row=r, column=0, columnspan=2, sticky="w")
        r += 1
        ttk.Label(L_, text="Untick to quote only the extra lines you type on the right.", foreground="#777").grid(
            row=r, column=0, columnspan=2, sticky="w")
        r += 1
        ttk.Label(L_, text=f"{self.area_label} (sq ft)").grid(row=r, column=0, sticky="w")
        ttk.Label(L_, text=f"{area:,.2f}".rstrip("0").rstrip(".")).grid(row=r, column=1, sticky="w")
        r += 1
        ttk.Label(L_, text="Rate per sq ft").grid(row=r, column=0, sticky="w")
        self.rent = tk.Entry(L_, textvariable=self.rate, width=10, justify="right", bg="#fff4c2")
        self.rent.grid(row=r, column=1, sticky="w")
        r += 1
        ttk.Label(L_, text="from the Quotation tab; you can change it", foreground="#777").grid(row=r, column=0, columnspan=2, sticky="w")
        r += 1
        ttk.Label(L_, text="Estimated total").grid(row=r, column=0, sticky="w")
        self.est = ttk.Label(L_, text="", font=("Segoe UI", 9, "bold"))
        self.est.grid(row=r, column=1, sticky="w")
        r += 1
        ttk.Label(L_, text="This job", font=("Segoe UI", 9, "bold")).grid(row=r, column=0, sticky="w", pady=(10, 2))
        r += 1
        self.jobw = []
        for k, lab in (("to", "To"), ("att", "Att"), ("project", "Project"), ("date", "Date"),
                       ("heading", "Line 1 heading"), ("sub", "Line 1 sub-line")):
            ttk.Label(L_, text=lab).grid(row=r, column=0, sticky="w")
            e = tk.Entry(L_, textvariable=self.f[k], width=32)
            e.grid(row=r, column=1, sticky="w", pady=1)
            self.jobw.append(e)
            r += 1
        bt = ttk.Frame(L_)
        bt.grid(row=r, column=0, columnspan=2, sticky="w", pady=(14, 0))
        ttk.Button(bt, text="Save PDF", command=self.ok).pack(side="left", padx=(0, 4))
        ttk.Button(bt, text="Cancel", command=self.destroy).pack(side="left")
        # ---- right: points, extra lines, terms, prepared by
        q, qr = R_, 0
        ttk.Label(q, text="Room points (a, b, c ...): untick to leave a point out. Worked out = this job; "
                          "Spec = your saved text.", foreground="#777").grid(row=qr, column=0, columnspan=4, sticky="w")
        qr += 1
        ttk.Label(q, text="Worked out by the app (this job)", foreground="#777").grid(row=qr, column=1, sticky="w")
        ttk.Label(q, text="Spec (saved)", foreground="#777").grid(row=qr, column=2, columnspan=2, sticky="w")
        qr += 1
        self.points, self.pw = [], {}
        self.spec_off = set(d.get("spec_off", ()))       # spec text kept but not printed for these points
        auto = dict(d["points"])
        for key, lab in QUOTE_POINTS:
            if key not in auto:
                continue
            on = tk.BooleanVar(value=True)
            av, sv = SV(value=auto[key]), SV(value=cfg["spec"].get(key, ""))
            off_ = key in d.get("spec_off", ())
            w1 = ttk.Checkbutton(q, text=lab, variable=on)
            w1.grid(row=qr, column=0, sticky="w")
            w2 = tk.Entry(q, textvariable=av, width=38)
            w2.grid(row=qr, column=1, sticky="w", pady=1, padx=2)
            w3 = tk.Entry(q, textvariable=sv, width=34, bg="#fff4c2", state="disabled" if off_ else "normal")
            w3.grid(row=qr, column=2, columnspan=2, sticky="w", padx=2)
            self.pw[key] = [w1, w2, w3]
            self.points.append((key, lab, on, av, sv))
            qr += 1
        ttk.Label(q, text="Extra priced lines (this job; blank sqft = lump sum)", foreground="#777").grid(
            row=qr, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Label(q, text="Sqft", foreground="#777").grid(row=qr, column=2, sticky="w", pady=(6, 0))
        ttk.Label(q, text="Rate", foreground="#777").grid(row=qr, column=3, sticky="w", pady=(6, 0))
        qr += 1
        self.extra = []
        self.xf = ttk.Frame(q)                       # the extra lines; "Add line" adds one more
        self.xf.grid(row=qr, column=0, columnspan=4, sticky="w")
        qr += 1
        old = [tuple(v) for v in d.get("extra", []) if any(str(x).strip() for x in v)]
        for i in range(max(3, len(old))):
            self.add_line(old[i] if i < len(old) else ("", "", ""))
        self.addb = ttk.Button(q, text="Add line", command=self.add_line)
        self.addb.grid(row=qr, column=0, sticky="w", pady=(2, 0))
        qr += 1
        ttk.Label(q, text="Terms (numbered on the quotation; blank lines are left out)", foreground="#777").grid(
            row=qr, column=0, columnspan=4, sticky="w", pady=(6, 0))
        qr += 1
        ttk.Label(q, text="Payment notes").grid(row=qr, column=0, sticky="nw")
        self.notes = tk.Text(q, width=62, height=2, wrap="word", font=("Segoe UI", 9))
        self.notes.insert("1.0", cfg["notes"])
        self.notes.grid(row=qr, column=1, columnspan=3, sticky="w", pady=1)
        qr += 1
        for k, lab in (("validity", "Validity"), ("completion", "Completion time"), ("exclusions", "Exclusions"),
                       ("tax", "Tax / GST"), ("bank", "Bank details")):
            ttk.Label(q, text=lab).grid(row=qr, column=0, sticky="w")
            tk.Entry(q, textvariable=self.c[k], width=72).grid(row=qr, column=1, columnspan=3, sticky="w", pady=1)
            qr += 1
        ttk.Label(q, text="Prepared by").grid(row=qr, column=0, sticky="w", pady=(6, 0))
        pf = ttk.Frame(q)
        pf.grid(row=qr, column=1, columnspan=3, sticky="w", pady=(6, 0))
        for k, lab, w_ in (("prep_name", "Name", 22), ("prep_desig", "Designation", 20), ("prep_mob", "Mobile", 14)):
            ttk.Label(pf, text=lab).pack(side="left", padx=(0, 3))
            tk.Entry(pf, textvariable=self.c[k], width=w_).pack(side="left", padx=(0, 10))
        qr += 1
        ttk.Label(q, text="Company phone").grid(row=qr, column=0, sticky="w")
        tk.Entry(q, textvariable=self.c["phone"], width=20).grid(row=qr, column=1, sticky="w", pady=1)
        ttk.Label(q, text="printed in the letterhead and the footer", foreground="#777").grid(row=qr, column=2, columnspan=2, sticky="w")
        qr += 1
        ttk.Label(q, text="Company email").grid(row=qr, column=0, sticky="w")
        tk.Entry(q, textvariable=self.c["email"], width=32).grid(row=qr, column=1, sticky="w", pady=1)
        self.rate.trace_add("write", lambda *a: self._show())
        self.bind("<Escape>", lambda e: self.destroy())
        self._show()

    def add_line(self, vals=("", "", "")):
        row = [tk.StringVar(value=v) for v in vals]
        k = len(self.extra)
        tk.Entry(self.xf, textvariable=row[0], width=66).grid(row=k, column=0, sticky="w", pady=1)
        tk.Entry(self.xf, textvariable=row[1], width=9, justify="right").grid(row=k, column=1, sticky="w", padx=2)
        tk.Entry(self.xf, textvariable=row[2], width=9, justify="right").grid(row=k, column=2, sticky="w", padx=2)
        self.extra.append(row)

    def _all(self, w):
        for c in w.winfo_children():
            yield c
            yield from self._all(c)

    def _show(self):
        qon = self.qt.get()
        if qon:
            self.ps.set(False)
        self.cb_ps.configure(state="disabled" if qon else "normal")
        self.cb_rl.configure(state="normal" if qon else "disabled")
        on = self.ps.get() or (qon and self.rl.get())
        self.rent.configure(state="normal" if on else "disabled")
        rt = num(self.rate.get())
        self.est.configure(text=f"{self.area * rt:,.0f}" if (rt is not None and on) else "")
        st = "normal" if qon else "disabled"
        for w in list(self._all(self.qf)) + self.jobw:
            try:
                w.configure(state=st)
            except tk.TclError:
                pass
        if qon and not self.rl.get():                 # no room line: no room points either
            for key, lab, on_, av, sv in self.points:
                for w in self.pw.get(key, []):
                    w.configure(state="disabled")

    def ok(self):
        if not (self.qt.get() or self.dw.get() or self.ml.get() or self.ps.get()):
            messagebox.showinfo("Nothing ticked", "Tick at least one thing to put in the PDF.", parent=self)
            return
        rt = num(self.rate.get())
        room_line = self.rl.get() or not self.qt.get()
        if (self.ps.get() or (self.qt.get() and room_line)) and (rt is None or rt <= 0):
            messagebox.showinfo("Rate missing", "Type the rate per sq ft.", parent=self)
            return
        extra = []
        for row in self.extra:
            dsc, sq, rr = (v.get().strip() for v in row)
            if not dsc and not rr:
                continue
            if (sq and num(sq) is None) or (rr and num(rr) is None):
                messagebox.showinfo("Extra line", f"Sqft and rate must be numbers: '{dsc}'.", parent=self)
                return
            extra.append((dsc, num(sq) if sq else None, num(rr) if rr else None))
        if self.qt.get() and not room_line and not extra:
            messagebox.showinfo("No lines", "Without the room line, type at least one extra line.", parent=self)
            return
        cfg = self.app.rates.qcfg
        notes = self.notes.get("1.0", "end").rstrip()
        if self.qt.get():                                   # keep the quotation settings for the next job
            cfg.update({k: v.get().strip() for k, v in self.c.items()})
            cfg["notes"] = notes
            for key, lab, on, av, sv in self.points:
                cfg["spec"][key] = sv.get().strip()
            self.app.rates.save()
        points = []
        for key, lab, on, av, sv in self.points:
            if on.get() and room_line:
                txt = ", ".join(x for x in (av.get().strip(), "" if key in self.spec_off else sv.get().strip()) if x)
                if txt:
                    points.append((lab, txt))
        terms = [ln.strip() for ln in notes.splitlines() if ln.strip()]
        terms += [cfg[k] for k in ("validity", "completion", "exclusions", "tax") if cfg[k].strip()]
        if cfg["bank"].strip():
            terms.append("Bank details: " + cfg["bank"].strip())
        g = {k: v.get().strip() for k, v in self.f.items()}
        self.result = dict(quote=self.qt.get(), drawings=self.dw.get(), materials=self.ml.get(),
                           price=self.ps.get() and not self.qt.get(), rate=rt or 0.0, extra=extra, room_line=room_line,
                           points=points, terms=terms, cfg=dict(cfg), **g,
                           extra_raw=[tuple(v.get() for v in row) for row in self.extra])
        self.destroy()


QC_DARK, QC_BLUE = (0.106, 0.369, 0.525), (0.059, 0.541, 0.769)
QC_LIGHT, QC_BOX, QC_GRID = (0.933, 0.961, 0.98), (0.608, 0.714, 0.784), (0.35, 0.35, 0.35)


def draw_quotation(q, measure):
    """The quotation in the improved layout (A4 portrait). Returns its pages; each page has .page_xy, where
    the caller writes "Page n of N". q: to, att, project, date, heading, sub, area, rate, points [(label, text)],
    extra [(desc, sqft or None, rate)], terms [text], cfg (phone, prep_name, prep_desig, prep_mob).
    measure(text, size, bold) -> width in points (Helvetica)."""
    W, H = QUOTE_W, QUOTE_H
    X0, X1 = 48.0, W - 48.0
    items = q.get("items")                              # material quotation: (name, uom, qty, rate) lines, no room line
    if items:
        cols = (("uom", "UoM"), ("sq", "Qty"), ("rt", "Rate"))
        cx = [X0, 72.0, X1 - 210.0, X1 - 164.0, X1 - 118.0, X1 - 76.0, X1]   # SR# | DESCRIPTION | UoM | Qty | Rate | Amount
    else:
        cols = (("sq", "Sqft"), ("rt", "Rate"))
        cx = [X0, 72.0, X1 - 164.0, X1 - 118.0, X1 - 76.0, X1]   # SR# | DESCRIPTION | Sqft | Rate | Amount
    BOT = H - 64.0                                      # rows and boxes stay above the footer
    cfg = q["cfg"]
    blk, grey, white = (0, 0, 0), (0.3, 0.3, 0.3), (1, 1, 1)
    pages = []

    def new_page(first):
        pg = PdfPage(W, H)
        pages.append(pg)
        lw, lh = LOGO_SIZE
        if first:
            pg.image(X0, 30, 250, 250 * lh / lw, "Logo")
            yy = 42
            for ln in COMPANY["address"]:
                t(pg, X1, yy, ln, 8.5, al="r", rgb=grey)
                yy += 11.5
            t(pg, X1, yy, f"Mob: {fmt_phone(cfg['phone'])}", 8.5, True, "r", grey)
            t(pg, X1, yy + 11.5, f"E-mail: {cfg.get('email', COMPANY['email'])}", 8.5, True, "r", grey)
            band = 84
        else:
            pg.image(X0, 26, 150, 150 * lh / lw, "Logo")
            band = 56
        pg.rect(X0, band, X1 - X0, 3, QC_BLUE, QC_BLUE, 0.1)
        pg.line(X0, band + 6, X1, band + 6, 0.6, QC_BLUE)
        title_y = band + 30
        t(pg, X0, title_y, "QUOTATION" if first else "QUOTATION (continued)", 17 if first else 12, True, rgb=QC_DARK)
        pg.page_xy = (X1, title_y - 2)
        dw = measure("Page: 00 of 00", 9, False) + 8
        t(pg, X1 - dw - 8, title_y - 2, f"Date: {q['date']}", 9, al="r")
        foot = "  -  ".join(x for x in (COMPANY["name"], fmt_phone(cfg["phone"]), cfg.get("email", COMPANY["email"])) if x)
        pg.line(X0, H - 46, X1, H - 46, 0.6, QC_BLUE)
        t(pg, W / 2, H - 36, foot, 7.5, al="c", rgb=(0.4, 0.4, 0.4))
        return pg, title_y + 14

    def t(pg, x, y, s_, size=9, bold=False, al="l", rgb=blk):
        w_ = measure(s_, size, bold)
        x = x - w_ if al == "r" else (x - w_ / 2 if al == "c" else x)
        pg.text(x, y, s_, size, "F2" if bold else "F1", rgb)

    def wrap(s_, width, size=9, bold=False, first_bold=""):
        out, cur = [], first_bold
        for word in s_.split():
            nxt = (cur + " " + word).strip()
            if cur and measure(nxt, size, bold) > width:
                out.append(cur)
                cur = word
            else:
                cur = nxt
        return out + ([cur] if cur else []) or [""]

    def box(pg, x, y, w_, h_, label, lines):
        pg.rect(x, y, w_, h_, white, QC_BOX, 0.8)
        t(pg, x + 7, y + 12, label, 7.5, True, rgb=QC_DARK)
        yy = y + 25
        for lab_, val in lines:
            if lab_:
                t(pg, x + 7, yy, lab_, 9, True)
                t(pg, x + 9 + measure(lab_, 9, True), yy, val, 9)
            else:
                t(pg, x + 7, yy, val, 9)
            yy += 12.5

    # ---- page 1 header boxes
    pg, y = new_page(True)
    left = [("", q["to"])] + ([("Att: ", q["att"])] if q["att"] else []) + \
           ([("Project: ", q["project"])] if q["project"] else [])
    prep = [("", x) for x in (prep_name(cfg), cfg.get("prep_desig", ""))
            if x] + ([("Mob: ", fmt_phone(cfg["prep_mob"]))] if cfg.get("prep_mob") else [])
    bh = 30 + 12.5 * max(len(left), len(prep), 1)
    pw = 175
    box(pg, X0, y, X1 - X0 - pw - 10, bh, "TO", left)
    box(pg, X1 - pw, y, pw, bh, "PREPARED BY", prep)
    y += bh + 12

    # ---- table rows
    def head_row(pg, y):
        pg.rect(X0, y, X1 - X0, 16, QC_DARK, QC_DARK, 0.5)
        t(pg, (cx[0] + cx[1]) / 2, y + 11.5, "SR#", 8.5, True, "c", white)
        t(pg, cx[1] + 4, y + 11.5, "DESCRIPTION", 8.5, True, rgb=white)
        for c_, lab in [(2 + i_, lb) for i_, (k_, lb) in enumerate(cols)] + [(len(cx) - 2, "Amount (PKR)")]:
            t(pg, (cx[c_] + cx[c_ + 1]) / 2, y + 11.5, lab, 8.5, True, "c", white)
        return y + 16

    rows = []
    room = q.get("room_line", True) and not items  # line 1: the room, area x rate, with the room points
    total = q["area"] * q["rate"] if room else 0.0
    dwid = cx[2] - cx[1] - 8
    l1 = [(ln, True) for ln in wrap(q["heading"], dwid, 9, True)] + \
         [(ln, False) for ln in (wrap(q["sub"], dwid, 8.5) if q["sub"] else [])]
    if room:
        rows.append(dict(sr="1", lines=l1, fill=QC_LIGHT, sq=f"{nice(q['area']):,}", rt=f"{nice(q['rate']):,}",
                         amt=f"{total:,.0f}"))
    for k, (lab, txt) in enumerate(q["points"] if room else []):
        wl = wrap(txt, dwid - measure(lab + ": ", 9, True) * 0, 9, first_bold="")
        # first line starts after the bold label: wrap again with the label width held back
        first_w = dwid - measure(lab + ": ", 9, True)
        words, ls, cur, lim = txt.split(), [], "", first_w
        for word in words:
            nxt = (cur + " " + word).strip()
            if cur and measure(nxt, 9, False) > lim:
                ls.append(cur)
                cur, lim = word, dwid
            else:
                cur = nxt
        ls.append(cur)
        rows.append(dict(sr=chr(ord("a") + k), label=lab + ": ", lines=[(ln, False) for ln in ls]))
    for k, (nm, uom, qt, rr) in enumerate(items or []):
        amt = qt * rr if qt is not None and rr is not None else None
        total += amt or 0
        rows.append(dict(sr=str(k + 1), lines=[(ln, True) for ln in wrap(nm, dwid, 9, True)], uom=uom,
                         sq=f"{nice(qt):,}" if qt is not None else "", rt=f"{nice(rr):,}" if rr is not None else "\u2014",
                         amt=f"{amt:,.0f}" if amt is not None else "\u2014"))
    first_x = 2 if room else 1
    first_x = len(items) + 1 if items else first_x
    for k, (dsc, sq, rr) in enumerate(q["extra"]):
        amt = (sq * rr if sq is not None else rr) if rr is not None else 0
        total += amt
        rows.append(dict(sr=str(k + first_x), lines=[(ln, True) for ln in wrap(dsc, dwid, 9, True)],
                         sq=f"{nice(sq):,}" if sq is not None else "", rt=f"{nice(rr):,}" if rr is not None else "",
                         amt=f"{amt:,.0f}" if rr is not None else ""))
    y = head_row(pg, y)
    for row in rows:
        h_ = max(15, 4 + 11 * len(row["lines"]))
        if y + h_ > BOT:
            pg, y = new_page(False)
            y = head_row(pg, y)
        if row.get("fill"):
            pg.rect(X0, y, X1 - X0, h_, row["fill"], row["fill"], 0.1)
        for x in cx:
            pg.line(x, y, x, y + h_, 0.6, QC_GRID)
        pg.line(X0, y + h_, X1, y + h_, 0.6, QC_GRID)
        t(pg, (cx[0] + cx[1]) / 2, y + 11, row["sr"], 9, row["sr"].isdigit(), "c")
        for i_, (ln, bold) in enumerate(row["lines"]):
            xx = cx[1] + 4
            if i_ == 0 and row.get("label"):
                t(pg, xx, y + 11, row["label"], 9, True)
                xx += measure(row["label"], 9, True)
            t(pg, xx, y + 11 + 11 * i_, ln, 8.5 if (row.get("fill") and not bold) else 9, bold,
              rgb=grey if (row.get("fill") and not bold) else blk)
        mid = y + h_ / 2 + 3.5
        for c_, key in [(2 + i_, k_) for i_, (k_, lb) in enumerate(cols)]:
            if row.get(key):
                t(pg, (cx[c_] + cx[c_ + 1]) / 2, mid, row[key], 9, True, "c")
        if row.get("amt"):
            t(pg, X1 - 5, mid, row["amt"], 9, True, "r")
        y += h_
    # ---- total, terms, sign-off (moved to a new page together if they do not fit)
    term_lines = []
    for k, tx in enumerate(q["terms"], 1):
        for j, ln in enumerate(wrap(tx, X1 - X0 - 34, 9)):
            term_lines.append((f"{k}." if j == 0 else "", ln))
    th = (24 + 12.5 * len(term_lines)) if term_lines else 0
    need = 22 + (14 + th if th else 0) + 92
    if y + need > BOT:
        pg, y = new_page(False)
    pg.rect(X0, y, X1 - X0, 20, QC_DARK, QC_DARK, 0.5)
    t(pg, cx[-2] - 6, y + 14, "TOTAL (PKR)", 10.5, True, "r", white)
    t(pg, X1 - 5, y + 14, f"{total:,.0f}", 10.5, True, "r", white)
    y += 20 + 14
    if term_lines:
        pg.rect(X0, y, X1 - X0, th, white, QC_BOX, 0.8)
        t(pg, X0 + 7, y + 12, "TERMS", 7.5, True, rgb=QC_DARK)
        yy = y + 25
        for nb, ln in term_lines:
            t(pg, X0 + 9, yy, nb, 9)
            t(pg, X0 + 24, yy, ln, 9)
            yy += 12.5
        y += th
    y += 30
    t(pg, X0, y, "Best Regards", 9, True)
    t(pg, X0, y + 13, COMPANY["sign"][0], 9)
    pg.line(X0, y + 46, X0 + 130, y + 46, 0.6, (0.3, 0.3, 0.3))
    t(pg, X0, y + 58, prep_name(cfg), 9, True)
    if cfg.get("prep_desig"):
        t(pg, X0, y + 70, cfg["prep_desig"], 9)
    return pages


_ONES = ("Zero One Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve Thirteen Fourteen Fifteen Sixteen "
         "Seventeen Eighteen Nineteen").split()
_TENS = "_ _ Twenty Thirty Forty Fifty Sixty Seventy Eighty Ninety".split()


def amount_words(n):
    """Whole rupees in words, the Pakistani way (thousand, lakh, crore): 'One Lakh Twenty Thousand'."""
    n = int(round(n))
    if n == 0:
        return "Zero"

    def below_1000(x):
        out = []
        if x >= 100:
            out.append(_ONES[x // 100] + " Hundred")
            x %= 100
        if x >= 20:
            out.append(_TENS[x // 10] + ("-" + _ONES[x % 10] if x % 10 else ""))
        elif x:
            out.append(_ONES[x])
        return " ".join(out)
    parts = []
    for size, name in ((10 ** 7, "Crore"), (10 ** 5, "Lakh"), (1000, "Thousand")):
        if n >= size:
            q_, n = divmod(n, size)
            parts.append((amount_words(q_) if q_ >= 1000 else below_1000(q_)) + " " + name)
    if n:
        parts.append(below_1000(n))
    return " ".join(parts)


def next_invoice_no(prefix, nxt, width=3):
    """'INV-' and '7' -> 'INV-007'. width = digits of the last number used (AAES/24/9 -> AAES/24/10)."""
    try:
        w = int(width) if str(width).strip() else 3
    except (TypeError, ValueError):
        w = 3
    try:
        return f"{prefix}{int(nxt):0{max(1, min(w, 9))}d}"
    except (TypeError, ValueError):
        return f"{prefix}{nxt}"


def draw_invoice(q, measure):
    """An invoice on the letterhead (A4 portrait), made by hand: any lines, not tied to a room.
    q: no, date, to, att, project, ref, lines [(desc, qty or None, uom, rate or None)], paid (or None),
    notes [text], cfg (phone, email, prep_name, prep_desig, prep_mob). Returns its pages; each has .page_xy."""
    W, H = QUOTE_W, QUOTE_H
    X0, X1 = 48.0, W - 48.0
    cx = [X0, 72.0, X1 - 212.0, X1 - 170.0, X1 - 128.0, X1 - 80.0, X1]   # SR# | DESCRIPTION | Qty | UOM | Rate | Amount
    BOT = H - 64.0
    cfg = q["cfg"]
    blk, grey, white = (0, 0, 0), (0.3, 0.3, 0.3), (1, 1, 1)
    pages = []

    def t(pg, x, y, s_, size=9, bold=False, al="l", rgb=blk):
        w_ = measure(s_, size, bold)
        x = x - w_ if al == "r" else (x - w_ / 2 if al == "c" else x)
        pg.text(x, y, s_, size, "F2" if bold else "F1", rgb)

    def wrap(s_, width, size=9, bold=False):
        out, cur = [], ""
        for word in str(s_).split():
            nxt = (cur + " " + word).strip()
            if cur and measure(nxt, size, bold) > width:
                out.append(cur)
                cur = word
            else:
                cur = nxt
        return out + ([cur] if cur else []) or [""]

    def new_page(first):
        pg = PdfPage(W, H)
        pages.append(pg)
        lw, lh = LOGO_SIZE
        if first:
            pg.image(X0, 30, 250, 250 * lh / lw, "Logo")
            yy = 42
            for ln in COMPANY["address"]:
                t(pg, X1, yy, ln, 8.5, al="r", rgb=grey)
                yy += 11.5
            t(pg, X1, yy, f"Mob: {fmt_phone(cfg['phone'])}", 8.5, True, "r", grey)
            t(pg, X1, yy + 11.5, f"E-mail: {cfg.get('email', COMPANY['email'])}", 8.5, True, "r", grey)
            band = 84
        else:
            pg.image(X0, 26, 150, 150 * lh / lw, "Logo")
            band = 56
        pg.rect(X0, band, X1 - X0, 3, QC_BLUE, QC_BLUE, 0.1)
        pg.line(X0, band + 6, X1, band + 6, 0.6, QC_BLUE)
        title_y = band + 30
        t(pg, X0, title_y, "INVOICE" if first else "INVOICE (continued)", 17 if first else 12, True, rgb=QC_DARK)
        pg.page_xy = (X1, title_y - 2)
        dw = measure("Page: 00 of 00", 9, False) + 8
        t(pg, X1 - dw - 8, title_y - 2, f"Invoice No: {q['no']}", 9, True, al="r")
        foot = "  -  ".join(x for x in (COMPANY["name"], fmt_phone(cfg["phone"]), cfg.get("email", COMPANY["email"])) if x)
        pg.line(X0, H - 46, X1, H - 46, 0.6, QC_BLUE)
        t(pg, W / 2, H - 36, foot, 7.5, al="c", rgb=(0.4, 0.4, 0.4))
        return pg, title_y + 14

    def box(pg, x, y, w_, h_, label, lines):
        pg.rect(x, y, w_, h_, white, QC_BOX, 0.8)
        t(pg, x + 7, y + 12, label, 7.5, True, rgb=QC_DARK)
        yy = y + 25
        for lab_, val in lines:
            if lab_:
                t(pg, x + 7, yy, lab_, 9, True)
                t(pg, x + 9 + measure(lab_, 9, True), yy, val, 9)
            else:
                t(pg, x + 7, yy, val, 9)
            yy += 12.5

    pg, y = new_page(True)
    left = [("", q["to"])] + ([("Att: ", q["att"])] if q.get("att") else []) + \
           ([("Project: ", q["project"])] if q.get("project") else [])
    right = [("No: ", q["no"]), ("Date: ", q["date"])] + ([("Ref / PO: ", q["ref"])] if q.get("ref") else [])
    bh = 30 + 12.5 * max(len(left), len(right), 1)
    pw = 175
    box(pg, X0, y, X1 - X0 - pw - 10, bh, "BILL TO", left)
    box(pg, X1 - pw, y, pw, bh, "INVOICE", right)
    y += bh + 12

    def head_row(pg, y):
        pg.rect(X0, y, X1 - X0, 16, QC_DARK, QC_DARK, 0.5)
        t(pg, (cx[0] + cx[1]) / 2, y + 11.5, "SR#", 8.5, True, "c", white)
        t(pg, cx[1] + 4, y + 11.5, "DESCRIPTION", 8.5, True, rgb=white)
        for c_, lab in ((2, "Qty"), (3, "UOM"), (4, "Rate"), (5, "Amount (PKR)")):
            t(pg, (cx[c_] + cx[c_ + 1]) / 2, y + 11.5, lab, 8.5, True, "c", white)
        return y + 16

    total = 0.0
    dwid = cx[2] - cx[1] - 8
    y = head_row(pg, y)
    for k, (dsc, qty, uom, rate) in enumerate(q["lines"], 1):
        amt = (qty if qty is not None else 1) * rate if rate is not None else None
        total += amt or 0
        lines = wrap(dsc, dwid, 9)
        h_ = max(15, 4 + 11 * len(lines))
        if y + h_ > BOT:
            pg, y = new_page(False)
            y = head_row(pg, y)
        for x in cx:
            pg.line(x, y, x, y + h_, 0.6, QC_GRID)
        pg.line(X0, y + h_, X1, y + h_, 0.6, QC_GRID)
        t(pg, (cx[0] + cx[1]) / 2, y + 11, str(k), 9, False, "c")
        for i_, ln in enumerate(lines):
            t(pg, cx[1] + 4, y + 11 + 11 * i_, ln, 9)
        mid = y + h_ / 2 + 3.5
        for c_, val in ((2, f"{nice(qty):,}" if qty is not None else ""), (3, uom or ""),
                        (4, f"{nice(rate):,}" if rate is not None else "")):
            if val:
                t(pg, (cx[c_] + cx[c_ + 1]) / 2, mid, val, 9, False, "c")
        if amt is not None:
            t(pg, X1 - 5, mid, f"{amt:,.0f}", 9, True, "r")
        y += h_
    paid = q.get("paid")
    note_lines = []
    for k, tx in enumerate(q["notes"], 1):
        for j, ln in enumerate(wrap(tx, X1 - X0 - 34, 9)):
            note_lines.append((f"{k}." if j == 0 else "", ln))
    th = (24 + 12.5 * len(note_lines)) if note_lines else 0
    sums = [("TOTAL (PKR)", total)] + ([("Advance / paid", paid), ("BALANCE DUE (PKR)", total - paid)] if paid else [])
    need = 20 * len(sums) + 30 + (14 + th if th else 0) + 92
    if y + need > BOT:
        pg, y = new_page(False)
    for k, (lab, val) in enumerate(sums):
        dark = k == 0 or k == 2
        if dark:
            pg.rect(X0, y, X1 - X0, 20, QC_DARK, QC_DARK, 0.5)
        else:
            pg.rect(X0, y, X1 - X0, 20, QC_LIGHT, QC_GRID, 0.5)
        col = white if dark else blk
        t(pg, cx[5] - 6, y + 14, lab, 10.5 if dark else 9.5, True, "r", col)
        t(pg, X1 - 5, y + 14, f"{val:,.0f}", 10.5 if dark else 9.5, True, "r", col)
        y += 20
    due = total - (paid or 0)
    words = f"Amount in words: Rupees {amount_words(abs(due))}{' (credit)' if due < 0 else ''} only."
    for ln in wrap(words, X1 - X0, 9, True):
        y += 13
        t(pg, X0, y, ln, 9, True, rgb=QC_DARK)
    y += 14
    if note_lines:
        pg.rect(X0, y, X1 - X0, th, white, QC_BOX, 0.8)
        t(pg, X0 + 7, y + 12, "NOTES", 7.5, True, rgb=QC_DARK)
        yy = y + 25
        for nb, ln in note_lines:
            t(pg, X0 + 9, yy, nb, 9)
            t(pg, X0 + 24, yy, ln, 9)
            yy += 12.5
        y += th
    y += 30
    t(pg, X0, y, "For " + COMPANY["name"], 9, True)
    pg.line(X0, y + 46, X0 + 130, y + 46, 0.6, (0.3, 0.3, 0.3))
    t(pg, X0, y + 58, prep_name(cfg), 9, True)
    if cfg.get("prep_desig"):
        t(pg, X0, y + 70, cfg["prep_desig"], 9)
    return pages


def invoice_pdf(path, q, measure):
    """Write the invoice: page numbers, then the file."""
    pages = draw_invoice(q, measure)
    for n, pg in enumerate(pages, 1):
        x_, y_ = pg.page_xy
        pg.text(x_ - measure(f"Page: {n} of {len(pages)}", 9, False), y_, f"Page: {n} of {len(pages)}", 9)
    write_pdf(path, pages, title=f"Invoice {q['no']}")
    return pages


class InvoiceDialog(tk.Toplevel):
    """Invoice maker: on its own, not tied to the room. Number counts up by itself (you can change it);
    notes, prefix and the next number are saved."""

    def __init__(self, app):
        super().__init__(app)
        self.title("Invoice")
        self.transient(app)
        self.app = app
        cfg = app.rates.qcfg
        SV = tk.StringVar
        today = datetime.date.today()
        self.f = {k: SV(value=v) for k, v in (("no", next_invoice_no(cfg.get("inv_prefix", "INV-"), cfg.get("inv_next", "1"), cfg.get("inv_width", "3"))),
                                               ("date", f"{today.day}-{today:%b-%y}"), ("to", ""), ("att", ""),
                                               ("project", ""), ("ref", ""), ("paid", ""))}
        self.bank = SV(value=cfg.get("bank", ""))
        fr = ttk.Frame(self, padding=10)
        fr.pack(fill="both", expand=True)
        r = 0
        ttk.Label(fr, text="Invoice (made by hand: any lines, not tied to the room)", font=("Segoe UI", 11, "bold"),
                  foreground="#1f3b57").grid(row=r, column=0, columnspan=6, sticky="w")
        r += 1
        for k, lab, w_ in (("no", "Invoice No", 16), ("date", "Date", 16), ("to", "Bill to", 50), ("att", "Att", 50),
                           ("project", "Project", 50), ("ref", "Ref / PO (optional)", 30)):
            ttk.Label(fr, text=lab).grid(row=r, column=0, sticky="w")
            tk.Entry(fr, textvariable=self.f[k], width=w_).grid(row=r, column=1, columnspan=5, sticky="w", pady=1)
            r += 1
        ttk.Label(fr, text="Lines (blank qty = 1, blank rate = text only)", foreground="#777").grid(
            row=r, column=0, columnspan=6, sticky="w", pady=(8, 0))
        r += 1
        hf = ttk.Frame(fr)
        hf.grid(row=r, column=0, columnspan=6, sticky="w")
        for c_, (lab, w_) in enumerate((("Description", 56), ("Qty", 8), ("UOM", 8), ("Rate", 10), ("Amount", 12))):
            ttk.Label(hf, text=lab, foreground="#555", width=w_).grid(row=0, column=c_, sticky="w", padx=2)
        r += 1
        self.lf = ttk.Frame(fr)
        self.lf.grid(row=r, column=0, columnspan=6, sticky="w")
        r += 1
        self.lines = []
        for _ in range(4):
            self.add_line()
        ttk.Button(fr, text="Add line", command=self.add_line).grid(row=r, column=0, sticky="w", pady=(2, 6))
        r += 1
        ttk.Label(fr, text="Advance / paid (optional)").grid(row=r, column=0, sticky="w")
        tk.Entry(fr, textvariable=self.f["paid"], width=14, justify="right").grid(row=r, column=1, sticky="w")
        r += 1
        self.tot = ttk.Label(fr, text="", font=("Segoe UI", 10, "bold"), foreground="#1f3b57")
        self.tot.grid(row=r, column=0, columnspan=6, sticky="w", pady=(4, 4))
        r += 1
        ttk.Label(fr, text="Notes (one per line, numbered; saved)").grid(row=r, column=0, sticky="nw")
        self.notes = tk.Text(fr, width=70, height=3, wrap="word", font=("Segoe UI", 9))
        self.notes.insert("1.0", cfg.get("inv_notes", ""))
        self.notes.grid(row=r, column=1, columnspan=5, sticky="w", pady=1)
        r += 1
        ttk.Label(fr, text="Bank details (shared with the quotation)").grid(row=r, column=0, sticky="w")
        tk.Entry(fr, textvariable=self.bank, width=72).grid(row=r, column=1, columnspan=5, sticky="w", pady=1)
        r += 1
        bt = ttk.Frame(fr)
        bt.grid(row=r, column=0, columnspan=6, sticky="w", pady=(10, 0))
        ttk.Button(bt, text="Save PDF", command=self.ok).pack(side="left", padx=(0, 4))
        ttk.Button(bt, text="Cancel", command=self.destroy).pack(side="left")
        self.f["paid"].trace_add("write", lambda *a: self._sum())
        self.bind("<Escape>", lambda e: self.destroy())
        self._sum()

    def add_line(self, vals=("", "", "", "")):
        row = [tk.StringVar(value=v) for v in vals] + [tk.StringVar()]
        k = len(self.lines)
        for c_, w_ in enumerate((56, 8, 8, 10)):
            tk.Entry(self.lf, textvariable=row[c_], width=w_, justify="left" if c_ in (0, 2) else "right").grid(
                row=k, column=c_, sticky="w", padx=2, pady=1)
            row[c_].trace_add("write", lambda *a: self._sum())
        ttk.Label(self.lf, textvariable=row[4], width=12, anchor="e").grid(row=k, column=4, sticky="e", padx=2)
        self.lines.append(row)

    def _rows(self):
        """[(desc, qty, uom, rate)] of the lines typed; raises ValueError on a bad number."""
        out = []
        for row in self.lines:
            dsc, qs, uom, rs = (v.get().strip() for v in row[:4])
            if not (dsc or qs or rs):
                continue
            qty, rate = (num(qs) if qs else None), (num(rs) if rs else None)
            if (qs and qty is None) or (rs and rate is None):
                raise ValueError(f"Qty and rate must be numbers: '{dsc}'.")
            out.append((dsc, qty, uom, rate))
        return out

    def _sum(self):
        total = 0.0
        for row in self.lines:
            qty, rate = num(row[1].get().strip() or "1"), num(row[3].get())
            amt = qty * rate if (qty is not None and rate is not None) else None
            row[4].set(f"{amt:,.0f}" if amt is not None else "")
            total += amt or 0
        paid = num(self.f["paid"].get()) or 0
        self.tot.configure(text=f"Total {total:,.0f}" + (f"     Paid {paid:,.0f}     Balance due {total - paid:,.0f}" if paid else ""))

    def ok(self):
        try:
            lines = self._rows()
        except ValueError as e:
            messagebox.showinfo("Invoice", str(e), parent=self)
            return
        if not lines:
            messagebox.showinfo("Invoice", "Type at least one line.", parent=self)
            return
        ps = self.f["paid"].get().strip()
        paid = num(ps) if ps else None
        if ps and paid is None:
            messagebox.showinfo("Invoice", "Advance / paid must be a number.", parent=self)
            return
        g = {k: v.get().strip() for k, v in self.f.items()}
        if not g["to"]:
            messagebox.showinfo("Invoice", "Type who the invoice is for (Bill to).", parent=self)
            return
        cfg = self.app.rates.qcfg
        notes_txt = self.notes.get("1.0", "end").rstrip()
        notes = [ln.strip() for ln in notes_txt.splitlines() if ln.strip()]
        if self.bank.get().strip():
            notes.append("Bank details: " + self.bank.get().strip())
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".pdf", filetypes=[("PDF", "*.pdf")],
                                            initialfile=f"Invoice {g['no']}.pdf".replace("/", "-"))
        if not path:
            return
        fonts_ = {}

        def measure(s_, size, bold):
            if bold not in fonts_:
                fonts_[bold] = tkfont.Font(root=self, family="Helvetica", size=-100, weight="bold" if bold else "normal")
            return fonts_[bold].measure(s_) * size / 100
        try:
            invoice_pdf(path, dict(g, lines=lines, paid=paid, notes=notes, cfg=dict(cfg)), measure)
        except OSError as e:
            messagebox.showerror("Not saved", f"Could not save the PDF:\n{e}", parent=self)
            return
        cfg["inv_notes"], cfg["bank"] = notes_txt, self.bank.get().strip()
        m = re.match(r"^(.*?)(\d+)$", g["no"])                  # the next invoice gets the next number
        if m:
            cfg["inv_prefix"], cfg["inv_next"], cfg["inv_width"] = m.group(1), str(int(m.group(2)) + 1), str(len(m.group(2)))
        self.app.rates.save()
        messagebox.showinfo("Saved", f"Saved to {path}", parent=self)
        self.destroy()


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"EPS Panel Room Calculator - version {VERSION_TXT}")
        self.geometry("1320x860")
        self.minsize(1050, 700)
        self.v = {}
        self.defaults = {}
        self.hist, self.hist_i = [], -1
        self.csv = []
        self.layout = None
        self.rows = []
        self._job = None
        self.pdf_last = {}                         # PDF window ticks and quotation fields, for this session

        outer = ttk.Frame(self)
        outer.grid(row=0, column=0, sticky="ns")
        lcv = tk.Canvas(outer, highlightthickness=0, width=420)
        lsb = ttk.Scrollbar(outer, orient="vertical", command=lcv.yview)
        lcv.configure(yscrollcommand=lsb.set)
        lcv.pack(side="left", fill="y")
        lsb.pack(side="right", fill="y")
        left = ttk.Frame(lcv, padding=8)
        lcv.create_window((0, 0), window=left, anchor="nw")
        left.bind("<Configure>", lambda e: lcv.configure(scrollregion=lcv.bbox("all"), width=left.winfo_reqwidth()))
        lcv.bind("<Enter>", lambda e: lcv.bind_all("<MouseWheel>", lambda ev: lcv.yview_scroll(-1 * (ev.delta // 120), "units")))
        lcv.bind("<Leave>", lambda e: lcv.unbind_all("<MouseWheel>"))
        right = ttk.Frame(self, padding=(0, 8, 8, 8))
        right.grid(row=0, column=1, sticky="nsew")
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        r = 0
        ttk.Label(left, text="Room details", font=("Segoe UI", 12, "bold")).grid(row=r, column=0, columnspan=2, sticky="w")
        r += 1
        r = self.entry(left, r, "Span (ft)", "span", "12")
        r = self.entry(left, r, "Length (ft)", "length", "34")
        r = self.combo(left, r, "Roof type", "roof", ["Gable", "Single slope"], "Gable")
        r = self.combo(left, r, "Single-slope truss", "ss_truss", SS_TRUSS_TYPES, "Auto")
        r = self.combo(left, r, "High side (single slope)", "high", ["Back", "Front"], "Back")
        r = self.entry(left, r, "Eave height", "eave", "9'-3\"", "Column height. Examples: 9.25   9'3   9'-3\"")
        r = self.entry(left, r, "Ridge height (blank = auto)", "ridge", "10'")
        self.hint = ttk.Label(left, text="", foreground="#777", font=("Segoe UI", 8), wraplength=300)
        self.hint.grid(row=r, column=0, columnspan=2, sticky="w")
        r += 1
        r = self.entry(left, r, "Overhang (blank = auto)", "overhang", "1'", "Blank = auto: 1 ft if length x span is over 500 sq ft, else 6 in")
        r = self.entry(left, r, "Roof sheet length (blank = auto)", "roof_len", "", "Blank = auto: slope length + overhang at each eave, rounded up to the next inch")
        r = self.entry(left, r, "Wall panel thickness (in)", "thick", "2", "Default 2 in (blank = 2). U channel is as wide as the panel, C channel is 1 in wider", mode="num")
        r = self.entry(left, r, "Partition thickness (in)", "thick_p", "", "Blank = same as the walls", mode="num")
        r = self.entry(left, r, "Roof panel thickness (in)", "thick_r", "", "Blank = same as the walls", mode="num")
        r = self.combo(left, r, "Wall vertical channel", "vert", ["C channel", "U channel"], "C channel")
        r = self.combo(left, r, "Window frame channel", "win_type", ["C channel", "U channel"], "C channel")
        r = self.combo_edit(left, r, "Truss tube (deep x wide, in)", "truss_tube", ["Auto"] + TUBE_SIZES, "Auto")
        r = self.combo_edit(left, r, "Truss tube wall (mm)", "truss_mm", ["Auto", "1.5", "2"], "Auto")
        self.thint = ttk.Label(left, text="", foreground="#777", font=("Segoe UI", 8), wraplength=300)
        self.thint.grid(row=r, column=0, columnspan=2, sticky="w")
        r += 1
        r = self.combo(left, r, "Purlin type", "purlin_type", ["Tube", "C channel"], "Tube")
        r = self.combo_edit(left, r, "Purlin tube (deep x wide, in)", "purlin_tube", TUBE_SIZES, "3x1.5")
        r = self.combo_edit(left, r, "Purlin C channel web (in)", "purlin_ch", PC_WEBS, "3")
        r = self.entry(left, r, "Column pipe wall (mm)", "col_mm", "1.5", mode="num")
        r = self.entry(left, r, "Purlin tube wall (mm)", "purlin_mm", "1.5", mode="num")
        r = self.entry(left, r, "Truss joint at column (in)", "joint", "1", "Gable and triangle trusses: how much of the top tube is merged into the bottom tube at the column. 0 = top tube sits on the bottom tube. Blank = 1.", mode="num")
        r = self.entry(left, r, "Brace tube wall (mm)", "brace_mm", "1.5", "Braces of gable and triangle trusses and of two-tube trusses. Brace size = truss tube width (3x1.5 -> 1.5x1.5, 3x2 -> 2x2).", mode="num")
        ttk.Label(left, text="Walls  (front is the bottom of the plan)", font=("Segoe UI", 10, "bold")).grid(
            row=r, column=0, columnspan=2, sticky="w", pady=(8, 0))
        r += 1
        for key, lab in (("w_front", "Front wall"), ("w_back", "Back wall"), ("w_left", "Left wall"), ("w_right", "Right wall")):
            r = self.combo(left, r, lab, key, WALL_TYPES, WALL_TYPES[0])
        for k in ("front", "back"):
            self.chk(left, r, f"{k.title()} brick wall carries the truss (no columns)", "rest_" + k, False)
            r += 1
        r = self.entry(left, r, "Bay lengths along length", "bays", "14, 10, 10", "Comma separated. Blank = equal bays of 15 ft or less")
        r = self.entry(left, r, "Partition positions (ft)", "parts", "14", "Distance from the left end. Comma separated. Blank = none")
        ttk.Label(left, text="Doors", font=("Segoe UI", 10, "bold")).grid(row=r, column=0, columnspan=2, sticky="w", pady=(8, 0))
        r += 1
        self.doors = Openings(left, self, "door", DEF_DOORS)
        self.doors.grid(row=r, column=0, columnspan=2, sticky="w")
        r += 1
        ttk.Label(left, text="Windows", font=("Segoe UI", 10, "bold")).grid(row=r, column=0, columnspan=2, sticky="w", pady=(8, 0))
        r += 1
        self.wins = Openings(left, self, "window", DEF_WINDOWS)
        self.wins.grid(row=r, column=0, columnspan=2, sticky="w")
        r += 1
        ttk.Separator(left).grid(row=r, column=0, columnspan=2, sticky="ew", pady=8)
        r += 1
        r = self.combo(left, r, "Purlins", "purlin", ["Full length", "Truss to truss"], "Full length")
        self.chk(left, r, "Purlins at the roof edges (instead of wall U channel)", "extra_eave", True)
        r += 1
        self.chk(left, r, "Rain gutter required", "gutter", True)
        r += 1
        self.chk(left, r, "Reuse wall panel offcuts (store)", "carry", True)
        r += 1
        r = self.combo(left, r, "Screw / anchor / cap margin", "margin", ["5%", "3%"], "5%")
        r = self.entry(left, r, "Spare wall panels", "spare", "1", mode="int")

        right.columnconfigure(0, weight=1)
        right.rowconfigure(0, weight=5)
        right.rowconfigure(1, weight=3)
        self.ridge_auto = False
        self.auto = {}                             # values a blank box stands for, used by the arrow keys
        self.nb = nb = ttk.Notebook(right)
        nb.grid(row=0, column=0, sticky="nsew")
        dtab = ttk.Frame(nb)                       # one Drawings tab: a page at a time, with page buttons
        dtab.rowconfigure(1, weight=1)
        dtab.columnconfigure(0, weight=1)
        dbar = ttk.Frame(dtab)
        dbar.grid(row=0, column=0, sticky="ew", pady=(2, 2))
        ttk.Button(dbar, text="\u25c0  Previous", command=lambda: self.show_drawing(self.dpage - 1)).pack(side="left", padx=4)
        self.dlabel = ttk.Label(dbar, text="", font=("Segoe UI", 10, "bold"), foreground="#1f3b57")
        self.dlabel.pack(side="left", padx=12)
        ttk.Button(dbar, text="Next  \u25b6", command=lambda: self.show_drawing(self.dpage + 1)).pack(side="left", padx=4)
        hold = ttk.Frame(dtab)
        hold.grid(row=1, column=0, sticky="nsew")
        hold.rowconfigure(0, weight=1)
        hold.columnconfigure(0, weight=1)
        self.cv = tk.Canvas(hold, bg="white", highlightthickness=0, height=330)
        self.cv2 = tk.Canvas(hold, bg="white", highlightthickness=0, height=330)
        self.cv3 = tk.Canvas(hold, bg="white", highlightthickness=0, height=330)
        self.cv4 = tk.Canvas(hold, bg="white", highlightthickness=0, height=330)
        self.cv5 = tk.Canvas(hold, bg="white", highlightthickness=0, height=330)
        f6 = ttk.Frame(hold)
        self.cv6 = MinCanvas(f6, 1100, 760, bg="white", highlightthickness=0, height=330)
        sy6 = ttk.Scrollbar(f6, orient="vertical", command=self.cv6.yview)
        sx6 = ttk.Scrollbar(f6, orient="horizontal", command=self.cv6.xview)
        self.cv6.configure(yscrollcommand=sy6.set, xscrollcommand=sx6.set)
        self.cv6.grid(row=0, column=0, sticky="nsew")
        sy6.grid(row=0, column=1, sticky="ns")
        sx6.grid(row=1, column=0, sticky="ew")
        f6.rowconfigure(0, weight=1)
        f6.columnconfigure(0, weight=1)
        self.cv6.bind("<Enter>", lambda e: self.cv6.bind_all(
            "<MouseWheel>", lambda ev: self.cv6.yview_scroll(-1 * (ev.delta // 120), "units")))
        self.cv6.bind("<Leave>", lambda e: self.cv6.unbind_all("<MouseWheel>"))
        self.dpages = [("Floor plan", self.cv), ("Roof framing", self.cv2), ("Roof panels", self.cv3),
                       ("Cross section", f6), ("Long walls", self.cv4), ("End walls", self.cv5)]
        for _, w in self.dpages:
            w.grid(row=0, column=0, sticky="nsew")
            w.grid_remove()
        self.dpage = 0
        nb.add(dtab, text="Drawings")
        self.show_drawing(0)
        self.rates = RatesTab(nb, self)
        nb.add(self.rates, text="Rates")
        self.quote = QuoteTab(nb, self)
        nb.add(self.quote, text="Quotation")
        self.cv.bind("<Configure>", lambda e: draw_plan(self.cv, self.layout))
        self.cv2.bind("<Configure>", lambda e: draw_roof(self.cv2, self.layout))
        self.cv3.bind("<Configure>", lambda e: draw_roofpanels(self.cv3, self.layout))
        self.cv4.bind("<Configure>", lambda e: draw_elev(self.cv4, self.layout, "long"))
        self.cv5.bind("<Configure>", lambda e: draw_elev(self.cv5, self.layout, "end"))
        self.cv6.bind("<Configure>", lambda e: draw_section(self.cv6, self.layout))

        box = ttk.Frame(right)
        box.grid(row=1, column=0, sticky="nsew", pady=(8, 0))
        box.columnconfigure(0, weight=1)
        box.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(box, columns=("item", "qty", "how"), show="headings", height=12)
        for c, t, w in (("item", "Material", 345), ("qty", "Quantity", 150), ("how", "How it is worked out", 380)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w", minwidth=80, stretch=(c == "how"))
        sb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.tag_configure("sec", background="#e8eef6", font=("Segoe UI", 9, "bold"))
        self.tree.tag_configure("sub", background="#d3f0dc", foreground="#14532d", font=("Segoe UI", 9, "bold"))

        self.note = tk.Text(right, height=5, font=("Segoe UI", 9), wrap="word", bg="#fffbe8", relief="flat")
        self.note.grid(row=2, column=0, sticky="ew", pady=(6, 0))
        self.note.configure(state="disabled")
        bt = ttk.Frame(right)
        bt.grid(row=3, column=0, sticky="e", pady=(6, 0))
        ttk.Button(bt, text="Undo", command=self.undo).pack(side="left", padx=2)
        ttk.Button(bt, text="Redo", command=self.redo).pack(side="left", padx=2)
        ttk.Button(bt, text="Clear all", command=self.clear_all).pack(side="left", padx=(12, 2))
        ttk.Button(bt, text="Load sample", command=self.load_sample).pack(side="left", padx=2)
        ttk.Button(bt, text="Copy list", command=self.copy).pack(side="left", padx=(12, 4))
        ttk.Button(bt, text="Save list as CSV", command=self.save_csv).pack(side="left")
        ttk.Button(bt, text="Save PDF...", command=self.export_pdf).pack(side="left", padx=(4, 0))
        ttk.Button(bt, text="Invoice...", command=self.invoice).pack(side="left", padx=(12, 0))
        for k in ("<Control-z>", "<Control-Z>"):
            self.bind_all(k, lambda e: self.undo())
        for k in ("<Control-y>", "<Control-Y>"):
            self.bind_all(k, lambda e: self.redo())

        self.after(200, self.recalc)

    def show_drawing(self, i):
        """Show drawing page i (wraps around) in the Drawings tab."""
        self.dpages[self.dpage][1].grid_remove()
        self.dpage = i % len(self.dpages)
        name, w = self.dpages[self.dpage]
        w.grid()
        self.dlabel.configure(text=f"{name}   ({self.dpage + 1} of {len(self.dpages)})")

    # ---- widget helpers
    def entry(self, parent, r, label, key, default, hint=None, mode="len"):
        ttk.Label(parent, text=label).grid(row=r, column=0, sticky="w", pady=(4, 0))
        var = tk.StringVar(value=default)
        var.trace_add("write", self.schedule)
        self.v[key] = var
        self.defaults[key] = default
        ent = ttk.Entry(parent, textvariable=var, width=22)
        ent.grid(row=r, column=1, sticky="ew", pady=(4, 0), padx=(6, 0))
        if mode:
            bind_nudge(ent, var, mode, lambda k=key: self.auto.get(k))
        r += 1
        if hint:
            ttk.Label(parent, text=hint, foreground="#777", font=("Segoe UI", 8), wraplength=300).grid(
                row=r, column=0, columnspan=2, sticky="w")
            r += 1
        return r

    def combo(self, parent, r, label, key, values, default):
        ttk.Label(parent, text=label).grid(row=r, column=0, sticky="w", pady=(4, 0))
        var = tk.StringVar(value=default)
        var.trace_add("write", self.schedule)
        self.v[key] = var
        self.defaults[key] = default
        ttk.Combobox(parent, textvariable=var, values=values, state="readonly", width=20).grid(
            row=r, column=1, sticky="ew", pady=(4, 0), padx=(6, 0))
        return r + 1

    def combo_edit(self, parent, r, label, key, values, default):
        ttk.Label(parent, text=label).grid(row=r, column=0, sticky="w", pady=(4, 0))
        var = tk.StringVar(value=default)
        var.trace_add("write", self.schedule)
        self.v[key] = var
        self.defaults[key] = default
        ttk.Combobox(parent, textvariable=var, values=values, width=20).grid(
            row=r, column=1, sticky="ew", pady=(4, 0), padx=(6, 0))
        return r + 1

    def chk(self, parent, r, label, key, default):
        var = tk.BooleanVar(value=default)
        var.trace_add("write", self.schedule)
        self.v[key] = var
        self.defaults[key] = default
        ttk.Checkbutton(parent, text=label, variable=var).grid(row=r, column=0, columnspan=2, sticky="w", pady=(4, 0))

    # ---- updating
    def schedule(self, *_):
        if self._job:
            self.after_cancel(self._job)
        self._job = self.after(150, self.recalc)

    def field(self, key, name, fn=parse_len):
        try:
            return fn(self.v[key].get())
        except ValueError as e:
            raise ValueError(f"{name}: {e}")

    def collect(self):
        g = self.v
        if "job_kind" in g and str(g["job_kind"].get()).startswith("Drywall"):
            return dict(job="drywall", walls=self.field("dw_walls", "Wall lengths", parse_list),
                        h=self.field("dw_h", "Wall height"),
                        sides=1 if str(g["dw_sides"].get() if "dw_sides" in g else "").startswith("One") else 2,
                        board=str(g["dw_board"].get() if "dw_board" in g else "").strip() or DW_BOARD)
        ov_txt = g["overhang"].get().strip()
        try:
            spare = int(g["spare"].get() or 0)
        except ValueError:
            raise ValueError("Spare wall panels: whole number please")
        span = self.field("span", "Span")
        gable = g["roof"].get() == "Gable"
        eave = self.field("eave", "Eave height")
        self.ridge_auto = not g["ridge"].get().strip()
        if self.ridge_auto:                        # 1:10 rule, rise rounded to the nearest 3 in
            run_ft = span / 2 if gable else span
            ridge = eave + max(3, math.floor(run_ft * 12 / 10 / 3 + 0.5) * 3) / 12
        else:
            ridge = self.field("ridge", "Ridge height")
        return dict(
            span=span, length=self.field("length", "Length"), gable=gable,
            eave=eave, ridge=ridge,
            t2t=g["purlin"].get().startswith("Truss"),
            overhang=parse_len(ov_txt) if ov_txt else None,
            roof_len=self.field("roof_len", "Roof sheet length") if g["roof_len"].get().strip() else None,
            ss_truss=g["ss_truss"].get(),
            high="front" if (g["high"].get() if "high" in g else "Back") == "Front" else "back",
            joint=(self.field("joint", "Truss joint at column", parse_in) if "joint" in g and g["joint"].get().strip() else None),
            bays=self.field("bays", "Bay lengths", parse_list),
            partitions=self.field("parts", "Partitions", parse_list),
            doors=self.doors.get(),
            windows=self.wins.get(),
            thick=self.field("thick", "Wall panel thickness", parse_in) if g["thick"].get().strip() else DEF_THICK,
            thick_p=parse_in(g["thick_p"].get()) if g["thick_p"].get().strip() else None,
            thick_r=parse_in(g["thick_r"].get()) if g["thick_r"].get().strip() else None,
            truss_tube=self.field("truss_tube", "Truss tube", auto_or(parse_tube)),
            purlin_tube=self.field("purlin_tube", "Purlin tube", parse_tube),
            purlin_type=g["purlin_type"].get() if "purlin_type" in g else "Tube",
            purlin_ch=(self.field("purlin_ch", "Purlin C channel web", parse_in)
                       if "purlin_ch" in g and g["purlin_ch"].get().strip() else 3.0),
            col_mm=self.field("col_mm", "Column pipe wall", parse_mm),
            truss_mm=self.field("truss_mm", "Truss tube wall", auto_or(parse_mm)),
            purlin_mm=self.field("purlin_mm", "Purlin tube wall", parse_mm),
            brace_mm=self.field("brace_mm", "Brace tube wall", parse_mm),
            walls={k: ("panel" if g["w_" + k].get().startswith("Panel") else
                       "brick" if g["w_" + k].get().startswith("Existing") else "open")
                   for k in ("front", "back", "left", "right")},
            rest={k: bool(g["rest_" + k].get()) if "rest_" + k in g else False for k in ("front", "back")},
            vert="U" if g["vert"].get().startswith("U") else "C",
            win_type="U" if g["win_type"].get().startswith("U") else "C",
            extra_eave=g["extra_eave"].get(), gutter=g["gutter"].get(), carry=g["carry"].get(),
            margin=0.05 if g["margin"].get() == "5%" else 0.03, spare=max(spare, 0))

    def set_note(self, lines, bad=False):
        self.note.configure(state="normal", bg="#fde8e8" if bad else "#fffbe8")
        self.note.delete("1.0", "end")
        self.note.tag_configure("red", foreground="#c0392b", font=("Segoe UI", 9, "bold"))
        if not lines:
            self.note.insert("1.0", "No warnings.")
        for k, ln in enumerate(lines):
            self.note.insert("end", ln + ("\n" if k < len(lines) - 1 else ""),
                             ("red",) if ln.startswith("WARNING") else ())
        self.note.configure(state="disabled")

    # ---- undo / redo / clear
    def snapshot(self):
        return (tuple((k, self.v[k].get()) for k in sorted(self.v)), self.doors.values(), self.wins.values())

    def record(self):
        s = self.snapshot()
        if self.hist_i >= 0 and self.hist[self.hist_i] == s:
            return
        del self.hist[self.hist_i + 1:]
        self.hist.append(s)
        if len(self.hist) > 200:
            del self.hist[0]
        self.hist_i = len(self.hist) - 1

    def restore(self, s):
        for k, val in s[0]:
            self.v[k].set(val)
        self.doors.set_rows(s[1], notify=False)
        self.wins.set_rows(s[2], notify=False)
        self.schedule()

    def undo(self):
        if self._job:                                # settle any typing in progress first
            self.after_cancel(self._job)
            self.recalc()
        if self.hist_i > 0:
            self.hist_i -= 1
            self.restore(self.hist[self.hist_i])

    def redo(self):
        if self._job:
            self.after_cancel(self._job)
            self.recalc()
        if self.hist_i < len(self.hist) - 1:
            self.hist_i += 1
            self.restore(self.hist[self.hist_i])

    def clear_all(self):
        if not messagebox.askyesno("Clear all", "Clear all entered sizes and dimensions?\n(Undo can bring them back.)"):
            return
        for k in ("span", "length", "eave", "ridge", "overhang", "bays", "parts", "thick", "thick_p", "thick_r", "spare"):
            self.v[k].set("")
        self.v["thick"].set(f"{DEF_THICK:g}")                  # panel thickness goes back to the default, 2 in
        self.doors.set_rows([], notify=False)
        self.wins.set_rows([], notify=False)
        self.schedule()

    def load_sample(self):
        for k, val in self.defaults.items():
            self.v[k].set(val)
        self.doors.set_rows(DEF_DOORS, notify=False)
        self.wins.set_rows(DEF_WINDOWS, notify=False)
        self.schedule()

    def recalc(self):
        self._job = None
        self.record()
        cleared = not self.v["span"].get().strip() and not self.v["length"].get().strip()
        try:
            p = self.collect()
            res = compute(p)
        except ValueError as e:
            self.layout = None
            draw_plan(self.cv, None)
            draw_roof(self.cv2, None)
            draw_roofpanels(self.cv3, None)
            draw_elev(self.cv4, None, "long")
            draw_elev(self.cv5, None, "end")
            draw_section(self.cv6, None)
            if cleared:
                self.rows, self.csv = [], []
                self.rates.update([])
                self.tree.delete(*self.tree.get_children())
                self.hint.configure(text="")
                self.thint.configure(text="")
                self.set_note(["Enter the room details on the left."])
            else:
                self.set_note([str(e)], bad=True)
            return
        self.layout = res["layout"]
        self.res = res
        self.auto = dict(ridge=p["ridge"], overhang=res["info"]["ov"], thick_p=p["thick"], thick_r=p["thick"])
        self.last_p = p
        draw_plan(self.cv, self.layout)
        draw_roof(self.cv2, self.layout)
        draw_roofpanels(self.cv3, self.layout)
        draw_elev(self.cv4, self.layout, "long")
        draw_elev(self.cv5, self.layout, "end")
        draw_section(self.cv6, self.layout)
        run = p["span"] / 2 if p["gable"] else p["span"]
        sug = max(3, math.floor(run * 12 / 10 / 3 + 0.5) * 3)
        if self.ridge_auto:
            self.hint.configure(text=f"Ridge set to {fmt(p['ridge'])} by the 1:10 rule (rise {res['info']['rise_in']:g} in, nearest 3 in).")
        else:
            self.hint.configure(text=f"Rise now {res['info']['rise_in']:g} in. The 1:10 rule gives {sug} in. Clear the box to use it.")
        self.thint.configure(text=f"Auto (span rule) gives {res['info']['truss_auto']}. Pick a tube or wall to use "
                                  f"your own; the truss shape still follows the span.")
        self.rows = res["rows"]
        self.csv = res["csv"]
        self.rates.update(self.csv)
        self.quote.refresh()
        self.tree.delete(*self.tree.get_children())
        for kind, item, qty, how in self.rows:
            self.tree.insert("", "end", values=(item, qty, how), tags=(kind,))
        notes = list(res["notes"])
        i = res["info"]
        notes.append(f"Wall verticals {i['vert_w']:g} in, window frames {i['win_w']:g} in. "
                     f"Column tube {i['tube']:g}x{i['tube']:g}. Truss width {fmt(i['truss_w'] / 12)} (span minus 2 tubes).")
        if self.v["purlin"].get() == "Truss to truss":
            notes.append("Truss-to-truss purlins: cut to fit between the trusses (see the purlin piece lines).")
        self.set_note(notes)

    def copy(self):
        text = "\n".join("\t".join(str(x) for x in r) for r in self.rates.export())
        self.clipboard_clear()
        self.clipboard_append(text)

    def save_csv(self):
        if not self.csv:
            messagebox.showinfo("Nothing to save", "Enter the room details first.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["Items", "UoM", "Qty", "Rate", "Amount", "Made from"])
            for r in self.rates.export():
                w.writerow(r)
        messagebox.showinfo("Saved", f"Saved to {path}")

    def invoice(self):
        dlg = InvoiceDialog(self)
        dlg.grab_set()

    def export_pdf(self):
        if not self.layout:
            messagebox.showinfo("Nothing to save", "Enter the room details first.")
            return
        p = self.last_p
        lay = self.layout
        mode = self.rates.qcfg.get("area_mode", "floor")
        area = quote_area(lay, mode)
        n_d, n_w = len(lay["doors"]), len(lay["windows"])
        parts_ = [f"{n_d} door{'s' if n_d != 1 else ''}" if n_d else "", f"{n_w} window{'s' if n_w != 1 else ''}" if n_w else ""]
        parts_ = " and ".join(x for x in parts_ if x)
        thick = (f'{p["thick"]:g}" EPS wall and roof panels' if (p.get("thick_r") or p["thick"]) == p["thick"]
                 else f'{p["thick"]:g}" EPS wall panels and {p["thick_r"]:g}" EPS roof panels')
        defaults = dict(self.pdf_last)
        defaults["heading"] = f"EPS Panel Room {fmt(lay['L'])} x {fmt(lay['S'])}, {'gable' if p['gable'] else 'single slope'} roof"
        defaults["points"] = room_points(p, dict(lay, gutter=p["gutter"], area_mode=mode))
        defaults["spec_off"] = [k for k, _ in defaults["points"] if spec_off(k, lay)]
        defaults["area_mode"] = mode
        dlg = PdfOptions(self, self.quote.result.get("rate", 0), area, defaults)
        dlg.grab_set()
        self.wait_window(dlg)
        opts = dlg.result
        if not opts:
            return
        self.pdf_last = dict(quote=opts["quote"], drawings=opts["drawings"], materials=opts["materials"],
                             price=opts["price"], to=opts["to"], att=opts["att"], project=opts["project"],
                             date=opts["date"], sub=opts["sub"], extra=opts["extra_raw"], room_line=opts["room_line"])
        opts["area"], opts["area_mode"] = area, mode
        name = f"EPS room {p['span']:g}x{p['length']:g} ft.pdf"
        path = filedialog.asksaveasfilename(defaultextension=".pdf", filetypes=[("PDF", "*.pdf")], initialfile=name)
        if not path:
            return
        try:
            self.write_pdf(path, opts)
        except OSError as e:
            messagebox.showerror("Not saved", f"Could not save the PDF:\n{e}")
            return
        messagebox.showinfo("Saved", f"Saved to {path}")

    def write_pdf(self, path, opts=None):
        opts = opts or dict(quote=False, drawings=True, materials=True, price=False, rate=0.0)
        p, lay = self.last_p, self.layout          # both None: no room yet, quotation with typed lines only
        if p is None or lay is None:
            opts = dict(opts, materials=False, drawings=False, price=False, room_line=False)
        today = datetime.date.today().strftime("%d %b %Y")
        sub = today
        dry = bool(p) and p.get("job") == "drywall"
        if dry:
            sub = (f"Drywall: {len(lay['walls'])} wall(s), {fmt(lay['L'])} long in all, {fmt(lay['H'])} high.   {today}")
        elif p:
            roof = "Gable" if p["gable"] else "Single slope"
            sub = (f"{fmt(p['span'])} span x {fmt(p['length'])} long, {roof}, eave {fmt(p['eave'])}, ridge {fmt(p['ridge'])}, "
                   f"{p['thick']:g} in panels.   {today}")
        pages = []
        # ---- material list for the installer: pieces and quantities, no rates or amounts
        area = opts.get("area") or (lay["L"] * lay["S"] if lay else 0)   # floor, or projected when chosen (quotation only)
        area_lab = "Projected area" if opts.get("area_mode") == "projected" else "Covered area"

        def estimate_box(pg, x, y):              # price summary for the customer: area, rate, total, nothing else
            w_, h_ = 230, 62
            pg.rect(x, y, w_, h_, fill=(1, 1, 1), stroke=(0.12, 0.23, 0.34), lw=1.0)
            pg.rect(x, y, w_, 15, fill=(0.91, 0.93, 0.96), stroke=(0.12, 0.23, 0.34), lw=1.0)
            pg.text(x + 6, y + 11, "Estimate", 9, "F2", (0.12, 0.23, 0.34))
            est = area * opts["rate"]
            for k, (a_, b_) in enumerate(((area_lab, f"{nice(area):,} sq ft"),
                                          ("Rate per sq ft", f"{nice(opts['rate']):,}"),
                                          ("Estimated total", f"{est:,.0f}"))):
                yy = y + 28 + k * 13
                bold = k == 2
                pg.text(x + 6, yy, a_, 8.5, "F2" if bold else "F1")
                fm = tkfont.Font(root=self, family="Helvetica", size=-12, weight="bold" if bold else "normal")
                pg.text(x + w_ - 6 - fm.measure(b_) * 8.5 / 12, yy, b_, 8.5, "F2" if bold else "F1")
        rows = [list(r) for r in (self.res["install"] if self.res else [])] + [
            [c["name"].get().strip(), num(c["qty"].get()) or "", c["uom"].get().strip(), "added by hand"]
            for c in self.rates.custom if c["name"].get().strip()]
        notes = [ln for ln in self.note.get("1.0", "end").strip().splitlines() if ln.strip()]
        meas = tkfont.Font(root=self, family="Helvetica", size=-100)

        def wid(t, size):
            return meas.measure(t) * size / 100

        def wrap_w(t, width, size):                # split text into lines that fit the width
            out, cur = [], ""
            for word in str(t).split():
                nxt = (cur + " " + word).strip()
                if cur and wid(nxt, size) > width:
                    out.append(cur)
                    cur = word
                else:
                    cur = nxt
            return out + [cur] if cur else (out or [""])
        cols = [("Item", PAGE_M, "l"), ("Qty", 262, "r"), ("UoM", 268, "l"), ("Details", 305, "l")]
        y_end = PAGE_H - PAGE_M - 22               # rows stop above the page footer
        ml = []                                    # material list pages

        def ml_page(head=True, pre=0):
            pg = PdfPage()
            ml.append(pg)
            y = PAGE_M + 34 + pre
            if head:
                for t, x, al in cols:
                    pg.text(x - (wid(t, 8) if al == "r" else 0), y, t, 8, "F2")
                pg.line(PAGE_M, y + 4, PAGE_W - PAGE_M, y + 4)
                y += 15
            return pg, y
        if opts["materials"]:
            pg, y = ml_page(pre=72 if opts["price"] else 0)
            if opts["price"]:                      # price summary box: above the list on its first page
                estimate_box(pg, PAGE_W - PAGE_M - 230, PAGE_M + 22)
            for r in rows:
                det = wrap_w(r[3], PAGE_W - PAGE_M - cols[3][1], 7)[:4]
                h = 13 + 9 * (len(det) - 1)
                if y + h - 9 > y_end:
                    pg, y = ml_page()
                if str(r[0]).endswith(" total"):         # subtotal lines stand out
                    pg.rect(PAGE_M, y - 9.5, PAGE_W - 2 * PAGE_M, h, fill=SUB_FILL, stroke=SUB_FILL, lw=0.1)
                for (t, x, al), val in zip(cols[:3], r[:3]):
                    if isinstance(val, float):
                        txt = f"{nice(val):,}"
                    elif isinstance(val, int):
                        txt = f"{val:,}"
                    else:
                        txt = str(val)
                    if t == "Item":
                        while txt and wid(txt, 8) > 200:
                            txt = txt[:-1]
                    pg.text(x - (wid(txt, 8) if al == "r" else 0), y, txt, 8)
                for k, ln in enumerate(det):
                    pg.text(cols[3][1], y + 9 * k, ln, 7, "F1", (0.35, 0.35, 0.35))
                y += h
            pg.line(PAGE_M, y - 6, PAGE_W - PAGE_M, y - 6)
            y += 14
            nl = [(part, ln.startswith("WARNING")) for ln in notes for part in wrap_w(ln, PAGE_W - 2 * PAGE_M, 7.5)]
            if y + 12 + 10 * min(len(nl), 3) > y_end:
                pg, y = ml_page(False)
            pg.text(PAGE_M, y, "Notes", 8.5, "F2")
            y += 12
            for part, warn in nl:
                if y > y_end:
                    pg, y = ml_page(False)
                pg.text(PAGE_M, y, part, 7.5, "F1", (0.75, 0.12, 0.12) if warn else (0.25, 0.25, 0.25))
                y += 10
        elif opts["price"]:                        # price summary without the material list: a page of its own
            pg = PdfPage()
            estimate_box(pg, PAGE_M, PAGE_M + 30)
            pages.append(("Estimate", pg))
        pages += [("Material list" + (" (continued)" if k else ""), pg) for k, pg in enumerate(ml)]
        # ---- drawings: upright A4 pages; floor plan, roof framing and roof panels share one page and one scale
        avail_w, avail_h = PAGE_W - 2 * PAGE_M, PAGE_H - (PAGE_M + 18) - PAGE_M
        sc = avail_w / EXPORT_W

        def canvas(fn, h, cap=None):
            cv = FixedCanvas(self, EXPORT_W, int(h))
            cv.sc_cap = cap
            fn(cv)
            return cv
        if opts["drawings"] and dry:
            cv = canvas(lambda c: draw_drywall(c, lay), avail_h / sc)
            try:
                pg = PdfPage()
                CanvasToPdf(cv, pg, PAGE_M, PAGE_M + 18, sc).run()
            finally:
                cv.destroy()
            pages.append(("Drywall walls", pg))
        elif opts["drawings"]:
            plans = [lambda c: draw_plan(c, lay), lambda c: draw_roof(c, lay), lambda c: draw_roofpanels(c, lay)]
            h3 = avail_h / 3 / sc
            first = [canvas(fn, h3) for fn in plans]
            cap = min(getattr(c, "sc_used", 1e9) for c in first)
            for c in first:
                c.destroy()
            pg = PdfPage()
            for k, fn in enumerate(plans):
                cv = canvas(fn, h3, cap)
                try:
                    CanvasToPdf(cv, pg, PAGE_M, PAGE_M + 18 + k * avail_h / 3, sc).run()
                finally:
                    cv.destroy()
            pages.append(("Floor plan, roof framing, roof panels", pg))
            for title, fn in (("Cross section and truss", lambda c: draw_section(c, lay)),
                              ("Long walls", lambda c: draw_elev(c, lay, "long")),
                              ("End walls and partitions", lambda c: draw_elev(c, lay, "end"))):
                cv = canvas(fn, avail_h / sc)
                try:
                    pg = PdfPage()
                    CanvasToPdf(cv, pg, PAGE_M, PAGE_M + 18, sc).run()
                finally:
                    cv.destroy()
                pages.append((title, pg))
        if opts.get("quote"):
            d_ = datetime.date.today()
            fonts_ = {}

            def measure(s_, size, bold):
                if bold not in fonts_:
                    fonts_[bold] = tkfont.Font(root=self, family="Helvetica", size=-100,
                                               weight="bold" if bold else "normal")
                return fonts_[bold].measure(s_) * size / 100
            qpages = draw_quotation(dict(to=opts["to"], att=opts["att"], project=opts["project"],
                                         date=opts["date"] or f"{d_.day}-{d_:%b-%y}", heading=opts["heading"],
                                         sub=opts["sub"], area=area, rate=opts["rate"], points=opts["points"],
                                         extra=opts["extra"], terms=opts["terms"], cfg=opts["cfg"],
                                         room_line=opts.get("room_line", True), items=opts.get("items")), measure)
            pages[0:0] = [("Quotation", qp) for qp in qpages]
            for n, qp in enumerate(qpages, 1):
                x_, y_ = qp.page_xy
                qp.text(x_ - measure(f"Page: {n} of {len(pages)}", 9, False), y_, f"Page: {n} of {len(pages)}", 9)
        for n, (title, pg) in enumerate(pages, 1):
            if title == "Quotation":
                continue
            page_frame(pg, f"{COMPANY['name']} - {title}", sub, n, len(pages))
        write_pdf(path, [pg for _, pg in pages], title=("Drywall" if dry else f"EPS room {p['span']:g} x {p['length']:g}") if p else "Quotation")


# ----------------------------------------------------------------------------
# Letterhead logo for the quotation page (taken from the user's quotation PDF; fixed for now)
# ----------------------------------------------------------------------------
LOGO_SIZE = (640, 113)                             # pixels; RGB, zlib-compressed, base64
LOGO_B64 = """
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
JUqUKFGiRInSzKX/D8+5RO0=
"""


def _logo_image():
    import base64
    return LOGO_SIZE[0], LOGO_SIZE[1], base64.b64decode("".join(LOGO_B64.split()))


PDF_IMAGES = {"Logo": _logo_image}


if __name__ == "__main__":
    try:                                    # sharper text on Windows
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    App().mainloop()
