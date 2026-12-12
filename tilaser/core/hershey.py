"""Einlinienschriften (Hershey-Schriften).

Die Buchstaben bestehen aus einfachen Linien statt aus Umrissen: Der Laser fährt jeden Strich genau einmal
ab. Das ist viel schneller als eine gefüllte Schrift und eignet sich für Beschriftungen, Teilenummern und
Skalen. Mitgeliefert werden einige Hershey-Schriften im .jhf-Format (tilaser/data/hershey).

The Hershey Fonts were originally created by Dr. A. V. Hershey while working at the U. S. National Bureau of
Standards. The format of the Font data in this distribution was originally created by James Hurt, Cognition,
Inc., 900 Technology Park Drive, Billerica, MA 01821.

Umlaute und andere Akzentbuchstaben werden aus dem Grundbuchstaben und dem Akzent zusammengesetzt, „ß“ ist
nachgezeichnet. Unbekannte Zeichen werden als „?“ ausgegeben.
"""
from __future__ import annotations

import os
import unicodedata

import numpy as np

from . import geometry as g

PREFIX = "hershey:"
FONT_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "hershey")

# Name -> (Datei, Bezeichnung)
FONTS = {
    "futural": "Einlinie – Sans",
    "futuram": "Einlinie – Sans doppelt",
    "rowmans": "Einlinie – Roman",
    "timesr": "Einlinie – Serif",
    "scripts": "Einlinie – Schreibschrift",
    "cursive": "Einlinie – Schreibschrift verbunden",
}

CAP = 21.0          # Versalhöhe der Hershey-Schriften in ihren Einheiten (A: y = -12 … 9)
CAP_RATIO = 0.7     # Versalhöhe = 70 % der Schriftgröße, wie bei den Systemschriften

_CACHE: dict[str, dict[int, tuple[float, float, list]]] = {}


def is_hershey(font: str | None) -> bool:
    return bool(font) and str(font).startswith(PREFIX)


def font_id(name: str) -> str:
    return PREFIX + name


def _parse(path: str) -> dict[int, tuple[float, float, list]]:
    """.jhf lesen: Zeichen 32 … 126 in Dateireihenfolge -> (links, rechts, [Striche als (n, 2)-Arrays])."""
    glyphs: dict[int, tuple[float, float, list]] = {}
    with open(path, encoding="ascii", errors="replace") as f:
        raw = f.read().splitlines()
    # Datensätze können über mehrere Zeilen gehen: so lange anhängen, bis die Punktzahl erreicht ist
    recs, cur, need = [], "", 0
    for line in raw:
        if not cur:
            if len(line) < 8:
                continue
            need = int(line[5:8])
            cur = line
        else:
            cur += line
        if len(cur) - 8 >= 2 * need:
            recs.append(cur)
            cur = ""
    for i, rec in enumerate(recs):
        data = rec[8:]
        left, right = ord(data[0]) - ord("R"), ord(data[1]) - ord("R")
        strokes: list[np.ndarray] = []
        pts: list[tuple[float, float]] = []
        for k in range(2, len(data) - 1, 2):
            a, b = data[k], data[k + 1]
            if a == " " and b == "R":
                if len(pts) >= 2:
                    strokes.append(np.array(pts, float))
                pts = []
                continue
            pts.append((float(ord(a) - ord("R")), float(ord(b) - ord("R"))))
        if len(pts) >= 2:
            strokes.append(np.array(pts, float))
        elif len(pts) == 1:                            # einzelner Punkt: winziger Strich
            strokes.append(np.array([pts[0], (pts[0][0] + 0.5, pts[0][1])], float))
        glyphs[32 + i] = (float(left), float(right), strokes)
    return glyphs


def load(name: str) -> dict[int, tuple[float, float, list]]:
    name = name[len(PREFIX):] if name.startswith(PREFIX) else name
    if name not in _CACHE:
        path = os.path.join(FONT_DIR, name + ".jhf")
        if not os.path.isfile(path):
            raise ValueError(f"Einlinienschrift nicht gefunden: {name}")
        _CACHE[name] = _parse(path)
    return _CACHE[name]


