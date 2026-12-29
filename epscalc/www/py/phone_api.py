"""EPS Calc (phone): the bridge between the phone screens and the laptop calculator.
Every quantity, rate and PDF line comes from eps_room_calculator.py itself (the same file as the laptop),
so the phone gives the same numbers. Inputs and outputs are JSON text."""
import base64
import datetime
import json
import math
import os
import re
import tempfile

import eps_room_calculator as E
import phone_canvas as PC

E.FixedCanvas = lambda master, w, h: PC.PCanvas(w, h)     # PDF drawings are drawn on the phone canvas


class _V:                                          # a box value, like tk.StringVar
    def __init__(self, v):
        self.v = v

    def get(self, *a):
        return self.v


class _Room:                                       # just enough of the laptop window for App.collect
    field = E.App.field
    collect = E.App.collect

    def __init__(self, f, doors, wins):
        self.v = {k: _V(x) for k, x in f.items()}
        self.doors = _Open("door", doors)
        self.wins = _Open("window", wins)


class _Open:                                       # just enough of a doors / windows list for Openings.get
    get = E.Openings.get

    def __init__(self, kind, rows):
        self.kind = kind
        self.rows = [[_V(str(x)) for x in r] for r in rows]


def defaults():
    f = dict(span="12", length="34", roof="Gable", ss_truss="Auto", high="Back", joint="1", eave="9'-3\"", ridge="10'", overhang="1'", roof_len="",
             thick="2",
             thick_p="", thick_r="", vert="C channel", win_type="C channel", truss_tube="Auto", truss_mm="Auto",
             purlin_tube="3x1.5", purlin_type="Tube", purlin_ch="3", col_mm="1.5", purlin_mm="1.5", brace_mm="1.5",
             w_front=E.WALL_TYPES[0], w_back=E.WALL_TYPES[0], w_left=E.WALL_TYPES[0], w_right=E.WALL_TYPES[0],
             rest_front=False, rest_back=False,
             job_kind="EPS panel room", dw_walls="12, 10", dw_h="8'", dw_sides=E.DW_SIDES[0], dw_board=E.DW_BOARD,
             bays="14, 10, 10", parts="14", purlin="Full length", extra_eave=True, gutter=True, carry=True,
             margin="5%", spare="1")
    return json.dumps(dict(fields=f, doors=[list(d) for d in E.DEF_DOORS], windows=[list(w) for w in E.DEF_WINDOWS],
                           new_door=list(E.NEW_DOOR), new_window=list(E.NEW_WINDOW), wall_types=E.WALL_TYPES,
                           tube_sizes=E.TUBE_SIZES, door_types=E.DOOR_TYPES, win_types=E.WIN_TYPES, hinges=E.HINGES, swings=E.SWINGS,
                           quote_cfg=E.QUOTE_CFG, quote_points=E.QUOTE_POINTS, version=E.VERSION_TXT, version_full=E.APP_VERSION,
                           margin=E.QUOTE_MARGIN, round_to=E.QUOTE_ROUND, kg_rate=E.PIPE_RATE_KG,
                           job_kinds=["EPS panel room", "Drywall"], dw_sides=E.DW_SIDES,
                           ss_types=E.SS_TRUSS_TYPES, pc_webs=E.PC_WEBS, area_modes=E.AREA_MODES))


LAST = {}
LABOUR = ("Fabrication Charges", "Transport")       # labour items on the Rates tab; misc per sq ft items are labour too
QTYPES = {"both": {"panel", "roof", "tubes", "labour", "other", "misc"},          # materials and labour (as before)
          "mat": {"panel", "roof", "other"},                                      # materials only, no tubes, no labour
          "lab": {"labour", "misc"}}                                             # labour only                                          # last good room: p, res, layout


