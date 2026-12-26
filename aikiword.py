#!/usr/bin/python3
"""AIKIWORD - un piccolo editor di testo formattato (RTF/TXT) in stile WordPad."""
import ctypes
import os
import re
import sys
from collections import namedtuple

os.environ.setdefault("GSK_RENDERER", "cairo")  # niente GPU: meno memoria, avvio rapido

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Graphene, Gtk, Pango

APP_ID = "it.locale.Aikiword"
FONT = "Liberation Sans"  # stesse metriche di Arial
SIZES = [8, 9, 10, 11, 12, 13, 14, 16, 18, 20, 22, 24, 26, 28, 32, 36, 48, 72]
SPACINGS = [1.0, 1.15, 1.5, 2.0]
PAGE, PAD = 794, 76  # foglio A4 a 96 dpi, margini di 2 cm
COLORS = ["#000000", "#5e5c64", "#c01c28", "#e66100", "#b58900", "#26a269", "#1a5fb4", "#813d9c"]
MARKERS = ["#ffff00", "#8ff0a4", "#99ffff", "#ffbe6f", "#f9b0c3", "#dc8add", "#d0d0d0", "#ff7b72"]

# Formato di un carattere e di un paragrafo. Rientri in twip (1/1440 di pollice).
C = namedtuple("C", "font size b i u s script fg bg",
               defaults=(FONT, 11.0, False, False, False, False, 0, "", ""))
P = namedtuple("P", "align left first spacing", defaults=("left", 0, 0, 1.0))


def merge(runs):
    """Unisce i tratti vicini con lo stesso formato."""
    out = []
    for text, c, p in runs:
        if not text:
            continue
        if out and out[-1][1] == c and out[-1][2] == p:
            out[-1][0].append(text)
        else:
            out.append(([text], c, p))
    return [("".join(parts), c, p) for parts, c, p in out]


def clean(text):
    return (text.replace("\r\n", "\n").replace("\r", "\n").replace("\u2029", "\n")
            .replace("\x00", "").replace("\x0c", "\n"))


def tab_array(p, unit):
    """Tabulazioni ogni 1,27 cm; negli elenchi la prima cade sul rientro."""
    base = p.left + min(p.first, 0)
    stops = [-p.first] if p.first < 0 else []
    nxt = 720 - base % 720
    while stops and nxt <= stops[0]:
        nxt += 720
    stops += [nxt + 720 * k for k in range(24)]
    tabs = Pango.TabArray.new(len(stops), False)
    for k, s in enumerate(stops):
        tabs.set_tab(k, Pango.TabAlign.LEFT, int(s * unit * Pango.SCALE))
    return tabs


# ───────────────────────────── RTF: scrittura ─────────────────────────────

ALIGN_RTF = {"left": "ql", "center": "qc", "right": "qr", "fill": "qj"}
FALT = {"Liberation Sans": "Arial", "Liberation Serif": "Times New Roman",
        "Liberation Mono": "Courier New", "Carlito": "Calibri", "Caladea": "Cambria"}


def rtf_escape(text):
    out = []
    for ch in text:
        o = ord(ch)
        if ch in "\\{}":
            out.append("\\" + ch)
        elif ch == "\t":
            out.append("\\tab ")
        elif ch == "\u2028":
            out.append("\\line ")
        elif 32 <= o < 127:
            out.append(ch)
        elif o >= 127:
            raw = ch.encode("utf-16-le", "surrogatepass")
            for k in range(0, len(raw), 2):
                n = int.from_bytes(raw[k:k + 2], "little", signed=True)
                out.append(f"\\u{n}?")
    return "".join(out)


def to_rtf(runs, tail=P(), fragment=False):
    fonts, colors, body = [FONT], [], []

    def index(lst, x):
        if x not in lst:
            lst.append(x)
        return lst.index(x)

    def para(p):
        s = f"\\pard\\{ALIGN_RTF[p.align]}"
        if p.left:
            s += f"\\li{p.left}"
        if p.first:
            s += f"\\fi{p.first}"
        if p.spacing != 1:
            s += f"\\sl{round(p.spacing * 240)}\\slmult1"
        body.append(s + " ")

    def char(c):
        s = f"{{\\plain\\f{index(fonts, c.font)}\\fs{round(c.size * 2)}"
        for on, word in ((c.b, "\\b"), (c.i, "\\i"), (c.u, "\\ul"), (c.s, "\\strike"),
                         (c.script > 0, "\\super"), (c.script < 0, "\\sub")):
            if on:
                s += word
        if c.fg:
            s += f"\\cf{index(colors, c.fg) + 1}"
        if c.bg:
            s += f"\\highlight{index(colors, c.bg) + 1}"
        body.append(s + " ")

    # Ogni tratto sta in un gruppo { }: LibreOffice altrimenti perde il testo dopo un apice.
    start, last_p, last_c = True, None, None
    for text, c, p in runs:
        segs = text.split("\n")
        for k, seg in enumerate(segs):
            if k:
                body.append("\\par\n")
                start = True
                if k == len(segs) - 1 and not seg:
                    break
            if start:
                if p != last_p:
                    if last_c:
                        body.append("}")
                    para(p)
                    last_p, last_c = p, None
                start = False
            if c != last_c:
                if last_c:
                    body.append("}")
                char(c)
                last_c = c
            body.append(rtf_escape(seg))
    if last_c:
        body.append("}")
    if start and tail != last_p:
        para(tail)
    if not fragment:
        body.append("\\par\n")

    ftbl = ""
    for k, f in enumerate(fonts):
        alt = f"{{\\*\\falt {FALT[f]}}}" if f in FALT else ""
        ftbl += f"{{\\f{k}\\fnil\\fcharset0{alt} {rtf_escape(f)};}}"
    ctbl = "".join(f"\\red{int(x[1:3], 16)}\\green{int(x[3:5], 16)}\\blue{int(x[5:7], 16)};" for x in colors)
    return (f"{{\\rtf1\\ansi\\ansicpg1252\\uc1\\deff0{{\\fonttbl{ftbl}}}\n{{\\colortbl;{ctbl}}}\n"
            "\\paperw11906\\paperh16838\\margl1134\\margr1134\\margt1134\\margb1134\\deftab720\n"
            + "".join(body) + "}").encode("ascii")


# ───────────────────────────── RTF: lettura ─────────────────────────────

TOKEN = re.compile(rb"\\([A-Za-z]+)(-?\d+)? ?|\\'([0-9A-Fa-f]{2})|\\(.)|([{}])|[\r\n]+|([^\\{}\r\n]+)", re.S)
CHARSETS = {0: "cp1252", 77: "mac_roman", 128: "cp932", 129: "cp949", 134: "gbk", 136: "big5",
            161: "cp1253", 162: "cp1254", 163: "cp1258", 177: "cp1255", 178: "cp1256",
            186: "cp1257", 204: "cp1251", 222: "cp874", 238: "cp1250"}
CHARS = {"tab": "\t", "line": "\u2028", "emdash": "—", "endash": "–", "bullet": "•", "lquote": "‘",
         "rquote": "’", "ldblquote": "“", "rdblquote": "”", "emspace": "\u2003", "enspace": "\u2002"}
SKIP = {"stylesheet", "info", "fldinst", "themedata", "colorschememapping", "datastore", "latentstyles",
        "listtable", "listoverridetable", "rsidtbl", "generator", "xmlnstbl", "nonshppict", "pntxta",
        "pntxtb", "filetbl", "revtbl", "tc", "xe", "bkmkstart", "bkmkend", "template", "ftnsep",
        "ftnsepc", "aftnsep", "aftnsepc", "listname", "falt", "panose", "fontemb"}
LOSSY = {"pict", "object", "shp", "footnote", "annotation", "header", "headerl", "headerr", "headerf",
         "footer", "footerl", "footerr", "footerf", "do"}
UNDERLINE = {"ul", "uld", "uldash", "uldashd", "uldashdd", "uldb", "ulhwave", "ulth", "ulw", "ulwave",
             "ulldash", "ulthd", "ulthdash", "ululdbwave"}
SYMBOL = str.maketrans("ABGDEZHQIKLMNXOPRSTUFCYWabgdezhqiklmnxoprstufcyw\xb7\xa3\xb3\xb9\xbb\xa5\xd6\xc6",
                       "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩαβγδεζηθικλμνξοπρστυφχψω•≤≥≠≈∞√∅")
DINGS = {"\xa7": "▪", "\xd8": "➢", "\xfc": "✓", "\xe0": "→", "\xa8": "◻", "\xfe": "☑"}
CHAR0 = dict(fs=24, b=False, i=False, u=False, s=False, script=0, cf=0, hl=0, cb=0, hidden=False)
PARA0 = dict(al="left", li=0, fi=0, sl=0, slmult=0)


