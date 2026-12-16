#!/usr/bin/env python3
"""Kleiner PDF-Schreiber ohne Zusatzpakete (1.8.225) – für den Steckbrief eines Nodes als PDF.

Nur, was dafür nötig ist: DIN-A4-Seiten, die Standardschriften Helvetica, Helvetica-Bold und Courier (jeder PDF-Leser
hat sie, nichts wird eingebettet) mit der Windows-Zeichentabelle (cp1252: Umlaute, ß, €, „“, –, ·, ›, …), Zeilenumbruch
nach den echten Zeichenbreiten, Linien, Flächen und Kurven. Zeichen außerhalb der Tabelle (Emoji, viele Symbole) fallen
weg – die Standardschriften haben sie nicht. Seiteninhalte werden mit zlib gepackt.

Die Zeichenbreiten sind die der Adobe-Standardschriften (Tausendstel der Schriftgröße, Reihenfolge cp1252)."""
import re
import time
import zlib

PAGE_W, PAGE_H = 595.28, 841.89                     # DIN A4 in Punkt

_W_HELV = [
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    278,278,355,556,556,889,667,191,333,333,389,584,278,333,278,278,556,556,556,556,556,556,556,556,556,556,278,278,584,584,584,556,
    1015,667,667,722,722,667,611,778,722,278,500,667,556,833,722,778,667,778,722,667,611,722,667,944,667,667,611,278,278,278,469,556,
    333,556,556,500,556,556,278,556,556,222,222,500,222,833,556,556,556,556,333,500,278,556,500,722,500,500,500,334,260,334,584,350,
    556,350,222,556,333,1000,556,556,333,1000,667,333,1000,350,611,350,350,222,222,333,333,350,556,1000,333,1000,500,333,944,350,500,667,
    278,333,556,556,556,556,260,556,333,737,370,556,584,333,737,333,400,584,333,333,333,556,537,278,333,333,365,556,834,834,834,611,
    667,667,667,667,667,667,1000,722,667,667,667,667,278,278,278,278,722,722,778,778,778,778,778,584,778,722,722,722,722,667,667,611,
    556,556,556,556,556,556,889,500,556,556,556,556,278,278,278,278,556,556,556,556,556,556,556,584,611,556,556,556,556,500,556,500,
]
_W_HELV_B = [
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    278,333,474,556,556,889,722,238,333,333,389,584,278,333,278,278,556,556,556,556,556,556,556,556,556,556,333,333,584,584,584,611,
    975,722,722,722,722,667,611,778,722,278,556,722,611,833,722,778,667,778,722,667,611,722,667,944,667,667,611,333,278,333,584,556,
    333,556,611,556,611,556,333,611,611,278,278,556,278,889,611,611,611,611,389,556,333,611,556,778,556,556,500,389,280,389,584,350,
    556,350,278,556,500,1000,556,556,333,1000,667,333,1000,350,611,350,350,278,278,500,500,350,556,1000,333,1000,556,333,944,350,500,667,
    278,333,556,556,556,556,280,556,333,737,370,556,584,333,737,333,400,584,333,333,333,611,556,278,333,333,365,556,834,834,834,611,
    722,722,722,722,722,722,1000,722,667,667,667,667,278,278,278,278,722,722,778,778,778,778,778,584,778,722,722,722,722,667,667,611,
    556,556,556,556,556,556,889,556,556,556,556,556,278,278,278,278,611,611,611,611,611,611,611,584,611,611,611,611,611,556,611,556,
]
FONTS = {"F1": ("Helvetica", _W_HELV), "F2": ("Helvetica-Bold", _W_HELV_B), "F3": ("Courier", None)}
_DROP = re.compile("[\ufe0e\ufe0f\u200d]")      # Varianten- und Verbindungszeichen von Emoji


def clean(s):
    """Text auf das bringen, was die Standardschriften können: Unbekanntes fällt weg, doppelte Leerzeichen auch."""
    s = _DROP.sub("", str(s if s is not None else ""))
    s = s.replace("\u2192", "->").replace("\u2190", "<-").replace("\u2264", "<=").replace("\u2265", ">=").replace("\u2212", "-")
    b = s.encode("cp1252", "ignore").decode("cp1252")
    return re.sub(r"  +", " ", b).strip()


def width(s, font="F1", size=10):
    """Breite eines (schon bereinigten) Texts in Punkt."""
    name, w = FONTS[font]
    if w is None:                                   # Courier: alle Zeichen gleich breit
        return len(s) * 0.6 * size
    return sum(w[b] for b in s.encode("cp1252", "ignore")) * size / 1000.0