def calc(js):
    """Room boxes -> material list, notes and hints, as on the laptop screen."""
    d = json.loads(js)
    f = d["fields"]
    room = _Room(f, d.get("doors", []), d.get("windows", []))
    cleared = not str(f.get("span", "")).strip() and not str(f.get("length", "")).strip()
    try:
        p = room.collect()
        res = E.compute(p)
    except ValueError as e:
        LAST.clear()
        return json.dumps(dict(ok=False, error="Enter the room details." if cleared else str(e)))
    lay = res["layout"]
    LAST.update(p=p, res=res, layout=lay)
    if lay.get("kind") == "drywall":
        LAST["notes"] = list(res["notes"])
        rows = [[k, it, q if isinstance(q, (int, float)) else str(q), how] for k, it, q, how in res["rows"]]
        points = [[k, lab, txt, True] for (k, txt) in E.drywall_points(lay) for kk, lab in E.QUOTE_POINTS if kk == k]
        return json.dumps(dict(ok=True, rows=rows, notes=LAST["notes"], hint="", thint="", kind="drywall", npages=1,
                               items=[list(x) for x in res["csv"]], area=lay["L"] * lay["H"], L=lay["L"], S=lay["H"],
                               heading=f"Drywall, {len(lay['walls'])} wall(s), {E.fmt(lay['L'])} x {E.fmt(lay['H'])} high",
                               points=points, ridge_auto=False, auto={},
                               name=f"Drywall {lay['L']:g}x{lay['H']:g} ft"))
    run = p["span"] / 2 if p["gable"] else p["span"]
    sug = max(3, math.floor(run * 12 / 10 / 3 + 0.5) * 3)
    i = res["info"]
    if room.ridge_auto:
        hint = f"Ridge set to {E.fmt(p['ridge'])} by the 1:10 rule (rise {i['rise_in']:g} in, nearest 3 in)."
    else:
        hint = f"Rise now {i['rise_in']:g} in. The 1:10 rule gives {sug} in. Clear the box to use it."
    thint = (f"Auto (span rule) gives {i['truss_auto']}. Pick a tube or wall to use your own; "
             f"the truss shape still follows the span.")
    notes = list(res["notes"])
    notes.append(f"Wall verticals {i['vert_w']:g} in, window frames {i['win_w']:g} in. "
                 f"Column tube {i['tube']:g}x{i['tube']:g}. Truss width {E.fmt(i['truss_w'] / 12)} (span minus 2 tubes).")
    if f.get("purlin") == "Truss to truss":
        notes.append("Truss-to-truss purlins: cut to fit between the trusses (see the purlin piece lines).")
    LAST["notes"] = notes
    rows = [[k, it, q if isinstance(q, (int, float)) else str(q), how] for k, it, q, how in res["rows"]]
    area = lay["L"] * lay["S"]
    mode = d.get("area_mode", "floor")
    heading = f"EPS Panel Room {E.fmt(lay['L'])} x {E.fmt(lay['S'])}, {'gable' if p['gable'] else 'single slope'} roof"
    pts = dict(E.room_points(p, dict(lay, gutter=p["gutter"], area_mode=mode)))
    points = [[k, lab, pts[k], E.spec_off(k, lay)] for k, lab in E.QUOTE_POINTS if k in pts]
    return json.dumps(dict(ok=True, rows=rows, notes=notes, hint=hint, thint=thint,
                           items=[list(x) for x in res["csv"]], area=area, L=lay["L"], S=lay["S"],
                           heading=heading, points=points, ridge_auto=room.ridge_auto,
                           auto=dict(ridge=E.fmt(p["ridge"]), overhang=E.fmt(i["ov"]), roof_len=E.fmt(i["plen"])),
                           name=f"EPS room {p['span']:g}x{p['length']:g} ft"))