def from_rtf(data, fragment=False):
    """Restituisce (tratti, formato dell'ultimo paragrafo, contenuti_non_gestiti)."""
    fonts, colors = {}, []
    deff, codepage, lossy, star = 0, "cp1252", False, False
    st = dict(CHAR0, **PARA0, f=None, dest="text", uc=1)
    stack, runs, para = [], [], []
    pend, high, skip = bytearray(), None, 0
    rgb, fname, ended_par = None, "", False
    cache = {}

    def color(n):
        return colors[n] if 0 <= n < len(colors) else ""

    def fmt():
        key = (st["f"], st["fs"], st["b"], st["i"], st["u"], st["s"], st["script"], st["cf"], st["hl"] or st["cb"])
        if key not in cache:
            name, cs = fonts.get(deff if st["f"] is None else st["f"], (FONT, 0))
            if cs == 2 or not name:
                name = fonts.get(deff, (FONT, 0))[0] or FONT
                if fonts.get(deff, ("", 0))[1] == 2:
                    name = FONT
            fg, bg = color(st["cf"]), color(st["hl"] or st["cb"])
            cache[key] = C(name, max(st["fs"], 2) / 2, *key[2:7],
                           "" if fg == "#000000" else fg, "" if bg == "#ffffff" else bg)
        return cache[key]

    def pfmt():
        sp = 1.0
        if st["sl"] > 0 and st["slmult"]:
            sp = min(max(round(st["sl"] / 240, 2), 0.7), 4.0)
        left = max(st["li"], 0)
        return P(st["al"], left, max(st["fi"], -left), sp)

    def put(text):
        nonlocal ended_par, fname
        if st["dest"] == "font":
            fname += text
        elif st["dest"] == "text" and not st["hidden"] and text:
            para.append((text, fmt()))
            ended_par = False

    def symbol(text):
        name, cs = fonts.get(deff if st["f"] is None else st["f"], ("", 0))
        if st["dest"] != "text" or (cs != 2 and not any("\uf000" <= x <= "\uf0ff" for x in text)):
            return text
        text = "".join(chr(ord(x) & 0xFF) if "\uf000" <= x <= "\uf0ff" else x for x in text)
        if "ding" in name.lower():
            return "".join(DINGS.get(x, x if x.isspace() else "•") for x in text)
        return text.translate(SYMBOL)

    def flush():
        if pend:
            cs = fonts.get(deff if st["f"] is None else st["f"], ("", 1))[1]
            enc = codepage if st["dest"] != "text" else CHARSETS.get(cs, codepage)
            put(symbol(bytes(pend).decode("cp1252" if cs == 2 else enc, "replace")))
            pend.clear()

    def end_par():
        nonlocal para, ended_par
        if st["dest"] != "text":
            return
        p = pfmt()
        runs.extend((t, c, p) for t, c in para)
        runs.append(("\n", fmt(), p))
        para, ended_par = [], True

    pos, size = 0, len(data)
    while pos < size:
        m = TOKEN.match(data, pos)
        if not m:
            pos += 1
            continue
        pos = m.end()
        word, num, hexa, sym, brace, plain = m.groups()
        if plain is not None or hexa:
            raw = plain if plain is not None else bytes([int(hexa, 16)])
            if skip:
                cut = min(skip, len(raw))
                raw, skip = raw[cut:], skip - cut
            if st["dest"] == "color":
                for ch in raw:
                    if ch == 59:  # ;
                        colors.append("#%02x%02x%02x" % tuple(rgb) if rgb else "")
                        rgb = None
            elif st["dest"] != "skip":
                pend += raw
            continue
        if word is None and sym is None and brace is None:
            continue  # a capo nel sorgente
        flush()
        if brace:
            skip, star = 0, False
            if brace == b"{":
                stack.append(st)
                st = dict(st)
            else:
                if st["dest"] == "font" and fname:
                    fonts[st["f"]] = (fname.split(";")[0].strip(), st.get("cs", 1))
                    fname = ""
                if not stack:
                    break
                st = stack.pop()
                if not stack:
                    break
            continue
        if sym is not None:
            if sym == b"*":
                star = True
            elif skip:
                skip -= 1
            elif sym in b"\r\n":
                end_par()
            else:
                put({b"~": "\xa0", b"_": "\u2011", b"-": ""}.get(sym, sym.decode("latin-1") if sym in b"\\{}" else ""))
            continue

        w = word.decode()
        n = int(num) if num else None
        on = n != 0
        starred, star = star, False
        if w == "bin":
            pos += max(n or 0, 0)
        elif st["dest"] == "skip":
            if w == "result":  # testo alternativo di un oggetto incorporato
                st["dest"] = "text"
        elif starred or w in SKIP or w in LOSSY:
            if w in LOSSY or w == "shppict":
                lossy = True
            st["dest"] = "skip"
        elif w == "fonttbl":
            st["dest"] = "font"
        elif w == "colortbl":
            st["dest"], rgb = "color", None
        elif w in ("red", "green", "blue"):
            rgb = rgb or [0, 0, 0]
            rgb[("red", "green", "blue").index(w)] = min(max(n or 0, 0), 255)
        elif w == "u":
            v = (n or 0) & 0xFFFF
            skip = st["uc"]
            if 0xD800 <= v < 0xDC00:
                high = v
            elif 0xDC00 <= v < 0xE000:
                if high:
                    put(chr(0x10000 + ((high - 0xD800) << 10) + v - 0xDC00))
                high = None
            elif v:
                put(symbol(clean(chr(v))))
        elif w == "uc":
            st["uc"] = max(n or 0, 0)
        elif w == "f":
            if st["dest"] == "font" and fname:  # tabella caratteri senza gruppi
                fonts[st["f"]] = (fname.split(";")[0].strip(), st.get("cs", 1))
                fname = ""
            st["f"] = n or 0
        elif w == "fcharset":
            st["cs"] = n or 0
        elif w == "ansicpg":
            try:
                b"".decode(f"cp{n}")
                "".encode(f"cp{n}")
                codepage = "utf-8" if n == 65001 else f"cp{n}"
            except LookupError:
                pass
        elif w == "mac":
            codepage = "mac_roman"
        elif w == "deff":
            deff = n or 0
        elif w in CHARS:
            put(CHARS[w])
        elif w in ("par", "sect"):
            end_par()
        elif w in ("cell", "nestcell"):
            lossy = True
            put("\t")
        elif w in ("row", "nestrow"):
            lossy = True
            end_par()
        elif w == "page":
            lossy = True
        elif w == "plain":
            st.update(CHAR0, f=None)
        elif w == "pard":
            st.update(PARA0)
        elif w == "fs":
            st["fs"] = n or 24
        elif w in ("b", "i"):
            st[w] = on
        elif w in UNDERLINE:
            st["u"] = on
        elif w == "ulnone":
            st["u"] = False
        elif w in ("strike", "striked"):
            st["s"] = on
        elif w == "super":
            st["script"] = 1 if on else 0
        elif w == "sub":
            st["script"] = -1 if on else 0
        elif w == "nosupersub":
            st["script"] = 0
        elif w in ("up", "dn"):
            st["script"] = (1 if w == "up" else -1) if n is None or n > 0 else 0
        elif w == "cf":
            st["cf"] = n or 0
        elif w == "highlight":
            st["hl"] = n or 0
        elif w in ("chcbpat", "cb"):
            st["cb"] = n or 0
        elif w in ("v", "deleted"):
            st["hidden"] = on
        elif w in ("ql", "qc", "qr", "qj"):
            st["al"] = {"ql": "left", "qc": "center", "qr": "right", "qj": "fill"}[w]
        elif w in ("li", "fi", "sl", "slmult"):
            st[w] = n or 0
    flush()

    p = pfmt()
    if para:
        runs.extend((t, c, p) for t, c in para)
    elif ended_par and not fragment and runs:
        p = runs.pop()[2]  # l'ultimo \par chiude il documento, non apre una riga nuova
    return merge(runs), p, lossy


# ───────────────────────────── Documento ─────────────────────────────

LIST = re.compile(r"(?:[•▪◦‣➢✓–]|(\d{1,3})[.)])\t")
JUST = {"left": Gtk.Justification.LEFT, "center": Gtk.Justification.CENTER,
        "right": Gtk.Justification.RIGHT, "fill": Gtk.Justification.FILL}


class Group:
    def __init__(self, tail):
        self.ops, self.tail0, self.tail1 = [], tail, tail