def wrap(s, w_max, font="F1", size=10):
    """Text in Zeilen von höchstens w_max Punkt umbrechen (an Leerzeichen, zu lange Wörter hart)."""
    out = []
    for para in clean_lines(s):
        words, line = para.split(" "), ""
        for wd in words:
            cand = wd if not line else line + " " + wd
            if width(cand, font, size) <= w_max:
                line = cand
                continue
            if line:
                out.append(line)
            while width(wd, font, size) > w_max:    # einzelnes Wort zu lang (z. B. Schlüssel): hart teilen
                n = len(wd)
                while n > 1 and width(wd[:n], font, size) > w_max:
                    n -= 1
                out.append(wd[:n])
                wd = wd[n:]
            line = wd
        out.append(line)
    return out or [""]


def clean_lines(s):
    return [clean(x) for x in str(s if s is not None else "").split("\n")]


def _hexs(s):
    return "<" + s.encode("cp1252", "ignore").hex() + ">"


def _num(v):
    return f"{v:.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)


def _rgb(c):
    return " ".join(_num(x / 255.0) for x in c)


class Doc:
    """Seiten mit Inhalt; Koordinaten wie gewohnt von oben (y wächst nach unten), intern umgerechnet."""

    def __init__(self, title="", author="Hesperos DX", footer=""):
        self.title, self.author, self.footer = title, author, footer
        self.pages = []
        self.cur = None
        self.new_page()

    def new_page(self):
        self.cur = []
        self.pages.append(self.cur)

    def _y(self, y):
        return PAGE_H - y

    def text(self, x, y, s, font="F1", size=10, color=(0, 0, 0)):
        """Eine Zeile Text; y ist die Grundlinie (von oben gemessen). s wird bereinigt."""
        s = clean(s)
        if s:
            self.cur.append(f"BT {_rgb(color)} rg /{font} {_num(size)} Tf {_num(x)} {_num(self._y(y))} Td {_hexs(s)} Tj ET")

    def line(self, x1, y1, x2, y2, w=0.5, color=(0, 0, 0)):
        self.cur.append(f"{_rgb(color)} RG {_num(w)} w {_num(x1)} {_num(self._y(y1))} m {_num(x2)} {_num(self._y(y2))} l S")

    def rect(self, x, y, w, h, fill=(230, 230, 230)):
        """Gefüllte Fläche, y = Oberkante."""
        self.cur.append(f"{_rgb(fill)} rg {_num(x)} {_num(self._y(y + h))} {_num(w)} {_num(h)} re f")

    def polyline(self, pts, w=1.0, color=(0, 0, 0)):
        if len(pts) < 2:
            return
        p = " ".join(f"{_num(x)} {_num(self._y(y))} {'m' if i == 0 else 'l'}" for i, (x, y) in enumerate(pts))
        self.cur.append(f"{_rgb(color)} RG {_num(w)} w 1 j 1 J {p} S")

    def bytes(self):
        """Das fertige PDF."""
        objs = []                                   # Objekt n steht an Stelle n-1

        def add(b):
            objs.append(b if isinstance(b, bytes) else b.encode("latin-1"))
            return len(objs)
        font_ids = {}
        for key, (name, _) in FONTS.items():
            font_ids[key] = add(f"<< /Type /Font /Subtype /Type1 /BaseFont /{name}"
                                + (" /Encoding /WinAnsiEncoding" if name != "Symbol" else "") + " >>")
        res = "<< /Font << " + " ".join(f"/{k} {v} 0 R" for k, v in font_ids.items()) + " >> >>"
        pages_id = len(objs) + 2 * len(self.pages) + 1
        kids = []
        n = len(self.pages)
        for i, content in enumerate(self.pages):
            ops = list(content)
            if self.footer:
                ops.append(f"BT 0.45 0.45 0.45 rg /F1 7.5 Tf 42 22 Td {_hexs(clean(self.footer))} Tj ET")
            pg = clean(f"{i + 1} / {n}")
            ops.append(f"BT 0.45 0.45 0.45 rg /F1 7.5 Tf {_num(PAGE_W - 42 - width(pg, 'F1', 7.5))} 22 Td {_hexs(pg)} Tj ET")
            data = zlib.compress("\n".join(ops).encode("latin-1"), 6)
            cid = add(b"<< /Length " + str(len(data)).encode() + b" /Filter /FlateDecode >>\nstream\n" + data + b"\nendstream")
            kids.append(add(f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {_num(PAGE_W)} {_num(PAGE_H)}] "
                            f"/Resources {res} /Contents {cid} 0 R >>"))
        assert add(f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>") == pages_id
        cat = add(f"<< /Type /Catalog /Pages {pages_id} 0 R >>")
        info = add("<< /Title " + _hexs(clean(self.title)) + " /Author " + _hexs(clean(self.author))
                   + " /Producer (Hesperos DX) /CreationDate (D:" + time.strftime("%Y%m%d%H%M%SZ", time.gmtime()) + ") >>")
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offs = []
        for i, o in enumerate(objs):
            offs.append(len(out))
            out += f"{i + 1} 0 obj\n".encode() + o + b"\nendobj\n"
        xref = len(out)
        out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
        out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
        out += f"trailer\n<< /Size {len(objs) + 1} /Root {cat} 0 R /Info {info} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
        return bytes(out)