# ---- rates file (the laptop eps_rates.json format 7)
def normalise_store(js):
    """Any eps_rates.json (laptop version 6 to 18, or a phone backup) -> format 7 with every key."""
    d = json.loads(js) if isinstance(js, str) else js
    if not isinstance(d, dict):
        raise ValueError("Not a rates file")
    out = dict(format=7, rates={}, kg_rate=str(E.PIPE_RATE_KG), custom=[], misc=[], pipe_rates={},
               quote_cfg=json.loads(json.dumps(E.QUOTE_CFG)))
    if d.get("format") == 7:
        out["rates"] = {k: str(v) for k, v in d.get("rates", {}).items()}
        out["pipe_rates"] = {k: str(v) for k, v in d.get("pipe_rates", {}).items() if str(v).strip()}
        if str(d.get("kg_rate", "")).strip():
            out["kg_rate"] = str(d["kg_rate"])
    else:
        out["rates"] = E.RatesTab._from_v6(d.get("rates", {}))
    out["custom"] = [{k: str(c.get(k, "")) for k in ("name", "uom", "qty", "rate")}
                     for c in d.get("custom", []) if isinstance(c, dict)]
    out["misc"] = [dict(name=str(c.get("name", "")), rate=str(c.get("rate", "")))
                   for c in d.get("misc", []) if isinstance(c, dict)]
    qc = out["quote_cfg"]
    if isinstance(d.get("quote_notes"), str):
        qc["notes"] = d["quote_notes"]
    if isinstance(d.get("quote_cfg"), dict):
        for k, v in d["quote_cfg"].items():
            if k == "spec" and isinstance(v, dict):
                qc["spec"].update({a: str(b) for a, b in v.items()})
            elif k in E.QUOTE_CFG and isinstance(v, str):
                qc[k] = v
    E.migrate_cfg(qc)
    tb = d.get("quote_cfg", {}).get("terms_by") if isinstance(d.get("quote_cfg"), dict) else None
    if isinstance(tb, dict):                                  # terms per quotation type (24.3.0)
        qc["terms_by"] = {k: [str(x) for x in tb.get(k, []) if isinstance(x, str)] for k in QTYPES}
    else:                                                      # older settings: the payment notes for every type
        lines = [ln.strip() for ln in qc.get("notes", "").splitlines() if ln.strip()]
        qc["terms_by"] = {k: list(lines) for k in QTYPES}
    if "jobs" in d and isinstance(d["jobs"], list):         # phone backup: saved jobs ride along
        out["jobs"] = d["jobs"]
    if isinstance(d.get("inv_log"), list):                   # and the invoice log
        out["inv_log"] = d["inv_log"]
    return json.dumps(out)


def _saved_rate(rates, name):                      # as RatesTab._rate_var: old names still find their rate
    if name in E.RatesTab.JOB_ONLY:
        return None
    old = re.sub(r" x [\d.]+ mm$", "", name)
    if name.startswith("End Channel "):
        old = "End Channel"
    return rates.get(name, rates.get(old, ""))


