"""Prove automatiche: python3 test_aikiword.py"""
import random
import unittest

from aikiword import C, P, Doc, clean, from_rtf, merge, to_rtf


def typ(d, text):
    for ch in text:
        d.buf.begin_user_action()
        s = d.selection()
        if s:
            d.buf.delete(d.at(s[0]), d.at(s[1]))
        d.buf.insert_at_cursor(ch)
        d.buf.end_user_action()


def state(d):
    return d.runs(0, d.length()), d.tail


class Rtf(unittest.TestCase):
    def trip(self, runs, tail=P()):
        got, t, lossy = from_rtf(to_rtf(runs, tail))
        self.assertEqual(got, merge(runs))
        self.assertEqual(t, tail)
        self.assertFalse(lossy)

    def test_roundtrip(self):
        c, p, q = C(), P(), P("center", 720, -360, 1.5)
        b = c._replace(b=True, size=14.5, fg="#c01c28", bg="#ffff00", font="Ubuntu", script=1)
        self.trip([])
        self.trip([("Perché \\ {no} €\t😀 °\u2028x", c, p)], p)
        self.trip([("uno\n", c, q), ("due\n\n", b, q)], P("right"))
        self.trip([("a", b, q), ("b\n", c, q), ("c", c, p)], p)
        self.trip([("\n", c, p)], q)

    def test_fragment(self):
        r = [("a\n", C(), P())]
        self.assertEqual(from_rtf(to_rtf(r, fragment=True), True)[0], r)

    def test_groups(self):
        """Ogni tratto è chiuso nel suo gruppo (necessario per LibreOffice)."""
        out = to_rtf([("m", C(), P()), ("2", C(script=1), P()), (", poi\n", C(), P())]).decode()
        self.assertIn("\\super 2}{", out)
        self.assertEqual(out.count("{"), out.count("}"))

    def test_word(self):
        src = (rb"{\rtf1\ansi\ansicpg1252\deff0{\fonttbl{\f0\fnil\fcharset0 Calibri;}{\f3\froman\fcharset2{\*\panose 05}Symbol;}"
               rb"{\f5\fcharset204 Arial Cyr;}}{\colortbl ;\red255\green0\blue0;}{\stylesheet{\s0 Normal;}}{\info{\author Mario}}"
               rb"{\*\generator Riched20}\pard\qj\b\f0\fs22 citt\'e0\b0  {\field{\*\fldinst HYPERLINK x}{\fldrslt\ul link}}\par"
               b"\r\n" rb"\pard{\pntext\f3\'B7\tab}{\*\pn\pnlvlblt}\fi-360\li720\cf1 voce\par"
               rb"{\listtext\f3 \u-3913\'b7\tab}{\f5\'cf}\'93q\'94\par{\pict\wmetafile8 0102ab}{\*\shppict{\pict 00}}}")
        runs, _, lossy = from_rtf(src)
        self.assertEqual("".join(r[0] for r in runs), "città link\n•\tvoce\n•\tП“q”")
        self.assertTrue(lossy)
        self.assertEqual(runs[0][1], C("Calibri", 11.0, True))
        self.assertEqual(runs[0][2].align, "fill")
        self.assertEqual(runs[-1][2], P("left", 720, -360))

    def test_garbage(self):
        rnd = random.Random(1)
        good = to_rtf([("ciao mondo\nàè", C(b=True), P("center"))])
        for _ in range(3000):
            bad = bytearray(good)
            for _ in range(rnd.randint(1, 8)):
                bad[rnd.randrange(6, len(bad))] = rnd.choice(b"\\{}0a;-' \xff")
            from_rtf(bytes(bad[:rnd.randrange(6, len(bad))]))


