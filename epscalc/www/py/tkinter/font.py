"""Font measuring on the phone: Helvetica widths (1000 units per point size) for characters 32-255,
the same widths the PDF viewer uses for its built-in Helvetica."""
W = {False: [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584, 0, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 278, 333, 556, 556, 556, 556, 260, 556, 333, 737, 370, 556, 584, 333, 737, 552, 400, 549, 333, 333, 333, 576, 537, 333, 333, 333, 365, 556, 834, 834, 834, 611, 667, 667, 667, 667, 667, 667, 1000, 722, 667, 667, 667, 667, 278, 278, 278, 278, 722, 722, 778, 778, 778, 778, 778, 584, 778, 722, 722, 722, 722, 667, 667, 611, 556, 556, 556, 556, 556, 556, 889, 500, 556, 556, 556, 556, 278, 278, 278, 278, 556, 556, 556, 556, 556, 556, 556, 549, 611, 556, 556, 556, 556, 500, 556, 500],
     True: [278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556, 333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584, 0, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 1042, 278, 333, 556, 556, 556, 556, 280, 556, 333, 737, 370, 556, 584, 333, 737, 552, 400, 549, 333, 333, 333, 576, 556, 333, 333, 333, 365, 556, 834, 834, 834, 611, 722, 722, 722, 722, 722, 722, 1000, 722, 667, 667, 667, 667, 278, 278, 278, 278, 722, 722, 778, 778, 778, 778, 778, 584, 778, 722, 722, 722, 722, 667, 667, 611, 556, 556, 556, 556, 556, 556, 889, 556, 556, 556, 556, 556, 278, 278, 278, 278, 611, 611, 611, 611, 611, 611, 611, 549, 611, 611, 611, 611, 611, 556, 611, 556]}


def text_width(s, size, bold=False):
    t = W[bool(bold)]
    return sum(t[ord(c) - 32] if 32 <= ord(c) <= 255 else 556 for c in str(s)) * size / 1000.0


SCALING = 4 / 3                 # Tk points -> pixels, as on a 96 dpi screen


def _parse(font):
    if isinstance(font, str):                   # Tk form: "{Segoe UI} 8 bold" or "Helvetica 8"
        if font.startswith("{"):
            fam, _, tail = font[1:].partition("}")
            rest = tail.split()
        else:
            parts = font.split()
            fam, rest = (parts[0], parts[1:]) if parts else ("Helvetica", [])
    else:
        fam, rest = font[0], list(font[1:])
    size = int(rest[0]) if rest and str(rest[0]).lstrip("-").isdigit() else 9
    return fam, size, "bold" in [str(x) for x in rest[1:]], "italic" in [str(x) for x in rest[1:]]


class Font:
    def __init__(self, root=None, font=None, family="Helvetica", size=-12, weight="normal", slant="roman", **k):
        if font is not None:
            family, size, bold, ital = _parse(font)
        else:
            bold, ital = weight == "bold", slant == "italic"
        self.family, self.size, self.bold, self.ital = family, size, bold, ital
        self.px = -size if size < 0 else size * SCALING

    def measure(self, s):
        return round(text_width(s, self.px, self.bold))

    def actual(self, *a):
        return dict(family=self.family, size=self.size, weight="bold" if self.bold else "normal",
                    slant="italic" if self.ital else "roman")

    def metrics(self, what):
        return dict(linespace=round(self.px * 1.15), ascent=round(self.px * 0.905),
                    descent=round(self.px * 0.212))[what]