def cost(js):
    """Rates tab and Quotation tab figures. js: store (format 7), job (transport, margin), saved: False."""
    d = json.loads(js)
    st, job = d["store"], d.get("job", {})
    kg = E.num(st.get("kg_rate", ""))
    items = LAST["res"]["csv"] if LAST else []
    out, missing = [], []
    panel = roof = other = 0.0
    tubes = labour = 0.0                           # quotation types: materials only leave out tubes and labour
    qtype = job.get("qtype") if job.get("qtype") in QTYPES else "both"
    for name, uom, qty, how in items:
        row = dict(name=name, uom=uom, qty=qty, how=how, job=name in E.RatesTab.JOB_ONLY, pipe=False)
        if E.pipe_kg_ft(name) is not None:
            pr = E.pipe_rate(name, kg)
            ownt = str(st.get("pipe_rates", {}).get(name, "")).strip()
            own = E.num(ownt) if ownt else None
            row.update(pipe=True, grey=f"{pr[2]:,.0f}" if pr else "", own=ownt)
            kgtxt = (f"{pr[0]:.3f} kg/ft x {kg:g} = {pr[1]:.2f}/ft, rounded up to {pr[2]:g}" if pr else "no rate per kg")
            if own is not None:
                row["how"] = (f"{how}; your rate {own:g}/ft (kg rate would give {pr[2]:g})" if pr
                              else f"{how}; your rate {own:g}/ft")
                rate = own
            else:
                row["how"] = f"{how}; {kgtxt}"
                rate = pr[2] if pr else None
        else:
            txt = job.get("transport", "") if row["job"] else _saved_rate(st.get("rates", {}), name)
            row["rate"] = txt
            rate = E.num(txt) if str(txt).strip() else None
        grp = ("panel" if name.startswith("Wall Panel") else "roof" if name.startswith("Roof Panel")
               else "tubes" if row["pipe"] else "labour" if name in LABOUR else "other")
        used = grp in QTYPES[qtype]
        row["out"] = not used                          # not in this quotation type (still priced on the Rates tab)
        if rate is None:
            row["amt"] = ""
            if used:
                missing.append(name)
        else:
            amt = qty * rate
            row["amt"] = f"{amt:,.0f}"
            if grp == "panel":
                panel += amt
            elif grp == "roof":
                roof += amt
            elif grp == "tubes":
                tubes += amt
            elif grp == "labour":
                labour += amt
            else:
                other += amt
        row["csv"] = [name, uom, qty, E.nice(rate) if rate is not None else "",
                      E.nice(qty * rate) if rate is not None else "", row["how"]]
        row["qtyt"] = f"{qty:,}" if isinstance(qty, int) else f"{qty:,.2f}"
        out.append(row)
    cust = []
    csv_custom = []
    for c in st.get("custom", []):
        q, rt = E.num(c.get("qty", "")), E.num(c.get("rate", ""))
        if str(c.get("name", "")).strip():                 # as the laptop's "Copy list" / CSV
            csv_custom.append([c["name"].strip(), str(c.get("uom", "")).strip(), E.nice(q) if q is not None else "",
                               E.nice(rt) if rt is not None else "",
                               E.nice(q * rt) if q is not None and rt is not None else "", "added by hand"])
        if q is not None and rt is not None:
            cust.append(f"{q * rt:,.0f}")
            other += q * rt
        else:
            cust.append("")
            if str(c.get("name", "")).strip() and "other" in QTYPES[qtype]:
                missing.append(c["name"].strip())
    lay = LAST.get("layout")
    mode = st.get("quote_cfg", {}).get("area_mode", "floor")
    mode = mode if mode in E.AREA_MODES else "floor"
    area = E.quote_area(lay, mode) if lay else 0.0
    inc = QTYPES[qtype]
    parts_ = dict(panel=panel, roof=roof, tubes=tubes, labour=labour, other=other)
    allmat = panel + roof + tubes + labour + other
    mat = sum(v for k, v in parts_.items() if k in inc)
    misc, misc_amt = 0.0, []
    for m in st.get("misc", []):
        rt = E.num(m.get("rate", ""))
        if rt is None:
            misc_amt.append("")
            continue
        misc_amt.append(f"{rt * area:,.0f}")
        misc += rt * area
    if "misc" not in inc:
        misc = 0.0
    tot = mat + misc
    mg = E.num(job.get("margin", ""))
    mg = E.QUOTE_MARGIN if mg is None else mg
    profit = tot * mg / 100
    price = tot + profit
    exact = price / area if area > 0 else 0.0
    rate = E.ceil_to(exact, E.QUOTE_ROUND) if exact > 0 else 0
    est = area * rate
    q = dict(panel=f"{panel:,.0f}", roof=f"{roof:,.0f}", other=f"{other:,.0f}", mat=f"{mat:,.0f}",
             tubes=f"{tubes:,.0f}", labour=f"{labour:,.0f}", qtype=qtype, inc=sorted(inc),
             misc=f"{misc:,.0f}", cost=f"{tot:,.0f}", margin=f"{mg:g}", profit=f"{profit:,.0f}",
             price=f"{price:,.0f}", area=f"{area:,.2f}".rstrip("0").rstrip("."), exact=f"{exact:,.2f}",
             rate=f"{rate:,.0f}", est=f"{est:,.0f}", rate_num=rate,
             round_diff=f"{est - price:+,.0f}" if area else "", area_num=area, area_mode=mode,
             area_label=E.AREA_MODES[mode],
             size=f"{E.AREA_MODES[mode]}: {E.area_how(lay, mode)}" if lay else "enter the room first")
    LAST["custom"] = st.get("custom", [])
    items, items_num, prods = _items(st, job, kg, out)
    if qtype == "mat":                             # material quotation: the item list is the quotation
        missing = [x["name"] for x in items if x["amt"] == "" and x["name"]]
    q.update(items=items, items_num=items_num, items_total=f"{items_num:,.0f}")
    LAST["items"] = items
    return json.dumps(dict(rows=out, products=prods, custom=cust, misc=misc_amt, missing=missing, quote=q,
                           csv=[r["csv"] for r in out] + csv_custom,
                           total=f"Wall panels {panel:,.0f}   Roof panels {roof:,.0f}   Everything else "
                                 f"{tubes + labour + other:,.0f}   TOTAL {allmat:,.0f}"))


def _rate_of(st, name, kg):
    """The Rates-tab price of any item (saved rate, own pipe rate or kg rate), or None."""
    if E.pipe_kg_ft(name) is not None:
        ownt = str(st.get("pipe_rates", {}).get(name, "")).strip()
        if ownt and E.num(ownt) is not None:
            return E.num(ownt)
        pr = E.pipe_rate(name, kg)
        return pr[2] if pr else None
    txt = _saved_rate(st.get("rates", {}), name)
    if not str(txt).strip():
        for c in st.get("custom", []):
            if str(c.get("name", "")).strip() == name:
                txt = c.get("rate", "")
    return E.num(txt) if str(txt).strip() else None