class Doc:
    """Buffer in cui ogni carattere ha esattamente un tag C e un tag P, con annulla/ripeti."""

    def __init__(self, changed=lambda: None, moved=lambda: None):
        self.changed, self.moved = changed, moved
        self.buf = Gtk.TextBuffer(enable_undo=False)
        self.fmt, self.zoom, self.busy = {}, 1.0, False
        self.c, self.tail = C(), P()
        self.pend = self.dpend = None
        self.reset_undo()
        b = self.buf
        b.connect("insert-text", self._ins_pre)
        b.connect_after("insert-text", self._ins_post)
        b.connect("delete-range", self._del_pre)
        b.connect_after("delete-range", self._del_post)
        b.connect("apply-tag", self._foreign_tag)
        b.connect("begin-user-action", self._begin)
        b.connect("end-user-action", self._end)
        b.connect("notify::cursor-position", self._cursor)

    # posizioni
    def at(self, off):
        return self.buf.get_iter_at_offset(off)

    def length(self):
        return self.buf.get_char_count()

    def cursor(self):
        return self.buf.props.cursor_position

    def selection(self):
        s = self.buf.get_selection_bounds()
        return (s[0].get_offset(), s[1].get_offset()) if s else None

    def line(self, off):
        """(inizio, fine senza a capo, fine con a capo) della riga che contiene off."""
        s = self.at(off)
        s.set_line_offset(0)
        e = s.copy()
        if not e.ends_line():
            e.forward_to_line_end()
        n = e.copy()
        n.forward_char()
        return s.get_offset(), e.get_offset(), n.get_offset()

    def text(self, a, b):
        return self.buf.get_text(self.at(a), self.at(b), True)

    # formati
    def fmt_at(self, it):
        c = p = None
        for t in it.get_tags():
            f = self.fmt.get(t.props.name)
            if isinstance(f, C):
                c = f
            elif f is not None:
                p = f
        return c or C(), p or P()

    def p_at(self, off):
        it = self.at(off)
        it.set_line_offset(0)
        return self.tail if it.is_end() else self.fmt_at(it)[1]

    def style(self, tag, f):
        z = self.zoom
        if isinstance(f, C):
            tag.props.size_points = f.size * z * (0.65 if f.script else 1)
            tag.props.rise = int(f.script * f.size * z * (0.35 if f.script > 0 else 0.15) * Pango.SCALE)
        else:
            tag.props.left_margin = round((PAD + (f.left + min(f.first, 0)) / 15) * z)
            tag.props.indent = round(f.first / 15 * z)
            tag.props.tabs = tab_array(f, z / 15)

    def tag(self, f):
        name = type(f).__name__ + repr(tuple(f))
        if name not in self.fmt:
            if isinstance(f, C):
                kw = dict(family=f.font, weight=700 if f.b else 400,
                          style=Pango.Style.ITALIC if f.i else Pango.Style.NORMAL,
                          underline=Pango.Underline.SINGLE if f.u else Pango.Underline.NONE,
                          strikethrough=f.s)
                if f.fg:
                    kw["foreground"] = f.fg
                if f.bg:
                    kw["background"] = f.bg
            else:
                kw = dict(justification=JUST[f.align], line_height=f.spacing)
            self.style(self.buf.create_tag(name, **kw), f)
            self.fmt[name] = f
        return self.buf.get_tag_table().lookup(name)

    def set_zoom(self, z):
        self.zoom = z
        for name, f in self.fmt.items():
            self.style(self.buf.get_tag_table().lookup(name), f)

    def runs(self, a, b):
        out, it, end = [], self.at(a), self.at(b)
        while it.compare(end) < 0:
            n = it.copy()
            if not n.forward_to_tag_toggle(None) or n.compare(end) > 0:
                n = end
            out.append((self.buf.get_text(it, n, True), *self.fmt_at(it)))
            it = n.copy()
        return merge(out)

    def _tag(self, a, runs):
        was, self.busy = self.busy, True
        n = sum(len(r[0]) for r in runs)
        self.buf.remove_all_tags(self.at(a), self.at(a + n))
        for text, c, p in runs:
            s, a = self.at(a), a + len(text)
            e = self.at(a)
            self.buf.apply_tag(self.tag(c), s, e)
            self.buf.apply_tag(self.tag(p), s, e)
        self.busy = was

    def format(self, a, b, fn):
        before = self.runs(a, b)
        after = merge([(t, *fn(c, p)) for t, c, p in before])
        if after != before:
            self._tag(a, after)
            self._rec(("fmt", a, before, after))

    def _fix_line(self, off):
        """Una riga ha un solo formato di paragrafo: quello del suo primo carattere."""
        s, _, n = self.line(off)
        if n > s:
            p = self.fmt_at(self.at(s))[1]
            self.format(s, n, lambda c, _: (c, p))

    # segnali del buffer
    def _ins_pre(self, _b, it, _text, _n):
        if not self.busy:
            self.pend = (self.c, self.p_at(it.get_offset()))

    def _ins_post(self, _b, it, text, n):
        if self.busy or not self.pend:
            return
        (c, p), self.pend = self.pend, None
        text = text.encode()[:n].decode() if n >= 0 else text
        end = it.get_offset()
        runs = [(text, c, p)]
        self._tag(end - len(text), runs)
        self._rec(("ins", end - len(text), runs))
        if end == self.length():
            self.tail = p
        self.c = c
        self.moved()

    def _del_pre(self, _b, s, e):
        if not self.busy:
            a, b = s.get_offset(), e.get_offset()
            keep = b - a > 1 or self.cursor() != a
            self.dpend = (a, self.runs(a, b), self.p_at(a), self.fmt_at(s)[0] if keep else None)

    def _del_post(self, _b, _s, _e):
        if self.busy or not self.dpend:
            return
        (a, runs, p, c), self.dpend = self.dpend, None
        self._rec(("del", a, runs))
        if self.line(a)[0] == self.length():
            self.tail = p
        else:
            self._fix_line(a)
        if c:
            self.c = c
        self.moved()

    def _foreign_tag(self, buf, tag, s, e):
        """Tag applicati da GTK (trascinamento, incolla col tasto centrale)."""
        if self.busy:
            return
        buf.stop_emission_by_name("apply-tag")
        f = self.fmt.get(tag.props.name)
        if isinstance(f, C):
            self.format(s.get_offset(), e.get_offset(), lambda c, p: (f, p))

    def _cursor(self, *_):
        if self.busy or self.pend or self.dpend:
            return
        self.sync_c()
        self.moved()

    def sync_c(self):
        sel = self.selection()
        it = self.at(sel[0] if sel else self.cursor())
        if not sel and (it.is_end() or not it.starts_line()):  # riga finale vuota: come quella sopra
            it.backward_char()
        if not it.is_end():
            self.c = self.fmt_at(it)[0]

    # annulla / ripeti
    def reset_undo(self):
        self.done, self.undone, self.group = [], [], None
        self.base = self.saved = object()
        self.joinable = False

    def _top(self):
        return self.done[-1] if self.done else self.base

    @property
    def modified(self):
        return self._top() is not self.saved

    def mark_saved(self):
        self.saved, self.joinable = self._top(), False

    def _begin(self, *_):
        self.group = Group(self.tail)

    def _rec(self, op):
        if self.group:
            self.group.ops.append(op)
        else:
            g = Group(self.tail)
            g.ops.append(op)
            self._commit(g)

    def _end(self, *_):
        g, self.group = self.group, None
        if g and (g.ops or g.tail0 != self.tail):
            self._commit(g)

    def _commit(self, g):
        g.tail1 = self.tail
        self.undone.clear()
        if not self._join(g):
            self.done.append(g)
            if len(self.done) > 1000:
                del self.done[0]
                self.base = object()
        self.joinable = len(g.ops) == 1
        self.changed()

    def _join(self, g):
        """Raggruppa la digitazione: si annulla parola per parola."""
        if not (self.joinable and self.done and len(g.ops) == 1 and len(self.done[-1].ops) == 1):
            return False
        old, new = self.done[-1].ops[0], g.ops[0]
        if old[0] != new[0] or old[0] == "fmt" or sum(len(r[0]) for r in new[2]) != 1:
            return False
        ch, prev = new[2][0][0], old[2][-1][0][-1]
        if ch == "\n" or prev == "\n":
            return False
        if new[0] == "ins":
            if new[1] != old[1] + sum(len(r[0]) for r in old[2]) or (prev.isspace() and not ch.isspace()):
                return False
            op = ("ins", old[1], merge(old[2] + new[2]))
        elif new[1] == old[1] - 1:
            op = ("del", new[1], merge(new[2] + old[2]))
        else:
            return False
        self.done[-1].ops[0] = op
        self.done[-1].tail1 = g.tail1
        return True

    def _put(self, a, runs):
        self.buf.insert(self.at(a), "".join(r[0] for r in runs))
        self._tag(a, runs)

    def _cut(self, a, runs):
        self.buf.delete(self.at(a), self.at(a + sum(len(r[0]) for r in runs)))

    def step(self, back):
        src, dst = (self.done, self.undone) if back else (self.undone, self.done)
        if not src:
            return
        g = src.pop()
        self.busy, where = True, None
        for op in (reversed(g.ops) if back else g.ops):
            kind, a = op[0], op[1]
            size = sum(len(r[0]) for r in op[2])
            if kind == "fmt":
                self._tag(a, op[2] if back else op[3])
                where = a + size if where is None else where
            elif (kind == "ins") == back:
                self._cut(a, op[2])
                where = a
            else:
                self._put(a, op[2])
                where = a + size
        self.tail = g.tail0 if back else g.tail1
        if where is not None:
            self.buf.place_cursor(self.at(where))
        self.busy = False
        dst.append(g)
        self.joinable = False
        self.sync_c()
        self.changed()
        self.moved()

    # operazioni
    def load(self, runs, tail=P()):
        self.busy = True
        self.buf.set_text("".join(r[0] for r in runs))
        self._tag(0, runs)
        self.tail = tail
        self.buf.place_cursor(self.at(0))
        self.busy = False
        self.reset_undo()
        self.c = runs[0][1] if runs else C()
        self.changed()
        self.moved()

    def set_c(self, **kw):
        sel = self.selection()
        if sel:
            self.buf.begin_user_action()
            self.format(*sel, lambda c, p: (c._replace(**kw), p))
            self.buf.end_user_action()
        self.c = self.c._replace(**kw)
        self.moved()

    def lines(self):
        """Inizi delle righe selezionate (o di quella del cursore)."""
        a, b = self.selection() or (self.cursor(),) * 2
        out, off = [], self.line(a)[0]
        while True:
            out.append(off)
            nxt = self.line(off)[2]
            if nxt >= b or nxt == off or nxt == self.line(off)[1]:
                return out
            off = nxt

    def set_line_p(self, off, fn):
        s, _, n = self.line(off)
        if s == n:
            self.tail = fn(self.tail)
        else:
            self.format(s, n, lambda c, p: (c, fn(p)))

    def set_p(self, fn):
        self.buf.begin_user_action()
        for off in self.lines():
            self.set_line_p(off, fn)
        self.buf.end_user_action()
        self.moved()

    def replace(self, a, b, text):
        """Sostituisce [a, b) mantenendo il formato del primo carattere."""
        it = self.at(a)
        c = self.fmt_at(it)[0] if not it.is_end() else self.c
        if b > a:
            self.buf.delete(self.at(a), self.at(b))
        self.c = c
        if text:
            self.buf.insert(self.at(a), text)

    def insert_runs(self, runs):
        """Incolla testo formattato al posto della selezione."""
        self.buf.begin_user_action()
        sel = self.selection()
        if sel:
            self.buf.delete(self.at(sel[0]), self.at(sel[1]))
        a = self.cursor()
        if not any("\n" in r[0] for r in runs):
            here = self.p_at(a)
            runs = [(t, c, here) for t, c, _ in runs]
        runs = merge(runs)
        n = sum(len(r[0]) for r in runs)
        if n:
            self.busy = True
            self._put(a, runs)
            self.busy = False
            self._rec(("ins", a, runs))
            if a + n == self.length():
                self.tail = runs[-1][2]
            self._fix_line(a)
            self._fix_line(a + n)
            self.c = runs[-1][1]
        self.buf.end_user_action()
        self.moved()

    # elenchi
    def prefix(self, off):
        s, e, _ = self.line(off)
        return LIST.match(self.text(s, min(e, s + 6)))

    def _unlist(self, off):
        m = self.prefix(off)
        if m:
            self.replace(off, off + m.end(), "")
        self.set_line_p(off, lambda p: p._replace(left=max(p.left - 720, 0), first=0))

    def _relist(self, off, mark):
        m = self.prefix(off)
        self.replace(off, off + (m.end() if m else 0), mark)
        self.set_line_p(off, lambda p: p._replace(left=max(p.left, 720), first=-360))

    def list_kind(self):
        m = self.prefix(self.lines()[0])
        return None if not m else "num" if m.group(1) else "dot"

    def toggle_list(self, kind):
        self.buf.begin_user_action()
        starts = self.lines()
        found = [self.prefix(o) for o in starts]
        off_all = all(m and bool(m.group(1)) == (kind == "num") for m in found)
        line = self.at(starts[0]).get_line()
        for k in range(len(starts)):
            off = self.buf.get_iter_at_line(line + k)[1].get_offset()
            if off_all:
                self._unlist(off)
            else:
                self._relist(off, f"{k + 1}.\t" if kind == "num" else "•\t")
        self.buf.end_user_action()
        self.moved()

    def enter(self):
        """Invio dentro un elenco: continua l'elenco, o lo chiude se la voce è vuota."""
        s, e, _ = self.line(self.cursor())
        m = self.prefix(s)
        if self.selection() or not m or self.cursor() < s + m.end():
            return False
        self.buf.begin_user_action()
        if e == s + m.end():
            self._unlist(s)
        else:
            num = m.group(1)
            mark = m.group(0).replace(num, str(int(num) + 1)) if num else m.group(0)
            self.replace(self.cursor(), self.cursor(), "\n" + mark)
            if num:
                self._renumber(self.line(self.cursor())[2], int(num) + 2)
        self.buf.end_user_action()
        return True

    def _renumber(self, off, n):
        while off < self.length():
            m = self.prefix(off)
            if not m or not m.group(1):
                return
            if int(m.group(1)) != n:
                self.replace(off, off + len(m.group(1)), str(n))
            off, n = self.line(off)[2], n + 1

    def backspace(self):
        s = self.line(self.cursor())[0]
        m = self.prefix(s)
        if self.selection() or not m or self.cursor() != s + m.end():
            return False
        self.buf.begin_user_action()
        self._unlist(s)
        self.buf.end_user_action()
        return True