class Editing(unittest.TestCase):
    def test_typing_and_undo(self):
        d = Doc()
        typ(d, "ciao mondo")
        self.assertEqual(len(d.done), 2)
        d.step(True)
        self.assertEqual(d.text(0, d.length()), "ciao ")
        d.step(True)
        self.assertFalse(d.modified)
        d.step(False); d.step(False)
        self.assertEqual(state(d)[0], [("ciao mondo", C(), P())])

    def test_format_at_cursor(self):
        d = Doc()
        typ(d, "a"); d.set_c(b=True); typ(d, "b"); d.set_c(b=False); typ(d, "c")
        self.assertEqual([(t, c.b) for t, c, _ in state(d)[0]], [("a", False), ("b", True), ("c", False)])

    def test_paragraph_follows_enter(self):
        d = Doc()
        d.set_p(lambda p: p._replace(align="center"))
        typ(d, "x\n")
        self.assertEqual(d.tail.align, "center")
        d.set_p(lambda p: p._replace(align="left"))
        typ(d, "y")
        self.assertEqual([p.align for _, _, p in state(d)[0]], ["center", "left"])

    def test_empty_last_line_format(self):
        d, big = Doc(), C(size=20.0, b=True)
        d.load([("Titolo\n", big, P()), ("testo\n", C(), P())])
        d.buf.place_cursor(d.at(d.length()))
        self.assertEqual(d.c, C())

    def test_lists(self):
        d = Doc()
        d.toggle_list("num")
        typ(d, "uno"); self.assertTrue(d.enter())
        typ(d, "due"); d.enter()
        self.assertEqual(d.text(0, d.length()), "1.\tuno\n2.\tdue\n3.\t")
        d.buf.place_cursor(d.at(6)); d.enter()
        self.assertEqual(d.text(0, d.length()), "1.\tuno\n2.\t\n3.\tdue\n4.\t")
        d.buf.place_cursor(d.at(d.length())); d.enter()
        self.assertEqual((d.tail.left, d.tail.first), (0, 0))
        d.buf.select_range(d.at(0), d.at(d.length())); d.toggle_list("dot")
        self.assertEqual(d.text(0, 10), "•\tuno\n•\t\n•")
        self.assertEqual(d.list_kind(), "dot")

    def test_random_undo(self):
        """Operazioni a caso: ogni annulla deve tornare esattamente allo stato precedente."""
        for seed in range(60):
            rnd, d = random.Random(seed), Doc()
            d._join = lambda g: False
            seen = [state(d)]
            for _ in range(60):
                n = d.length()
                a, b = sorted((rnd.randint(0, n), rnd.randint(0, n)))
                d.buf.select_range(d.at(b), d.at(a)) if rnd.random() < .5 else d.buf.place_cursor(d.at(a))
                before = len(d.done)
                k = rnd.randrange(9)
                if k < 3: typ(d, rnd.choice(["a", " ", "\n", "è"]))
                elif k == 3: d.set_c(b=rnd.random() < .5, size=float(rnd.choice([11, 20])))
                elif k == 4:
                    al = rnd.choice(["left", "center"])
                    d.set_p(lambda p: p._replace(align=al))
                elif k == 5: d.toggle_list(rnd.choice(["num", "dot"]))
                elif k == 6: d.enter() or d.backspace()
                elif k == 7: d.buf.delete_selection(True, True)
                else: d.insert_runs([("x\n", C(i=True), P("right")), ("y" + rnd.choice(["\n", "z"]), C(), P("fill"))])
                self.assertEqual(sum(len(r[0]) for r in state(d)[0]), d.length())
                off = 0
                while off < d.length():  # un solo formato per paragrafo
                    s, _, e = d.line(off)
                    self.assertEqual(len({p for _, _, p in d.runs(s, e)}), 1, (seed, k))
                    off = e
                self.assertIn(len(d.done) - before, (0, 1))
                if len(d.done) > before:
                    seen.append(state(d))
                else:
                    self.assertEqual(seen[-1], state(d))
            final = state(d)
            for want in reversed(seen[:-1]):
                d.step(True)
                self.assertEqual(state(d), want, seed)
            for want in seen[1:]:
                d.step(False)
                self.assertEqual(state(d), want, seed)
            got = from_rtf(to_rtf(*final))
            self.assertEqual(got[0], final[0])


if __name__ == "__main__":
    unittest.main()