def _fq(x):
    return f"{x:,.0f}" if float(x).is_integer() else f"{x:,.2f}".rstrip("0")


def _items(st, job, kg, rows):
    """Material quotation lines (job mat_items). Blank qty = the room's qty, blank rate = the Rates-tab price."""
    room = {r["name"]: r for r in rows}
    cust_uom = {str(c.get("name", "")).strip(): str(c.get("uom", "")).strip() for c in st.get("custom", [])}
    out, tot = [], 0.0
    for m in job.get("mat_items", []) or []:
        name = str(m.get("name", "")).strip()
        r = room.get(name)
        qt, rt = str(m.get("qty", "")).strip(), str(m.get("rate", "")).strip()
        gone = False
        if qt:
            qty = E.num(qt)
        elif r is not None:
            qty = r["qty"]
        else:
            qty, gone = (0 if m.get("src") == "room" else None), m.get("src") == "room"
        rate = E.num(rt) if rt else _rate_of(st, name, kg)
        uom = str(m.get("uom", "")).strip() or (r["uom"] if r else cust_uom.get(name, ""))
        amt = qty * rate if qty is not None and rate is not None else None
        tot += amt or 0.0
        out.append(dict(name=name, uom=uom, qty_t=_fq(qty) if qty is not None else "", qty_auto=not qt,
                        rate_t=_fq(rate) if rate is not None else "", rate_auto=not rt and rate is not None,
                        amt=f"{amt:,.0f}" if amt is not None else "", gone=gone, qty=qty, rate=rate))
    names = set(room) | set(st.get("rates", {})) | set(st.get("pipe_rates", {})) | {n for n in cust_uom if n}
    prods = []
    for n in sorted(names, key=str.lower):
        rr = _rate_of(st, n, kg)
        prods.append(dict(name=n, uom=room[n]["uom"] if n in room else cust_uom.get(n, ""),
                          rate=_fq(rr) if rr is not None else ""))
    return out, tot, prods


def terms_for(cfg, qtype, off, add):
    """Terms printed on a quotation: the saved list for the quotation type (old settings: the payment notes),
    minus the ones unticked for this quotation, plus this quotation's own, then the shared boxes."""
    by = cfg.get("terms_by")
    if isinstance(by, dict):
        base = by.get(qtype if qtype in QTYPES else "both", [])
    else:
        base = cfg.get("notes", "").splitlines()
    off = {str(x).strip() for x in off or []}
    terms = [str(x).strip() for x in base if str(x).strip() and str(x).strip() not in off]
    terms += [str(x).strip() for x in add or [] if str(x).strip()]
    terms += [cfg[k].strip() for k in ("validity", "completion", "exclusions", "tax") if str(cfg.get(k, "")).strip()]
    if str(cfg.get("bank", "")).strip():
        terms.append("Bank details: " + cfg["bank"].strip())
    return terms


# ---- PDF
class _Note:
    def __init__(self, lines):
        self.t = "\n".join(lines)

    def get(self, *a):
        return self.t


class _Rates:
    def __init__(self, custom):
        self.custom = [{k: _V(str(c.get(k, ""))) for k in ("name", "uom", "qty", "rate")} for c in custom]


class _Pdf:                                        # just enough of the laptop window for App.write_pdf
    write_pdf = E.App.write_pdf

    def __init__(self):
        self.last_p, self.layout, self.res = LAST.get("p"), LAST.get("layout"), LAST.get("res")   # None: no room yet
        self.note = _Note(LAST.get("notes", []))
        self.rates = _Rates(LAST.get("custom", []))