# ───────────────────────────── Stampa / PDF ─────────────────────────────

def pointer(obj):
    fn = ctypes.pythonapi.PyCapsule_GetPointer
    fn.restype, fn.argtypes = ctypes.c_void_p, [ctypes.py_object, ctypes.c_char_p]
    return fn(obj.__gpointer__, None)


class Printer:
    """Impagina con Pango. Usa ctypes per cairo così non serve python3-gi-cairo."""

    def __init__(self, runs, tail, name):
        self.paras, cur = [], []
        for text, c, p in runs:
            for k, seg in enumerate(text.split("\n")):
                if k:
                    self.paras.append((cur or [("", c, p)]))
                    cur = []
                if seg:
                    cur.append((seg, c, p))
        if cur:
            self.paras.append(cur)
        self.op = Gtk.PrintOperation(unit=Gtk.Unit.POINTS, job_name=name, embed_page_setup=True)
        setup = Gtk.PageSetup()
        for side in ("top", "bottom", "left", "right"):
            getattr(setup, f"set_{side}_margin")(20, Gtk.Unit.MM)
        self.op.set_default_page_setup(setup)
        self.op.connect("begin-print", self.begin)
        self.op.connect("draw-page", self.draw)

    def layout(self, ctx, para):
        _, c, p = para[0]
        esc, out = GLib.markup_escape_text, []
        for text, c, _ in para:
            size = c.size * (0.65 if c.script else 1)
            a = f'font_family="{esc(c.font)}" size="{int(size * 1024)}"'
            a += ' weight="bold"' * c.b + ' style="italic"' * c.i + ' underline="single"' * c.u
            a += ' strikethrough="true"' * c.s
            if c.script:
                a += f' rise="{int(c.script * c.size * (0.35 if c.script > 0 else 0.15) * 1024)}"'
            a += f' foreground="{c.fg}"' * bool(c.fg) + f' background="{c.bg}"' * bool(c.bg)
            if p.spacing != 1:
                a += f' line_height="{p.spacing}"'
            out.append(f"<span {a}>{esc(text)}</span>")
        lay = ctx.create_pango_layout()
        desc = Pango.FontDescription()
        desc.set_family(c.font)
        desc.set_size(int(c.size * Pango.SCALE))
        lay.set_font_description(desc)
        x = (p.left + min(p.first, 0)) / 20
        lay.set_width(int(max(ctx.get_width() - x, 36) * Pango.SCALE))
        lay.set_wrap(Pango.WrapMode.WORD_CHAR)
        lay.set_indent(int(p.first / 20 * Pango.SCALE))
        lay.set_tabs(tab_array(p, 1 / 20))
        lay.set_alignment({"center": Pango.Alignment.CENTER, "right": Pango.Alignment.RIGHT}
                          .get(p.align, Pango.Alignment.LEFT))
        lay.set_justify(p.align == "fill")
        lay.set_markup("".join(out), -1)
        return lay, x

    def begin(self, op, ctx):
        self.pages, page, y, height = [], [], 0, ctx.get_height()
        for para in self.paras:
            lay, x = self.layout(ctx, para)
            it, k = lay.get_iter(), 0
            while True:
                rect = it.get_line_extents()[1]
                h = rect.height / Pango.SCALE
                if y + h > height and page:
                    self.pages.append(page)
                    page, y = [], 0
                base = (it.get_baseline() - rect.y) / Pango.SCALE
                page.append((lay, k, x + rect.x / Pango.SCALE, y + base))
                y, k = y + h, k + 1
                if not it.next_line():
                    break
        self.pages.append(page)
        op.set_n_pages(len(self.pages))

    def draw(self, _op, ctx, nr):
        ptr, dbl = ctypes.c_void_p, ctypes.c_double
        gtk = ctypes.CDLL("libgtk-4.so.1")
        pango = ctypes.CDLL("libpango-1.0.so.0")
        pc = ctypes.CDLL("libpangocairo-1.0.so.0")
        cairo = ctypes.CDLL("libcairo.so.2")
        gtk.gtk_print_context_get_cairo_context.restype = ptr
        gtk.gtk_print_context_get_cairo_context.argtypes = [ptr]
        pango.pango_layout_get_line_readonly.restype = ptr
        pango.pango_layout_get_line_readonly.argtypes = [ptr, ctypes.c_int]
        pc.pango_cairo_show_layout_line.argtypes = [ptr, ptr]
        cairo.cairo_move_to.argtypes = [ptr, dbl, dbl]
        cr = gtk.gtk_print_context_get_cairo_context(pointer(ctx))
        for lay, k, x, y in self.pages[nr]:
            cairo.cairo_move_to(cr, x, y)
            pc.pango_cairo_show_layout_line(cr, pango.pango_layout_get_line_readonly(pointer(lay), k))

    def pdf(self, path, parent=None):
        self.op.set_export_filename(path)
        return self.op.run(Gtk.PrintOperationAction.EXPORT, parent)

    def dialog(self, parent):
        return self.op.run(Gtk.PrintOperationAction.PRINT_DIALOG, parent)