# „ß“ in Hershey-Einheiten (y nach unten), nachgezeichnet im Stil von Sans
_SZ = [np.array([(-5, 9), (-5, -7), (-4, -10), (-2, -12), (1, -12), (3, -11), (4, -9), (4, -7), (3, -5),
                 (0, -4), (3, -3), (5, -1), (5, 3), (4, 6), (2, 8), (-1, 9)], float)]


def _accent(kind: str, cx: float, top: float) -> list[np.ndarray]:
    """Akzent über einem Buchstaben (y nach unten; top = oberste Kante des Grundbuchstabens)."""
    y = top - 3.0
    if kind == "̈":                       # Trema: zwei kurze Striche als Punkte
        return [np.array([(cx - 3, y), (cx - 2, y)], float), np.array([(cx + 2, y), (cx + 3, y)], float)]
    if kind == "́":                       # Akut
        return [np.array([(cx - 1, y + 1), (cx + 2, y - 2)], float)]
    if kind == "̀":                       # Gravis
        return [np.array([(cx + 1, y + 1), (cx - 2, y - 2)], float)]
    if kind == "̂":                       # Zirkumflex
        return [np.array([(cx - 3, y + 1), (cx, y - 2), (cx + 3, y + 1)], float)]
    if kind == "̊":                       # Ring
        a = np.linspace(0, 2 * np.pi, 13)
        return [np.c_[cx + 1.6 * np.cos(a), y - 0.5 + 1.6 * np.sin(a)]]
    if kind == "̃":                       # Tilde
        return [np.array([(cx - 3, y), (cx - 2, y - 1), (cx - 1, y - 1), (cx + 1, y), (cx + 2, y),
                          (cx + 3, y - 1)], float)]
    return []


def glyph(font: dict, ch: str) -> tuple[float, float, list]:
    """(links, rechts, Striche) eines Zeichens – mit zusammengesetzten Akzentbuchstaben und „ß“."""
    c = ord(ch)
    if c in font:
        return font[c]
    if ch == "ß":
        return -8.0, 8.0, _SZ
    if ch in "°":                         # Grad
        a = np.linspace(0, 2 * np.pi, 17)
        return -4.0, 4.0, [np.c_[2 * np.cos(a), -10 + 2 * np.sin(a)]]
    d = unicodedata.normalize("NFD", ch)
    if len(d) >= 2 and ord(d[0]) in font:
        left, right, strokes = font[ord(d[0])]
        if strokes:
            allp = np.vstack(strokes)
            cx, top = float((allp[:, 0].min() + allp[:, 0].max()) / 2), float(allp[:, 1].min())
        else:
            cx, top = (left + right) / 2, -12.0
        extra = [s for mark in d[1:] for s in _accent(mark, cx, top)]
        return left, right, list(strokes) + extra
    return font.get(ord("?"), (-5.0, 5.0, []))


def text_polylines(text: str, font: str, size_mm: float = 10.0, line_spacing: float = 1.2,
                   letter_spacing_mm: float = 0.0, align: str = "left") -> list[g.Polyline]:
    """Text als offene Linienzüge (mm, y nach oben, Grundlinie der ersten Zeile bei y = 0)."""
    f = load(font)
    s = size_mm * CAP_RATIO / CAP
    lines = text.split("\n")
    rows, widths = [], []
    for line in lines:
        x, polys = 0.0, []
        for ch in line:
            left, right, strokes = glyph(f, ch)
            for st in strokes:
                p = np.c_[(st[:, 0] - left) * s + x, -(st[:, 1] - 9.0) * s]   # Grundlinie bei y = 9
                polys.append(g.Polyline(p, False))
            x += (right - left) * s + letter_spacing_mm
        widths.append(x - letter_spacing_mm if line else 0.0)
        rows.append(polys)
    maxw = max(widths) if widths else 0.0
    out: list[g.Polyline] = []
    for i, (polys, w) in enumerate(zip(rows, widths)):
        dx = (maxw - w) / 2 if align == "center" else (maxw - w) if align == "right" else 0.0
        dy = -i * size_mm * line_spacing
        out += [g.Polyline(p.pts + [dx, dy], False) for p in polys]
    return out


def advance(ch: str, font: str, size_mm: float) -> float:
    left, right, _ = glyph(load(font), ch)
    return (right - left) * size_mm * CAP_RATIO / CAP