def make_pdf(js):
    """PDF window -> base64 PDF (quotation and/or material list, as on the laptop; no drawings yet).
    js: quote, materials, rate, job fields, points [[key, label, on, auto, spec]], extra [[desc, sqft, rate]],
    cfg (quote_cfg)."""
    d = json.loads(js)
    if not LAST.get("layout"):                     # no room yet: only a quotation made of typed lines
        if d.get("materials") or d.get("drawings"):
            raise ValueError("The material list and drawings need the room details. Untick them, or enter the room first.")
        d["room_line"] = False
    if not (d.get("quote") or d.get("materials") or d.get("drawings")):
        raise ValueError("Tick at least one thing to put in the PDF.")
    rt = E.num(d.get("rate", ""))
    room_line = bool(d.get("room_line", True)) or not d.get("quote")
    items = None
    if d.get("qtype") == "mat" and d.get("quote"):     # material quotation: the item list from the Quote tab, no room line
        items = [(x["name"], x["uom"], x["qty"], x["rate"]) for x in LAST.get("items", []) if x["name"]]
        if not items:
            raise ValueError("Add at least one item on the Quote tab (Material only).")
        room_line = False
    if d.get("quote") and room_line and (rt is None or rt <= 0):
        raise ValueError("Type the rate per sq ft.")
    extra = []
    for dsc, sq, rr in d.get("extra", []):
        dsc, sq, rr = str(dsc).strip(), str(sq).strip(), str(rr).strip()
        if not dsc and not rr:
            continue
        if (sq and E.num(sq) is None) or (rr and E.num(rr) is None):
            raise ValueError(f"Extra line: sqft and rate must be numbers: '{dsc}'.")
        extra.append((dsc, E.num(sq) if sq else None, E.num(rr) if rr else None))
    if d.get("quote") and not room_line and not extra and not items:
        raise ValueError("Without the room line, type at least one extra line.")
    cfg = d["cfg"]
    mode = cfg.get("area_mode", "floor")
    mode = mode if mode in E.AREA_MODES else "floor"
    points = []
    for key, lab, on, av, sv in d.get("points", []):
        if on and room_line:
            txt = ", ".join(x for x in (str(av).strip(), str(sv).strip()) if x)
            if txt:
                points.append((lab, txt))
    terms = terms_for(cfg, d.get("qtype", "both"), d.get("terms_off", []), d.get("terms_add", []))
    today = datetime.date.today()
    opts = dict(quote=bool(d.get("quote")), drawings=bool(d.get("drawings")), materials=bool(d.get("materials")), price=False,
                rate=rt or 0.0, extra=extra, points=points, terms=terms, cfg=cfg,
                to=d.get("to", ""), att=d.get("att", ""), project=d.get("project", ""),
                date=d.get("date", "") or f"{today.day}-{today:%b-%y}", heading=d.get("heading", ""),
                sub=d.get("sub", ""), room_line=room_line, items=items, area=E.quote_area(LAST["layout"], mode) if LAST.get("layout") else 0, area_mode=mode)
    path = os.path.join(tempfile.gettempdir(), "eps_out.pdf")
    _Pdf().write_pdf(path, opts)
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("ascii")


# ---- arrow keys in a box (laptop): Up/Down = 1, Ctrl = 0.1 or 1 inch
class _Box:
    def __init__(self, s, pos):
        self.s, self.pos = s, pos

    def get(self):
        return self.s

    def set(self, v):
        self.s = v

    def index(self, what):
        return self.pos

    def icursor(self, i):
        self.pos = i


def nudge(js):
    """{s, pos, mode ('len', 'num', 'int'), up, fine, blank (text or '')} -> {s, pos}."""
    d = json.loads(js)
    b = _Box(str(d.get("s", "")), int(d.get("pos", 0)))
    blank = None
    if str(d.get("blank", "")).strip():
        try:
            blank = E.parse_len(d["blank"])
        except ValueError:
            blank = None
    E.nudge(b, b, d.get("mode", "len"), bool(d.get("up")), bool(d.get("fine")), blank)
    return json.dumps(dict(s=b.s, pos=b.pos))


# ---- invoice maker: on its own, not tied to the room
_FONTS = {}


def _measure(s_, size, bold):
    if bold not in _FONTS:
        _FONTS[bold] = E.tkfont.Font(family="Helvetica", size=-100, weight="bold" if bold else "normal")
    return _FONTS[bold].measure(s_) * size / 100


def fmt_phone(s):
    return E.fmt_phone(s)


def invoice_no(cfg_js):
    cfg = json.loads(cfg_js)
    return E.next_invoice_no(cfg.get("inv_prefix", "INV-"), cfg.get("inv_next", "1"), cfg.get("inv_width", "3"))