# ───────────────────────────── Interfaccia ─────────────────────────────

CSS = """
.desk { background: shade(@window_bg_color, 0.95); }
textview.page, textview.page text { background: #ffffff; color: #000000; caret-color: #000000; }
textview.page { border: 0 solid alpha(black, 0.14); border-width: 0 1px; }
textview.page text selection { background: alpha(@accent_bg_color, 0.35); color: inherit; }
.tools { padding: 4px 8px; }
.tools button { min-height: 28px; min-width: 28px; padding: 2px 4px; }
.status { padding: 0 8px; font-size: 0.88em; }
.status button { min-height: 22px; min-width: 22px; padding: 0 4px; }
.find { padding: 6px 8px; }
"""


def swatch(color):
    return f"<span foreground='{color}'>⬤</span>" if color else "–"


class Ruler(Gtk.Widget):
    """Righello in centimetri, allineato al testo."""

    def __init__(self, win):
        super().__init__(height_request=20)
        self.win = win

    def do_snapshot(self, snap):
        z, width, height = self.win.doc.zoom, self.get_width(), self.get_height()
        page = min(width, PAGE * z)
        x0 = (width - page) / 2 + PAD * z
        inner, cm = page - 2 * PAD * z, 96 / 2.54 * z
        fg = self.get_color()
        fg.alpha = 0.07
        snap.append_color(fg, Graphene.Rect().init(x0, 0, max(inner, 0), height))
        fg.alpha = 0.6
        k = 1
        while k * cm / 2 < inner:
            x = round(x0 + k * cm / 2)
            if k % 2:
                snap.append_color(fg, Graphene.Rect().init(x, height / 2 - 2, 1, 4))
            else:
                lay = self.create_pango_layout(str(k // 2))
                desc = Pango.FontDescription.from_string("Sans 7")
                lay.set_font_description(desc)
                w, h = lay.get_pixel_size()
                snap.save()
                snap.translate(Graphene.Point().init(x - w / 2, (height - h) / 2))
                snap.append_layout(lay, fg)
                snap.restore()
            k += 1


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, default_width=940, default_height=720)
        self.file = self.etag = None
        self.rtf, self.crlf, self.enc, self.lossy = True, False, "utf-8", False
        self.syncing, self.closing, self.count_id, self.css_key = False, False, 0, None
        self.doc = Doc(self.on_changed, self.on_moved)
        self.build()
        self.actions()
        self.connect("close-request", self.on_close)
        self.on_moved()
        self.on_changed()
        self.view.grab_focus()

    # costruzione
    def button(self, icon, tip, action=None, toggled=None):
        b = (Gtk.ToggleButton if toggled else Gtk.Button)(icon_name=icon, tooltip_text=tip, focus_on_click=False)
        b.add_css_class("flat")
        if action:
            b.set_action_name(action)
        if toggled:
            b.connect("toggled", lambda w: None if self.syncing else toggled(w.get_active()))
        return b

    def build(self):
        self.title = Adw.WindowTitle(title="Senza nome")
        head = Adw.HeaderBar(title_widget=self.title)
        for icon, tip, act in (("document-new-symbolic", "Nuovo (Ctrl+N)", "app.new"),
                               ("document-open-symbolic", "Apri (Ctrl+O)", "win.open"),
                               ("document-save-symbolic", "Salva (Ctrl+S)", "win.save")):
            head.pack_start(self.button(icon, tip, act))
        menu = Gio.Menu()
        for items in ((("Salva con nome…", "win.save-as"), ("Esporta in PDF…", "win.pdf"), ("Stampa…", "win.print")),
                      (("Trova e sostituisci", "win.find"), ("Incolla senza formato", "win.paste-plain")),
                      (("Apice", "win.super"), ("Pedice", "win.sub"), ("Togli formattazione", "win.clear")),
                      (("Informazioni su AIKIWORD", "app.about"),)):
            sec = Gio.Menu()
            for label, act in items:
                sec.append(label, act)
            menu.append_section(None, sec)
        head.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, primary=True,
                                     tooltip_text="Menu"))
        head.pack_end(self.button("edit-redo-symbolic", "Ripeti (Ctrl+Maiusc+Z)", "win.redo"))
        head.pack_end(self.button("edit-undo-symbolic", "Annulla (Ctrl+Z)", "win.undo"))

        self.view = Gtk.TextView(buffer=self.doc.buf, wrap_mode=Gtk.WrapMode.WORD_CHAR, vexpand=True)
        self.view.add_css_class("page")
        self.view.connect("copy-clipboard", lambda v: self.copy(v, "copy-clipboard"))
        self.view.connect("cut-clipboard", lambda v: self.copy(v, "cut-clipboard"))
        self.view.connect("paste-clipboard", self.paste)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key)
        self.view.add_controller(keys)
        self.clamp = Adw.ClampScrollable(child=self.view, unit=Adw.LengthUnit.PX)
        scroll = Gtk.ScrolledWindow(child=self.clamp, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        scroll.add_css_class("desk")
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL,
                                          propagation_phase=Gtk.PropagationPhase.CAPTURE)
        wheel.connect("scroll", self.on_wheel)
        scroll.add_controller(wheel)

        self.ruler = Ruler(self)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        body.append(self.ruler)
        body.append(scroll)
        shell = Adw.ToolbarView(content=body, top_bar_style=Adw.ToolbarStyle.RAISED)
        shell.add_top_bar(head)
        shell.add_top_bar(self.build_tools())
        shell.add_top_bar(self.build_find())
        shell.add_bottom_bar(self.build_status())
        self.set_content(shell)
        self.provider = Gtk.CssProvider()
        self.view.set_name(f"aikiword{id(self)}")
        Gtk.StyleContext.add_provider_for_display(self.get_display(), self.provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self.set_zoom(1.0)

        drop = Gtk.DropTarget.new(Gio.File, Gdk.DragAction.COPY)
        drop.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        drop.connect("drop", lambda _t, f, _x, _y: self.get_application().open_file(f, self) or True)
        shell.add_controller(drop)

    def build_tools(self):
        d = self.doc
        bar = Adw.WrapBox(child_spacing=2, line_spacing=2)
        bar.add_css_class("tools")

        def group(*widgets):
            box = Gtk.Box(spacing=1, margin_end=8)
            for w in widgets:
                box.append(w)
            bar.append(box)

        def dropdown(names, width, tip, chosen):
            model = Gtk.StringList.new(names)
            f = Gtk.SignalListItemFactory()
            f.connect("setup", lambda _f, it: it.set_child(
                Gtk.Label(xalign=0, width_chars=width, max_width_chars=width, ellipsize=Pango.EllipsizeMode.END)))
            f.connect("bind", lambda _f, it: it.get_child().set_label(it.get_item().get_string()))
            dd = Gtk.DropDown(model=model, factory=f, tooltip_text=tip, focus_on_click=False)
            dd.add_css_class("flat")

            def on_selected(w, _):
                if not self.syncing and w.get_selected_item():
                    chosen(w.get_selected_item().get_string())
                    self.view.grab_focus()
            dd.connect("notify::selected", on_selected)
            return dd, model

        names = sorted({f.get_name() for f in self.get_pango_context().list_families()}, key=str.lower)
        self.font, self.font_model = dropdown(names, 16, "Carattere", lambda s: d.set_c(font=s))
        self.font.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
        self.font.set_enable_search(True)
        self.font.set_search_match_mode(Gtk.StringFilterMatchMode.SUBSTRING)
        self.size, self.size_model = dropdown([str(s) for s in SIZES], 4, "Dimensione",
                                              lambda s: d.set_c(size=float(s.replace(",", "."))))
        group(self.font, self.size)

        self.toggles = {}
        specs = (("b", "bold", "Grassetto (Ctrl+B)"), ("i", "italic", "Corsivo (Ctrl+I)"),
                 ("u", "underline", "Sottolineato (Ctrl+U)"), ("s", "strikethrough", "Barrato"))
        for key, icon, tip in specs:
            self.toggles[key] = self.button(f"format-text-{icon}-symbolic", tip,
                                            toggled=lambda on, k=key: d.set_c(**{k: on}))
        group(*self.toggles.values())

        self.fg_label, fg = self.color_button("Colore del testo", COLORS, "fg")
        self.bg_label, bg = self.color_button("Evidenziatore", MARKERS, "bg")
        group(fg, bg)

        self.aligns = {}
        for key, tip in (("left", "Allinea a sinistra (Ctrl+L)"), ("center", "Centra (Ctrl+E)"),
                         ("right", "Allinea a destra (Ctrl+R)"), ("fill", "Giustifica (Ctrl+J)")):
            self.aligns[key] = self.button(f"format-justify-{key}-symbolic", tip,
                                           toggled=lambda _on, k=key: self.align(k))
        group(*self.aligns.values())

        self.lists = {
            "dot": self.button("view-list-bullet-symbolic", "Elenco puntato (Ctrl+Maiusc+L)",
                               toggled=lambda _on: d.toggle_list("dot")),
            "num": self.button("view-list-ordered-symbolic", "Elenco numerato",
                               toggled=lambda _on: d.toggle_list("num"))}
        less = self.button("format-indent-less-symbolic", "Riduci rientro", "win.less")
        more = self.button("format-indent-more-symbolic", "Aumenta rientro", "win.more")
        spacing = Gio.Menu()
        for s in SPACINGS:
            spacing.append(f"{s:g}".replace(".", ","), f"win.spacing({s})")
        self.spacing = Gtk.MenuButton(menu_model=spacing, tooltip_text="Interlinea", focus_on_click=False)
        self.spacing.add_css_class("flat")
        group(*self.lists.values(), less, more, self.spacing)
        return bar

    def color_button(self, tip, colors, key):
        label = Gtk.Label(use_markup=True)
        btn = Gtk.MenuButton(child=label, tooltip_text=tip, focus_on_click=False)
        btn.add_css_class("flat")
        pop = Gtk.Popover()
        grid = Gtk.Grid(row_spacing=2, column_spacing=2)

        def pick(value):
            pop.popdown()
            self.doc.set_c(**{key: "" if key == "fg" and value == "#000000" else value})
            self.view.grab_focus()

        for k, col in enumerate(colors):
            b = Gtk.Button(child=Gtk.Label(label=swatch(col), use_markup=True), tooltip_text=col)
            b.add_css_class("flat")
            b.connect("clicked", lambda _b, v=col: pick(v))
            grid.attach(b, k % 4, k // 4, 1, 1)
        none = Gtk.Button(label="Automatico" if key == "fg" else "Nessuno")
        none.connect("clicked", lambda _b: pick(""))
        other = Gtk.Button(label="Altro…")

        def custom(_b):
            pop.popdown()
            start = Gdk.RGBA()
            start.parse(getattr(self.doc.c, key) or colors[0])

            def done(dlg, res):
                try:
                    c = dlg.choose_rgba_finish(res)
                except GLib.Error:
                    return
                pick("#%02x%02x%02x" % tuple(round(x * 255) for x in (c.red, c.green, c.blue)))
            Gtk.ColorDialog(title=tip, with_alpha=False).choose_rgba(self, start, None, done)
        other.connect("clicked", custom)
        for b in (none, other):
            b.add_css_class("flat")
        grid.attach(none, 0, 2, 4, 1)
        grid.attach(other, 0, 3, 4, 1)
        pop.set_child(grid)
        btn.set_popover(pop)
        return label, btn

    def build_find(self):
        self.find_entry = Gtk.SearchEntry(placeholder_text="Trova", hexpand=True)
        self.repl_entry = Gtk.Entry(placeholder_text="Sostituisci con", hexpand=True)
        self.find_entry.connect("activate", lambda _e: self.find())
        self.find_entry.connect("next-match", lambda _e: self.find())
        self.find_entry.connect("previous-match", lambda _e: self.find(back=True))
        self.find_entry.connect("search-changed", lambda _e: self.find(here=True))
        self.repl_entry.connect("activate", lambda _e: self.replace_one())
        box = Gtk.Box(spacing=4)
        box.add_css_class("find")
        up = self.button("go-up-symbolic", "Precedente")
        up.connect("clicked", lambda _b: self.find(back=True))
        down = self.button("go-down-symbolic", "Successivo (Invio)")
        down.connect("clicked", lambda _b: self.find())
        one, every = Gtk.Button(label="Sostituisci"), Gtk.Button(label="Tutti")
        one.connect("clicked", lambda _b: self.replace_one())
        every.connect("clicked", lambda _b: self.replace_all())
        close = self.button("window-close-symbolic", "Chiudi (Esc)")
        close.connect("clicked", lambda _b: self.show_find(False))
        self.find_info = Gtk.Label()
        self.find_info.add_css_class("dim-label")
        for w in (self.find_entry, up, down, self.find_info, self.repl_entry, one, every, close):
            box.append(w)
        self.find_bar = Gtk.Revealer(child=box, transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN)
        self.find_bar.set_visible(False)
        esc = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        esc.connect("key-pressed", lambda _c, k, *_: k == Gdk.KEY_Escape and (self.show_find(False) or True))
        box.add_controller(esc)
        return self.find_bar

    def build_status(self):
        bar = Gtk.Box(spacing=4)
        bar.add_css_class("status")
        self.count = Gtk.Label(xalign=0, hexpand=True)
        self.count.add_css_class("dim-label")
        self.zoom_btn = Gtk.Button(action_name="win.zoom-reset", tooltip_text="Zoom al 100% (Ctrl+0)",
                                   focus_on_click=False)
        self.zoom_btn.add_css_class("flat")
        for w in (self.count, self.button("zoom-out-symbolic", "Riduci (Ctrl+−)", "win.zoom-out"), self.zoom_btn,
                  self.button("zoom-in-symbolic", "Ingrandisci (Ctrl++)", "win.zoom-in")):
            bar.append(w)
        return bar

    def actions(self):
        d = self.doc
        table = {
            "open": self.ask_open, "save": self.save, "save-as": self.save_as, "pdf": self.export_pdf,
            "print": self.print, "find": lambda: self.show_find(True), "paste-plain": lambda: self.paste(plain=True),
            "undo": lambda: self.history(True), "redo": lambda: self.history(False),
            "bold": lambda: d.set_c(b=not d.c.b), "italic": lambda: d.set_c(i=not d.c.i),
            "underline": lambda: d.set_c(u=not d.c.u),
            "super": lambda: d.set_c(script=0 if d.c.script == 1 else 1),
            "sub": lambda: d.set_c(script=0 if d.c.script == -1 else -1),
            "clear": lambda: d.set_c(**C()._asdict()),
            "bigger": lambda: self.resize(1), "smaller": lambda: self.resize(-1),
            "left": lambda: self.align("left"), "center": lambda: self.align("center"),
            "right": lambda: self.align("right"), "fill": lambda: self.align("fill"),
            "bullets": lambda: d.toggle_list("dot"),
            "more": lambda: d.set_p(lambda p: p._replace(left=min(p.left + 720, 5760))),
            "less": lambda: d.set_p(lambda p: p._replace(left=max(p.left - 720, max(-p.first, 0)))),
            "zoom-in": lambda: self.set_zoom(d.zoom + 0.1), "zoom-out": lambda: self.set_zoom(d.zoom - 0.1),
            "zoom-reset": lambda: self.set_zoom(1.0), "close": self.close,
        }
        self.act = {}
        for name, fn in table.items():
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda _a, _p, f=fn: f())
            self.add_action(a)
            self.act[name] = a
        a = Gio.SimpleAction.new("spacing", GLib.VariantType.new("d"))
        a.connect("activate", lambda _a, v: d.set_p(lambda p: p._replace(spacing=v.get_double())))
        self.add_action(a)

    # stato della finestra
    def on_moved(self):
        """Allinea la barra degli strumenti al formato nel punto del cursore."""
        if not hasattr(self, "spacing"):
            return
        d = self.doc
        c, p = d.c, d.p_at((d.selection() or (d.cursor(),))[0])
        self.syncing = True
        self.select(self.font, self.font_model, c.font)
        self.select(self.size, self.size_model, f"{c.size:g}".replace(".", ","))
        for k, b in self.toggles.items():
            b.set_active(getattr(c, k))
        for k, b in self.aligns.items():
            b.set_active(p.align == k)
        kind = d.list_kind()
        for k, b in self.lists.items():
            b.set_active(kind == k)
        self.spacing.set_label(f"↕ {p.spacing:g}".replace(".", ","))
        fg = c.fg or "#888888"
        self.fg_label.set_markup(f"<b>A</b><span foreground='{fg}'>▾</span>" if not c.fg
                                 else f"<span foreground='{fg}'><b>A</b>▾</span>")
        self.bg_label.set_markup(f"<span background='{c.bg or '#ffff00'}' foreground='#000000'> ab </span>▾")
        self.syncing = False
        self.sync_tail()

    def select(self, dd, model, value):
        cur = dd.get_selected_item()
        if cur and cur.get_string() == value:
            return
        n = model.find(value)
        if n == GLib.MAXUINT32 or n >= model.get_n_items():  # font non installato o misura insolita
            model.append(value)
            n = model.get_n_items() - 1
        dd.set_selected(n)

    def sync_tail(self):
        """L'ultima riga, se vuota, non ha caratteri: il suo aspetto viene dalla vista."""
        d = self.doc
        if d.line(d.length())[0] != d.length():
            return
        p, z, v = d.tail, d.zoom, self.view
        key = (p, d.c.font, d.c.size, z)
        if key == self.css_key:
            return
        self.css_key = key
        v.set_justification(JUST[p.align])
        v.set_left_margin(round((PAD + (p.left + min(p.first, 0)) / 15) * z))
        v.set_indent(round(p.first / 15 * z))
        font = d.c.font.replace("\\", "").replace('"', "")
        self.provider.load_from_string(f'#{v.get_name()} {{ font-family: "{font}"; font-size: {d.c.size * z:.2f}pt; }}')

    def on_changed(self):
        d = self.doc
        if not hasattr(self, "act"):
            return
        self.act["undo"].set_enabled(bool(d.done))
        self.act["redo"].set_enabled(bool(d.undone))
        self.update_title()
        if not self.count_id:
            self.count_id = GLib.timeout_add(250, self.update_count)

    def update_count(self):
        self.count_id = 0
        text = self.doc.text(0, self.doc.length())
        words = len(re.findall(r"\w[\w'’.,\-]*", text))
        chars = len(text) - text.count("\n")
        self.count.set_label(f"{words} {'parola' if words == 1 else 'parole'} · "
                             f"{chars} {'carattere' if chars == 1 else 'caratteri'}")
        return False

    def name(self):
        return self.file.get_basename() if self.file else "Senza nome"

    def update_title(self):
        self.title.set_title(("• " if self.doc.modified else "") + self.name())
        parent = self.file.get_parent() if self.file else None
        path = parent.get_path() if parent else None
        self.title.set_subtitle(path.replace(GLib.get_home_dir(), "~", 1) if path else "")
        self.set_title(f"{self.name()} – AIKIWORD")

    def set_zoom(self, z):
        z = min(max(round(z, 1), 0.5), 3.0)
        self.doc.set_zoom(z)
        self.clamp.set_maximum_size(int(PAGE * z))
        self.clamp.set_tightening_threshold(int(PAGE * z))
        self.view.set_right_margin(int(PAD * z))
        self.view.set_top_margin(int(40 * z))
        self.view.set_bottom_margin(int(PAD * z))
        self.zoom_btn.set_label(f"{round(z * 100)}%")
        self.css_key = None
        self.sync_tail()
        self.ruler.queue_draw()

    # comandi
    def align(self, k):
        self.doc.set_p(lambda p: p._replace(align=k))

    def resize(self, way):
        s = self.doc.c.size
        near = [x for x in SIZES if (x > s if way > 0 else x < s)]
        if near:
            self.doc.set_c(size=float(near[0] if way > 0 else near[-1]))

    def history(self, back):
        self.doc.step(back)
        self.view.scroll_mark_onscreen(self.doc.buf.get_insert())

    def on_key(self, _c, key, _code, state):
        mods = state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SHIFT_MASK)
        if mods:
            return False
        done = False
        if key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            done = self.doc.enter()
        elif key == Gdk.KEY_BackSpace:
            done = self.doc.backspace()
        if done:
            self.view.scroll_mark_onscreen(self.doc.buf.get_insert())
        return done

    def on_wheel(self, ctl, _dx, dy):
        if ctl.get_current_event_state() & Gdk.ModifierType.CONTROL_MASK:
            self.set_zoom(self.doc.zoom + (-0.1 if dy > 0 else 0.1))
            return True
        return False

    def copy(self, view, signal):
        view.stop_emission_by_name(signal)
        sel = self.doc.selection()
        if not sel:
            return
        runs, app = self.doc.runs(*sel), self.get_application()
        rtf = GLib.Bytes.new(to_rtf(runs, fragment=True))
        text = "".join(r[0] for r in runs).replace("\u2028", "\n")
        app.clip = (Gdk.ContentProvider.new_union([
            Gdk.ContentProvider.new_for_bytes("text/rtf", rtf),
            Gdk.ContentProvider.new_for_bytes("application/rtf", rtf),
            Gdk.ContentProvider.new_for_value(GObject.Value(str, text))]), runs)
        view.get_clipboard().set_content(app.clip[0])
        if signal == "cut-clipboard":
            self.doc.buf.delete_selection(True, True)

    def paste(self, view=None, plain=False):
        if view:
            view.stop_emission_by_name("paste-clipboard")
        board, clip = self.view.get_clipboard(), self.get_application().clip
        formats = board.get_formats()

        def put(runs):
            self.doc.insert_runs(runs)
            self.view.scroll_mark_onscreen(self.doc.buf.get_insert())

        def got_text(b, res):
            try:
                text = clean(b.read_text_finish(res) or "")
            except GLib.Error:
                return
            here = self.doc.p_at((self.doc.selection() or (self.doc.cursor(),))[0])
            put([(text, self.doc.c, here)])

        def got_stream(b, res):
            try:
                stream, _mime = b.read_finish(res)
            except GLib.Error:
                return b.read_text_async(None, got_text)
            out = Gio.MemoryOutputStream.new_resizable()

            def spliced(o, r):
                try:
                    o.splice_finish(r)
                    runs = from_rtf(o.steal_as_bytes().get_data())[0]
                except (GLib.Error, ValueError, IndexError):
                    runs = []
                put(runs) if runs else b.read_text_async(None, got_text)
            out.splice_async(stream, Gio.OutputStreamSpliceFlags.CLOSE_SOURCE | Gio.OutputStreamSpliceFlags.CLOSE_TARGET,
                             GLib.PRIORITY_DEFAULT, None, spliced)

        mimes = [m for m in ("text/rtf", "application/rtf", "text/richtext") if formats.contain_mime_type(m)]
        if not plain and clip and board.get_content() == clip[0]:
            put(clip[1])
        elif not plain and mimes:
            board.read_async(mimes, GLib.PRIORITY_DEFAULT, None, got_stream)
        else:
            board.read_text_async(None, got_text)

    # trova e sostituisci
    def show_find(self, on):
        self.find_bar.set_visible(on)
        self.find_bar.set_reveal_child(on)
        if on:
            sel = self.doc.selection()
            if sel and sel[1] - sel[0] < 100 and "\n" not in self.doc.text(*sel):
                self.find_entry.set_text(self.doc.text(*sel))
            self.find_entry.grab_focus()
        else:
            self.view.grab_focus()

    def find(self, back=False, here=False):
        what, buf = self.find_entry.get_text(), self.doc.buf
        self.find_info.set_label("")
        if not what:
            return False
        flags = Gtk.TextSearchFlags.CASE_INSENSITIVE | Gtk.TextSearchFlags.TEXT_ONLY
        a, b = self.doc.selection() or (self.doc.cursor(),) * 2
        if back:
            hit = self.doc.at(a).backward_search(what, flags, None) or \
                buf.get_end_iter().backward_search(what, flags, None)
        else:
            hit = self.doc.at(a if here else b).forward_search(what, flags, None) or \
                buf.get_start_iter().forward_search(what, flags, None)
        if not hit:
            self.find_info.set_label("Non trovato")
            return False
        buf.select_range(hit[0], hit[1])
        self.view.scroll_to_mark(buf.get_insert(), 0.1, False, 0, 0)
        return True

    def replace_one(self):
        sel, what = self.doc.selection(), self.find_entry.get_text()
        if sel and what and self.doc.text(*sel).casefold() == what.casefold():
            self.doc.buf.begin_user_action()
            self.doc.replace(*sel, self.repl_entry.get_text())
            self.doc.buf.end_user_action()
            self.doc.buf.place_cursor(self.doc.at(sel[0] + len(self.repl_entry.get_text())))
        self.find()

    def replace_all(self):
        what, new, off, n = self.find_entry.get_text(), self.repl_entry.get_text(), 0, 0
        if not what:
            return
        flags = Gtk.TextSearchFlags.CASE_INSENSITIVE | Gtk.TextSearchFlags.TEXT_ONLY
        self.doc.buf.begin_user_action()
        while hit := self.doc.at(off).forward_search(what, flags, None):
            a, b = hit[0].get_offset(), hit[1].get_offset()
            self.doc.replace(a, b, new)
            off, n = a + len(new), n + 1
        self.doc.buf.end_user_action()
        self.find_info.set_label(f"{n} sostituzioni" if n != 1 else "1 sostituzione")

    # file
    def alert(self, title, body, *buttons, then=None):
        """buttons: (id, etichetta, aspetto). Il primo è quello di chiusura."""
        dlg = Adw.AlertDialog(heading=title, body=body)
        for rid, label, look in buttons or (("ok", "Chiudi", None),):
            dlg.add_response(rid, label)
            if look:
                dlg.set_response_appearance(rid, look)
                if look == Adw.ResponseAppearance.SUGGESTED:
                    dlg.set_default_response(rid)
        dlg.set_close_response(buttons[0][0] if buttons else "ok")
        if then:
            dlg.connect("response", lambda _d, r: then(r))
        dlg.present(self)

    def file_dialog(self, title, *filters, name=None):
        dlg = Gtk.FileDialog(title=title)
        store = Gio.ListStore.new(Gtk.FileFilter)
        for label, exts in filters:
            f = Gtk.FileFilter(name=label)
            for e in exts:
                f.add_suffix(e) if e != "*" else f.add_pattern("*")
            store.append(f)
        dlg.set_filters(store)
        if name:
            dlg.set_initial_name(name)
        if self.file and self.file.get_parent():
            dlg.set_initial_folder(self.file.get_parent())
        return dlg

    def ask_open(self):
        def done(dlg, res):
            try:
                f = dlg.open_finish(res)
            except GLib.Error:
                return
            self.get_application().open_file(f, self)
        self.file_dialog("Apri", ("Documenti RTF e testo", ["rtf", "txt"]), ("Tutti i file", ["*"])).open(self, None, done)

    def load(self, file):
        """Apre il file in questa finestra. Vero se è andata bene."""
        name = file.get_basename()
        try:
            _ok, data, etag = file.load_contents(None)
        except GLib.Error as e:
            if e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_FOUND):
                self.file, self.rtf = file, name.lower().endswith(".rtf")  # nuovo file con quel nome
                self.update_title()
                return True
            self.alert(f"Impossibile aprire «{name}»", e.message)
            return False
        lossy, crlf, enc = False, False, "utf-8"
        rtf = data[:6].lstrip().startswith(b"{\\rtf") or data.startswith(b"{\\rtf")
        if rtf:
            runs, tail, lossy = from_rtf(data)
        else:
            if data.startswith((b"\xff\xfe", b"\xfe\xff")):
                enc = "utf-16"
            elif data.startswith(b"\xef\xbb\xbf"):
                enc = "utf-8-sig"
            elif data.startswith((b"PK\x03\x04", b"\xd0\xcf\x11\xe0", b"%PDF")) or b"\0" in data[:8192]:
                self.alert(f"«{name}» non è un documento di testo",
                           "AIKIWORD apre file RTF e testo semplice. Per Word o LibreOffice, salva prima il documento come RTF.")
                return False
            try:
                text = data.decode(enc)
            except UnicodeDecodeError:
                enc = "cp1252"
                text = data.decode(enc, "replace")
            crlf = "\r\n" in text
            text, tail = clean(text), P()
            runs = [(text, C(), P())] if text else []
        self.file, self.etag, self.rtf, self.lossy, self.crlf, self.enc = file, etag, rtf, lossy, crlf, enc
        self.doc.load(runs, tail)
        self.update_title()
        return True

    def formatted(self):
        plain = (C(), P())
        return any((c, p) != plain for _t, c, p in self.doc.runs(0, self.doc.length()))

    def save(self, then=None):
        if not self.file:
            return self.save_as(then)
        if not (self.rtf and self.lossy):
            return self.write(self.file, self.etag, self.rtf, then)

        def answer(r):
            if r == "copy":
                self.save_as(then)
            elif r == "over":
                self.write(self.file, self.etag, True, then)
        self.alert("Il file contiene elementi non supportati",
                   "Immagini, tabelle, interruzioni di pagina o intestazioni non vengono conservate. "
                   "Sovrascrivendo l'originale andrebbero perse.",
                   ("no", "Annulla", None), ("over", "Sovrascrivi", Adw.ResponseAppearance.DESTRUCTIVE),
                   ("copy", "Salva una copia…", Adw.ResponseAppearance.SUGGESTED), then=answer)

    def write(self, file, etag, rtf, then=None, plain_ok=False):
        """Scrive il documento. Lo stato della finestra cambia solo se la scrittura riesce."""
        if not rtf and not plain_ok and self.formatted():
            def answer(r):
                if r == "rtf":
                    self.save_as(then, os.path.splitext(file.get_basename())[0] + ".rtf")
                elif r == "txt":
                    self.write(file, etag, rtf, then, True)
            return self.alert("Il testo semplice non conserva la formattazione",
                              "Per mantenere caratteri, colori e allineamenti salva in formato RTF.",
                              ("no", "Annulla", None), ("txt", "Salva solo il testo", None),
                              ("rtf", "Salva come RTF…", Adw.ResponseAppearance.SUGGESTED), then=answer)
        runs, enc = self.doc.runs(0, self.doc.length()), self.enc
        if rtf:
            data = to_rtf(runs, self.doc.tail)
        else:
            text = "".join(r[0] for r in runs).replace("\u2028", "\n")
            if self.crlf:
                text = text.replace("\n", "\r\n")
            try:
                data = text.encode(enc)
            except UnicodeEncodeError:
                enc, data = "utf-8", text.encode()
        try:
            _ok, new_etag = file.replace_contents(data, etag, False, Gio.FileCreateFlags.NONE, None)
        except GLib.Error as e:
            if e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.WRONG_ETAG):
                return self.alert("Il file è stato modificato da un altro programma",
                                  "Salvando ora sostituiresti quelle modifiche.", ("no", "Annulla", None),
                                  ("over", "Sovrascrivi", Adw.ResponseAppearance.DESTRUCTIVE),
                                  then=lambda r: r == "over" and self.write(file, None, rtf, then, True))
            return self.alert("Salvataggio non riuscito", e.message)
        self.file, self.etag, self.rtf, self.enc, self.lossy = file, new_etag, rtf, enc, False
        self.doc.mark_saved()
        self.update_title()
        if then:
            then()

    def save_as(self, then=None, name=None):
        def done(dlg, res):
            try:
                f = dlg.save_finish(res)
            except GLib.Error:
                return
            base = f.get_basename()
            if "." not in base:  # senza estensione: RTF, ma mai sopra un file esistente
                base += ".rtf"
                f = f.get_parent().get_child(base)
                if f.query_exists(None):
                    return self.alert("Esiste già", f"«{base}» esiste già: scegli un altro nome.")
            self.write(f, None, base.lower().endswith(".rtf"), then)
        if not name:
            name = self.name() if self.file else "Documento.rtf"
        self.file_dialog("Salva con nome", ("RTF (con formattazione)", ["rtf"]), ("Testo semplice", ["txt"]),
                         name=name).save(self, None, done)

    def printer(self):
        return Printer(self.doc.runs(0, self.doc.length()), self.doc.tail, self.name())

    def print(self):
        try:
            self.printer().dialog(self)
        except GLib.Error as e:
            self.alert("Stampa non riuscita", e.message)

    def export_pdf(self):
        def done(dlg, res):
            try:
                path = dlg.save_finish(res).get_path()
            except GLib.Error:
                return
            try:
                self.printer().pdf(path, self)
            except GLib.Error as e:
                self.alert("Esportazione non riuscita", e.message)
        self.file_dialog("Esporta in PDF", ("PDF", ["pdf"]),
                         name=os.path.splitext(self.name())[0] + ".pdf").save(self, None, done)

    def on_close(self, *_):
        if self.closing or not self.doc.modified:
            if self.count_id:
                GLib.source_remove(self.count_id)
            Gtk.StyleContext.remove_provider_for_display(self.get_display(), self.provider)
            return False

        def leave():
            self.closing = True
            self.close()

        def answer(r):
            if r == "save":
                self.save(leave)
            elif r == "drop":
                leave()
        self.alert("Salvare le modifiche?", f"«{self.name()}» contiene modifiche non salvate.",
                   ("no", "Annulla", None), ("drop", "Non salvare", Adw.ResponseAppearance.DESTRUCTIVE),
                   ("save", "Salva", Adw.ResponseAppearance.SUGGESTED), then=answer)
        return True


ACCELS = {
    "app.new": "<Ctrl>n", "win.open": "<Ctrl>o", "win.save": "<Ctrl>s", "win.save-as": "<Ctrl><Shift>s",
    "win.print": "<Ctrl>p", "win.find": ["<Ctrl>f", "<Ctrl>h"], "win.undo": "<Ctrl>z",
    "win.redo": ["<Ctrl><Shift>z", "<Ctrl>y"], "win.bold": "<Ctrl>b", "win.italic": "<Ctrl>i",
    "win.underline": "<Ctrl>u", "win.left": "<Ctrl>l", "win.center": "<Ctrl>e", "win.right": "<Ctrl>r",
    "win.fill": "<Ctrl>j", "win.bullets": "<Ctrl><Shift>l", "win.paste-plain": "<Ctrl><Shift>v",
    "win.bigger": "<Ctrl><Shift>greater", "win.smaller": "<Ctrl>less", "win.close": "<Ctrl>w",
    "win.zoom-in": ["<Ctrl>plus", "<Ctrl>equal", "<Ctrl>KP_Add"], "win.zoom-out": ["<Ctrl>minus", "<Ctrl>KP_Subtract"],
    "win.zoom-reset": ["<Ctrl>0", "<Ctrl>KP_0"],
}


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.clip = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        css = Gtk.CssProvider()
        css.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        for name, keys in ACCELS.items():
            self.set_accels_for_action(name, [keys] if isinstance(keys, str) else keys)
        for name, fn in (("new", self.do_activate), ("about", self.about)):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda _a, _p, f=fn: f())
            self.add_action(a)

    def do_activate(self):
        Window(self).present()

    def do_open(self, files, _n, _hint):
        for f in files:
            self.open_file(f)

    def open_file(self, file, win=None):
        for w in self.get_windows():
            if isinstance(w, Window) and w.file and w.file.equal(file):
                return w.present()
        if not win or win.file or win.doc.modified:
            win = Window(self)
            win.present()
        win.load(file)

    def about(self):
        Adw.AboutDialog(application_name="AIKIWORD", application_icon=APP_ID, version="1.0",
                        comments="Un editor di testo piccolo e semplice, in stile WordPad."
                        ).present(self.get_active_window())


if __name__ == "__main__":
    GLib.set_application_name("AIKIWORD")
    sys.exit(App().run(sys.argv))