def invoice(js):
    """Invoice sheet -> {pdf (base64), prefix, next, total}. js: no, date, to, att, project, ref,
    lines [[desc, qty, uom, rate]], paid, notes (text), bank, cfg (quote_cfg)."""
    d = json.loads(js)
    lines = []
    for dsc, qs, uom, rs in d.get("lines", []):
        dsc, qs, uom, rs = (str(x).strip() for x in (dsc, qs, uom, rs))
        if not (dsc or qs or rs):
            continue
        qty, rate = (E.num(qs) if qs else None), (E.num(rs) if rs else None)
        if (qs and qty is None) or (rs and rate is None):
            raise ValueError(f"Qty and rate must be numbers: '{dsc}'.")
        lines.append((dsc, qty, uom, rate))
    if not lines:
        raise ValueError("Type at least one line.")
    if not str(d.get("to", "")).strip():
        raise ValueError("Type who the invoice is for (Bill to).")
    ps = str(d.get("paid", "")).strip()
    paid = E.num(ps) if ps else None
    if ps and paid is None:
        raise ValueError("Advance / paid must be a number.")
    notes = [ln.strip() for ln in str(d.get("notes", "")).splitlines() if ln.strip()]
    if str(d.get("bank", "")).strip():
        notes.append("Bank details: " + d["bank"].strip())
    today = datetime.date.today()
    no = str(d.get("no", "")).strip() or invoice_no(json.dumps(d["cfg"]))
    q = dict(no=no, date=str(d.get("date", "")).strip() or f"{today.day}-{today:%b-%y}",
             to=d["to"].strip(), att=str(d.get("att", "")).strip(), project=str(d.get("project", "")).strip(),
             ref=str(d.get("ref", "")).strip(), lines=lines, paid=paid, notes=notes, cfg=d["cfg"])
    path = os.path.join(tempfile.gettempdir(), "eps_invoice.pdf")
    E.invoice_pdf(path, q, _measure)
    m = re.match(r"^(.*?)(\d+)$", no)
    nxt = dict(prefix=m.group(1), next=str(int(m.group(2)) + 1), width=str(len(m.group(2)))) if m else {}
    with open(path, "rb") as f:
        return json.dumps(dict(pdf=base64.b64encode(f.read()).decode("ascii"), no=no, **nxt))


# ---- drawings on the phone screen: the laptop drawing code, on upright canvases sized for a phone
PHONE_W = 560
DRAWINGS = ["Floor plan", "Roof framing", "Roof panels", "Cross section", "Long walls", "End walls"]


def _height(i, lay):
    W = PHONE_W
    if lay.get("kind") == "drywall":               # walls one above the other
        n = len(lay["elev"])
        sc = max(min((W - 70) / max(e["L"] for e in lay["elev"]), 26), 6)
        return 140 + n * (lay["H"] * sc + 56) + 40
    if i < 3:                                      # plan views: as tall as the room needs
        r = (lay["S"] + 2 * lay["ov"]) / (lay["L"] + 2 * lay["ov"])
        return min(max(W - 180, 1) * r + 250, W * 1.8)
    if i == 3:
        return W * 2.1
    hmax = max(lay["ridge"], lay["eave"]) * 12
    els = lay["elev"]
    if i == 4:
        show = [e for e in els if e["key"] in ("front", "back")]
        cols = 1
    else:
        show = [e for e in els if e["key"] in ("left", "partition", "right")]
        cols = 2 if len(show) > 1 else 1
    if not show:
        return 300
    wid = show[0]["width"]
    sc = (W - 90) / wid if cols == 1 else (W - 30 - 140) / (2 * wid)
    rows = (len(show) + cols - 1) // cols
    return 150 + rows * (hmax * sc + 150)


def drawing(i):
    """One drawing page as an SVG picture: [title, svg]."""
    lay = LAST.get("layout")
    if not lay:
        return json.dumps(["", ""])
    if lay.get("kind") == "drywall":
        cv = PC.PCanvas(PHONE_W, _height(0, lay))
        E.draw_drywall(cv, lay)
        return json.dumps(["Drywall walls", PC.SvgOut(cv).svg(), cv.marks])
    i %= len(DRAWINGS)
    fn = [lambda c: E.draw_plan(c, lay), lambda c: E.draw_roof(c, lay), lambda c: E.draw_roofpanels(c, lay),
          lambda c: E.draw_section(c, lay), lambda c: E.draw_elev(c, lay, "long"),
          lambda c: E.draw_elev(c, lay, "end")][i]
    cv = PC.PCanvas(PHONE_W, _height(i, lay))
    fn(cv)
    return json.dumps([DRAWINGS[i], PC.SvgOut(cv).svg(), cv.marks])
