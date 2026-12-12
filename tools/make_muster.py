"""Übersichtsbilder der Muster und Generatoren für die Anleitung (nur Pillow, ohne Qt).

    python tools/make_muster.py            # schreibt docs/screenshots/muster_*.png
    python tools/make_muster.py en         # englische Beschriftung -> docs/screenshots/en/muster_*.png
"""
from __future__ import annotations

import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tilaser.core import geometry as g                      # noqa: E402
from tilaser.core import i18n                               # noqa: E402
from tilaser.core.i18n import tr as _t                       # noqa: E402
from tilaser.core import patterns as pt                     # noqa: E402
from tilaser.core.joints import (HammerSpec, KnuckleSpec, LatchSpec, SnapSpec, finger_joint,  # noqa: E402
                                 hammer_joint, spring_latch, SliderLatchSpec, slider_latch, slider_plate,
                                 slider_key,
                                 dovetail_joint, hammer_tenon_profile, knuckle_hinge, knuckle_hole, knuckle_plate, puzzle_joint,
                                 snap_lock, snap_tab_profile)
from tilaser.core.shapes_gen import gear_pair, jigsaw, stencil_bridges   # noqa: E402
from tilaser.core.text_import import default_font, text_to_polylines     # noqa: E402

LANG = sys.argv[1] if len(sys.argv) > 1 else "de"
OUT = os.path.join(ROOT, "docs", "screenshots", *([] if LANG == "de" else [LANG]))
HOLZ, BRAND, SCHNITT, TEXT = (226, 205, 166), (74, 44, 23), (200, 30, 30), (46, 55, 66)


def _font(size):
    for name in ("DejaVuSans.ttf", "Arial.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def tile(polys, region, label, fill=True, size=(300, 230), sc=2.2, ox=0.0, oy=0.0):
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    bb = g.bbox(region + polys)
    cx, cy = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2

    def tr(p):
        return [(size[0] / 2 + (x - cx) * sc + ox, size[1] / 2 - 12 - (y - cy) * sc + oy) for x, y in p]
    for r in region:
        d.polygon(tr(r.pts), fill=HOLZ)
    for r in region:
        if len(region) > 1 and r is not region[0]:
            d.polygon(tr(r.pts), fill="white")
    for p in polys:
        pts = tr(p.pts)
        if fill and p.closed:
            d.polygon(pts, fill=BRAND)
        else:
            d.line(pts + ([pts[0]] if p.closed else []), fill=SCHNITT, width=2)
    for r in region:
        pts = tr(r.pts)
        d.line(pts + [pts[0]], fill=TEXT, width=1)
    d.text((size[0] / 2, size[1] - 14), _t(label), fill=TEXT, font=_font(17), anchor="mm")
    return im


def sheet(tiles, cols, name):
    w, h = tiles[0].size
    rows = (len(tiles) + cols - 1) // cols
    out = Image.new("RGB", (w * cols, h * rows), "white")
    for i, t in enumerate(tiles):
        out.paste(t, ((i % cols) * w, (i // cols) * h))
    out.save(os.path.join(OUT, name), optimize=True)


def main():
    i18n.set_language(LANG)
    os.makedirs(OUT, exist_ok=True)
    disc = [g.Polyline(g.circle_points(0, 0, 45), True)]
    sheet([tile(pt.engrave_pattern(disc, k, 10, 1.2), disc, label) for k, label in pt.ENGRAVE_PATTERNS.items()],
          3, "muster_gravur.png")
    rect = [g.Polyline(np.array([[0, 0], [110, 0], [110, 70], [0, 70]], float), True)]
    hinge = tile(pt.living_hinge(rect, 20, 3, 2.0, 4), rect, "Biegescharnier", False, sc=2.3)
    holes = tile(pt.hole_pattern(rect, "hex", 7, 2, "offset", 4), rect, "Lochmuster Sechseck", False, sc=2.3)
    slots = tile(pt.hole_pattern(rect, "slot", 5, 3, "offset", 5, slot_len=20), rect, "Lüftungsschlitze", False,
                 sc=2.3)
    a = [np.array([[0, 0], [80, 0], [80, 40], [0, 40.]])]
    b = [np.array([[80, 70], [0, 70], [0, 40], [80, 40.]])]
    ra, rb, _ = finger_joint(a, b, 4, 12, "tabs", dogbone=1.5)
    shift = np.array([0, 12.0])
    joint = tile([g.Polyline(r, True) for r in ra] + [g.Polyline(r + shift, True) for r in rb], [],
                 "Fingerzinken mit Dogbones", False, sc=2.0)
    ga, gb, _ = gear_pair(2, 14, 22, bore1=5, bore2=8)
    gears = tile(ga + gb, [], "Zahnradpaar", False, sc=2.2)
    frame, lines = jigsaw(110, 70, 4, 3, seed=11, radius=4)
    puzzle = tile([frame] + lines, [], "Puzzle", False, sc=2.3)
    txt = text_to_polylines("OBA 8", default_font(), 34) if default_font() else []
    st, _ = stencil_bridges(txt, 2.0) if txt else ([], 0)
    sten = tile(st, [], "Schablonen-Stege", False, sc=1.9)
    sheet([hinge, holes, slots, joint, gears, puzzle, sten], 3, "muster_generatoren.png")
    joint_types()
    surface_joint_example()
    burned_example()
    single_line_fonts()
    scales_example()
    hinge_types()
    puzzle_types()
    dovetail_types()
    snap_types()
    hammer_types()
    knuckle_types()
    latch_types()
    slider_types()
    bend_example()
    numbering_example()
    print("Bilder in", OUT)


def joint_types():
    """Vergleich der beiden Zinkenarten: Teile wie gezeichnet, farbig gefüllt."""
    a = [np.array([[0, 0], [80, 0], [80, 40], [0, 40.]])]
    b = [np.array([[0, 40], [80, 40], [80, 70], [0, 70.]])]
    im = Image.new("RGB", (900, 400), "white")
    d = ImageDraw.Draw(im)
    sc = 3.6
    for i, (kind, label) in enumerate((("tabs", "Ineinandergreifend"), ("corner", "Eckverbindung"))):
        ra, rb, _ = finger_joint(a, b, 4, 12, kind, dogbone=0)
        ox = 60 + i * 450
        for rs, col in ((ra, HOLZ), (rb, (150, 190, 230))):
            for r in rs:
                d.polygon([(x * sc + ox, 330 - y * sc) for x, y in r], fill=col, outline=TEXT)
        d.text((ox + 40 * sc, 370), _t(label), fill=TEXT, font=_font(18), anchor="mm")
    im.save(os.path.join(OUT, "zinken_arten.png"), optimize=True)


def surface_joint_example():
    """Fingerzinken Kante an Fläche: links die Teile nach dem Erzeugen, rechts zusammengesteckt (Ansicht)."""
    from tilaser.core.joints import finger_holes
    a = [np.array([[0, 0], [80, 0], [80, 40], [0, 40.]])]
    b = [np.array([[-10, 0], [-10, -55], [100, -55], [100, 0.]])]
    t, inset = 4.0, 22.0
    ra, rb, _, _ = finger_holes(a, b, t, 12, inset=inset, clearance=0.0)
    im = Image.new("RGB", (900, 400), "white")
    d = ImageDraw.Draw(im)
    sc, ox, oy = 3.0, 60, 165
    for rs, col in ((ra, HOLZ), (rb[:1], (150, 190, 230))):
        for r in rs:
            d.polygon([(ox + x * sc, oy - y * sc) for x, y in r], fill=col, outline=TEXT)
    for r in rb[1:]:
        d.polygon([(ox + x * sc, oy - y * sc) for x, y in r], fill="white", outline=TEXT)
    d.text((ox + 45 * sc, 370), _t("Teile nach dem Erzeugen"), fill=TEXT, font=_font(18), anchor="mm")
    # zusammengesteckt, von vorn gesehen: B liegt als Platte, A steht darauf, Zinken gehen durch
    ox2, oy2, s2 = 520, 300, 3.0
    d.rectangle((ox2 - 10 * s2, oy2, ox2 + 100 * s2, oy2 + t * s2), fill=(150, 190, 230), outline=TEXT)
    d.rectangle((ox2, oy2 - 40 * s2, ox2 + 80 * s2, oy2), fill=HOLZ, outline=TEXT)
    w = 80 / 7
    for i in range(1, 7, 2):
        d.rectangle((ox2 + i * w * s2, oy2, ox2 + (i + 1) * w * s2, oy2 + t * s2), fill=HOLZ, outline=TEXT)
    d.text((ox2 + 45 * s2, 370), _t("zusammengesteckt (Ansicht von vorn)"), fill=TEXT, font=_font(18), anchor="mm")
    im.save(os.path.join(OUT, "zinken_flaeche.png"), optimize=True)


def scales_example():
    """Lineal und zwei Kreisskalen."""
    from tilaser.core.scales import ScaleSpec, make_scale
    im = Image.new("RGB", (1100, 420), "white")
    d = ImageDraw.Draw(im)

    def draw(polys, x0, y0, sc):
        for p in polys:
            pts = list(p.pts) + ([p.pts[0]] if p.closed else [])
            d.line([(x0 + x * sc, y0 - y * sc) for x, y in pts], fill=(20, 20, 20), width=1)
    draw(make_scale(ScaleSpec(length=120)), 40, 360, 3.0)
    draw(make_scale(ScaleSpec(kind="circle", radius=35, divisions=72, mid_every=2, major_every=6,
                              label_step=30)), 560, 170, 3.0)
    draw(make_scale(ScaleSpec(kind="circle", radius=35, start=225, sweep=270, divisions=50, mid_every=0,
                              major_every=5, label_step=1, outward=False, rotate_labels=False)), 880, 170, 3.0)
    im.save(os.path.join(OUT, "skalen.png"))


def single_line_fonts():
    """Einlinienschriften: alle mitgelieferten Hershey-Schriften mit Umlauten."""
    from tilaser.core import hershey
    im = Image.new("RGB", (1000, 60 + 52 * len(hershey.FONTS)), "white")
    d = ImageDraw.Draw(im)
    sc, x0 = 4.2, 330
    for i, (name, label) in enumerate(hershey.FONTS.items()):
        y0 = 70 + i * 52
        d.text((20, y0 - 14), _t(label), fill=TEXT, font=_font(17))
        for p in hershey.text_polylines("TiLaser Größe 12,5° Nr. 42", hershey.font_id(name), 8.0):
            d.line([(x0 + x * sc, y0 - y * sc) for x, y in p.pts], fill=(20, 20, 20), width=2)
    im.save(os.path.join(OUT, "einlinienschriften.png"))


def burned_example():
    """Gelaserte Bereiche: durchsichtige Streifen über der Zeichnung – 1×, 2×, 3× gelasert und ein Teil in Arbeit."""
    from tilaser.core.burnmark import BURN_COLORS
    im = Image.new("RGBA", (1120, 330), (255, 255, 255, 255))
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d, do = ImageDraw.Draw(im), ImageDraw.Draw(ov)

    def rr(x, y, w, h):
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
    xs = (40, 310, 580, 850)
    parts = [rr(x, 50, 220, 160) for x in xs]
    holes = [rr(x + 70, 100, 80, 60) for x in xs]
    for p in parts + holes:
        d.line(p, fill=TEXT, width=2)

    def stripe(p, lvl):                                             # Streifen mittig auf der Linie, runde Enden
        for (x0, y0), (x1, y1) in zip(p, p[1:]):
            dx, dy = x1 - x0, y1 - y0
            L = max(1e-9, (dx * dx + dy * dy) ** 0.5)
            nx, ny = -dy / L * 7, dx / L * 7
            do.polygon([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny), (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)],
                       fill=BURN_COLORS[lvl][:3] + (255,))
        for x, y in p:
            do.ellipse((x - 7, y - 7, x + 7, y + 7), fill=BURN_COLORS[lvl][:3] + (255,))

    for k in range(3):                                              # 1×, 2×, 3× fertig
        stripe(parts[k], k)
        stripe(holes[k], k)
    stripe(holes[3], 0)                                             # viertes Teil: Loch fertig, Außenkontur halb
    stripe(parts[3][:2] + [(1070, 150)], 0)
    a = ov.getchannel("A").point(lambda v: 115 if v else 0)       # gleichmäßig durchsichtig wie in TiLaser
    ov.putalpha(a)
    im = Image.alpha_composite(im, ov).convert("RGB")
    d = ImageDraw.Draw(im)
    d.ellipse((1062, 142, 1078, 158), outline=(220, 0, 0), width=3)
    for x, txt in zip(xs, ("1× gelasert", "2× gelasert", "3× gelasert", "gerade in Arbeit")):
        d.text((x + 110, 270), _t(txt), fill=TEXT, font=_font(18), anchor="mm")
    im.save(os.path.join(OUT, "gelasert.png"), optimize=True)


def puzzle_types():
    """Puzzle-Verbindung: Nasen an einem Teil und abwechselnd, Teile wie gezeichnet, farbig gefüllt."""
    a = [np.array([[0, 0], [80, 0], [80, 35], [0, 35.]])]
    b = [np.array([[0, 35], [80, 35], [80, 70], [0, 70.]])]
    im = Image.new("RGB", (900, 400), "white")
    d = ImageDraw.Draw(im)
    sc = 3.6
    for i, (alt, label) in enumerate(((False, "Nasen an einem Teil"), (True, "Nasen abwechselnd"))):
        ra, rb, _ = puzzle_joint(a, b, 12, 0, 0.0, alt)
        ox = 60 + i * 450
        for rs, col in ((ra, HOLZ), (rb, (150, 190, 230))):
            for r in rs:
                d.polygon([(x * sc + ox, 330 - y * sc) for x, y in r], fill=col, outline=TEXT)
        d.text((ox + 40 * sc, 370), _t(label), fill=TEXT, font=_font(18), anchor="mm")
    im.save(os.path.join(OUT, "puzzle_verbindung.png"), optimize=True)


def dovetail_types():
    """Schwalbenschwanz: an einem Teil und abwechselnd, Teile leicht auseinandergezogen."""
    a = [np.array([[0, 0], [80, 0], [80, 35], [0, 35.]])]
    b = [np.array([[0, 35], [80, 35], [80, 70], [0, 70.]])]
    im = Image.new("RGB", (900, 420), "white")
    d = ImageDraw.Draw(im)
    sc = 3.6
    for i, (alt, label) in enumerate(((False, "Schwalbenschwänze an einem Teil"), (True, "Abwechselnd"))):
        ra, rb, _ = dovetail_joint(a, b, 12, 8, 15, 0, 0.0, alt)
        ox = 60 + i * 450
        for rs, col, dy in ((ra, HOLZ, 0), (rb, (150, 190, 230), 6)):
            for r in rs:
                d.polygon([(x * sc + ox, 340 - (y + dy) * sc) for x, y in r], fill=col, outline=TEXT)
        d.text((ox + 40 * sc, 390), _t(label), fill=TEXT, font=_font(18), anchor="mm")
    im.save(os.path.join(OUT, "schwalbenschwanz.png"), optimize=True)


def snap_types():
    """Snap-Lock: links die Teile wie erzeugt, rechts eine Lasche im Schnitt (eingerastet)."""
    a = [np.array([[0, 0], [80, 0], [80, 30], [0, 30.]])]
    b = [np.array([[0, 30], [80, 30], [80, 60], [0, 60.]])]
    spec = SnapSpec(thickness=4, width=10, barb=0.7, slit=1.6)
    ra, rb, _, _ = snap_lock(a, b, spec)
    im = Image.new("RGB", (900, 420), "white")
    d = ImageDraw.Draw(im)
    sc, ox = 3.6, 60
    d.polygon([(x * sc + ox, 360 - (y + 12) * sc) for x, y in ra[0]], fill=HOLZ, outline=TEXT)
    d.polygon([(x * sc + ox, 360 - (y + 12) * sc) for x, y in rb[0]], fill=(150, 190, 230), outline=TEXT)
    for r in rb[1:]:
        d.polygon([(x * sc + ox, 360 - (y + 12) * sc) for x, y in r], fill="white", outline=TEXT)
    d.text((ox + 40 * sc, 395), _t("Teile wie erzeugt"), fill=TEXT, font=_font(18), anchor="mm")
    # Schnitt: Teil A (Lasche) steckt senkrecht durch Teil B
    sc2, cx, base = 9.0, 690, 300
    prof = snap_tab_profile(0.0, spec)
    tab = [(cx + s * sc2, base - t * sc2) for s, t in prof]
    body = [(cx - 12 * sc2, base)] + tab + [(cx + 12 * sc2, base), (cx + 12 * sc2, base + 8 * sc2),
                                           (cx - 12 * sc2, base + 8 * sc2)]
    d.polygon(body, fill=HOLZ, outline=TEXT)
    t = spec.thickness
    d.rectangle([cx - 20 * sc2, base - t * sc2, cx - (spec.width + spec.clearance) / 2 * sc2, base], fill=(150, 190, 230),
                outline=TEXT)
    d.rectangle([cx + (spec.width + spec.clearance) / 2 * sc2, base - t * sc2, cx + 20 * sc2, base], fill=(150, 190, 230),
                outline=TEXT)
    d.text((cx, 395), _t("Eingerastet (Schnitt)"), fill=TEXT, font=_font(18), anchor="mm")
    im.save(os.path.join(OUT, "snap_lock.png"), optimize=True)


def hammer_types():
    """Hammerverbindung: links die Teile wie erzeugt, Mitte der Zapfen vergrößert, rechts eingeschlagen (Schnitt)."""
    a = [np.array([[0, 0], [70, 0], [70, 34], [0, 34.]])]
    b = [np.array([[0, 34], [70, 34], [70, 62], [0, 62.]])]
    spec = HammerSpec()
    ra, rb, _, shift = hammer_joint(a, b, spec)
    im = Image.new("RGB", (1000, 460), "white")
    d = ImageDraw.Draw(im)
    sc, ox, oy = 3.4, 30, 330

    def P(r, s=sc, x0=ox, y0=oy, cx=0.0, cy=0.0):
        return [((x - cx) * s + x0, y0 - (y - cy) * s) for x, y in r]
    d.polygon(P(ra[0]), fill=HOLZ, outline=TEXT)
    for r in ra[1:]:
        d.polygon(P(r), fill="white", outline=TEXT)
    d.polygon(P(rb[0]), fill=(150, 190, 230), outline=TEXT)
    for r in rb[1:]:
        d.polygon(P(r), fill="white", outline=TEXT)
    d.text((ox + 35 * sc, 430), _t("Teile wie erzeugt"), fill=TEXT, font=_font(18), anchor="mm")
    # vergrößert: Zapfen mit Keil und Stegen (nur Linien, wie geschnitten)
    cx, cy = 35.0, 34 + float(shift[1])
    zoom = Image.new("RGB", (300, 330), "white")
    dz = ImageDraw.Draw(zoom)
    for r in ra:
        dz.line(P(np.vstack([r, r[:1]]), 7.0, 150, 230, cx, cy), fill=(200, 40, 40), width=2)
    dz.rectangle([0, 0, 299, 329], outline=(200, 200, 200))
    im.paste(zoom, (350, 75))
    d.text((500, 430), _t("Zapfen mit Keil und Stegen"), fill=TEXT, font=_font(18), anchor="mm")
    # Schnitt nach dem Einschlagen
    sc2, cx2, base = 6.0, 840, 270
    H = spec.thickness + spec.protrude
    edge, _ = hammer_tenon_profile(0.0, spec)
    tenon = [(s, t) for s, t in edge if t <= H + 1e-9]               # ohne Keilkopf
    body = [(cx2 - 22 * sc2, base)] + [(cx2 + s * sc2, base - t * sc2) for s, t in tenon] + \
        [(cx2 + 22 * sc2, base), (cx2 + 22 * sc2, base + 21 * sc2), (cx2 - 22 * sc2, base + 21 * sc2)]
    d.polygon(body, fill=HOLZ, outline=TEXT)
    t, hw = spec.thickness, spec.width / 2
    for x0, x1 in ((-26, -hw), (hw, 26)):
        d.rectangle([cx2 + x0 * sc2, base - (t + spec.clearance) * sc2, cx2 + x1 * sc2, base], fill=(150, 190, 230),
                    outline=TEXT)
    top = [p for p in edge if p[1] > H + 1e-9]
    wb = -spec.depth + 1.0
    half_top = abs(top[0][0])
    wedge = [(-half_top, H), (half_top, H), (half_top - spec.spread / 2 - spec.taper / 2 * (H - wb), wb),
             (-half_top + spec.spread / 2 + spec.taper / 2 * (H - wb), wb)]
    d.polygon([(cx2 + s * sc2, base - y * sc2) for s, y in wedge], fill=(200, 160, 110), outline=TEXT)
    d.text((cx2, 430), _t("Keil eingeschlagen (Schnitt)"), fill=TEXT, font=_font(18), anchor="mm")
    im.save(os.path.join(OUT, "hammerverbindung.png"), optimize=True)


def knuckle_types():
    """Knöchelscharnier: links Rückwände von Box und Deckel mit Schlitzen und die Knöchel, rechts im Schnitt."""
    spec = KnuckleSpec()
    A = [np.array([[0, 0], [100, 0], [100, 50], [0, 50.]])]
    B = [np.array([[0, 50], [100, 50], [100, 75], [0, 75.]])]
    slots_a, slots_b, plates, pins, _ = knuckle_hinge(A, B, spec)
    im = Image.new("RGB", (1100, 430), "white")
    d = ImageDraw.Draw(im)
    sc, ox, oy = 3.6, 20, 330

    def P(r, dx=0.0, dy=0.0):
        return [(ox + (x + dx) * sc, oy - (y + dy) * sc) for x, y in r]
    d.polygon(P(A[0]), fill=HOLZ, outline=TEXT)
    d.polygon(P(B[0]), fill=(150, 190, 230), outline=TEXT)
    for r in slots_a + slots_b:
        d.polygon(P(r), fill="white", outline=TEXT)
    d.text((ox + 50 * sc, 400), _t("Rückwand Box und Deckel"), fill=TEXT, font=_font(18), anchor="mm")
    # Schnitt quer zur Achse: Wände senkrecht, außen rechts; Box unten (Holz), Deckel oben (blau)
    s2, cx, cy = 7.0, 700, 200
    t = spec.thickness
    plate, hole = knuckle_plate(spec)
    for sign, col, dark in ((1, HOLZ, (190, 160, 110)), (-1, (150, 190, 230), (100, 140, 190))):
        wall = [(-t, 0), (0, 0), (0, 26), (-t, 26)]
        d.polygon([(cx + w * s2, cy + sign * u * s2) for w, u in wall], fill=dark, outline=TEXT)
        d.polygon([(cx + w * s2, cy + sign * u * s2) for u, w in plate], fill=col, outline=TEXT)
    R = knuckle_hole(spec) / 2 + spec.wall
    d.polygon([(cx + w * s2, cy + u * s2) for u, w in hole], fill="white", outline=TEXT)
    q = t / 2
    d.polygon([(cx + (R + x) * s2, cy + y * s2) for x, y in ((-q, -q), (q, -q), (q, q), (-q, q))],
              fill=(200, 160, 110), outline=TEXT)
    d.text((cx - 30, cy - 140), _t("Deckel"), fill=TEXT, font=_font(16), anchor="rm")
    d.text((cx - 30, cy + 140), _t("Box"), fill=TEXT, font=_font(16), anchor="rm")
    d.text((cx, 400), _t("Schnitt quer zur Achse"), fill=TEXT, font=_font(18), anchor="mm")
    # einzelne Knöchel: außen mit Vierkantloch (Stift fest), innen mit rundem Loch (Stift dreht sich)
    s3, kx = 4.6, 870
    for ky, sq, label in ((190, True, "außen"), (330, False, "innen")):
        pl, hl = knuckle_plate(spec, square=sq)
        d.polygon([(kx + x * s3, ky - y * s3) for x, y in pl], fill=HOLZ, outline=TEXT)
        d.polygon([(kx + x * s3, ky - y * s3) for x, y in hl], fill="white", outline=TEXT)
        d.text((kx + 125, ky - 30), _t(label), fill=TEXT, font=_font(15), anchor="lm")
    d.text((kx + 60, 400), _t("Knöchel"), fill=TEXT, font=_font(18), anchor="mm")
    im.save(os.path.join(OUT, "knoechelscharnier.png"), optimize=True)


def latch_types():
    """Federverschluss: S-Feder (3 Schenkel) groß, daneben 5 und 9 Schenkel – je ein Ausschnitt um die Kante."""
    im = Image.new("RGB", (1100, 430), "white")
    d = ImageDraw.Draw(im)
    variants = ((LatchSpec(), "3 Schenkel (S-Form)", 7.5, (40, 20, 480, 380)),
                (LatchSpec(legs=5, leg_length=12), "5 Schenkel", 6.5, (520, 60, 790, 380)),
                (LatchSpec(legs=9, leg_length=8, bar=1.2, gap=1.0), "9 Schenkel", 6.5, (820, 60, 1090, 380)))
    for spec, label, sc, box in variants:
        w = 120.0
        A = [np.array([[0, 0], [w, 0], [w, 60], [0, 60.]])]
        B = [np.array([[w, 0], [0, 0], [0, -30], [w, -30.]])]
        ra, rb, _, dims = spring_latch(A, B, spec)
        sub = Image.new("RGB", (box[2] - box[0], box[3] - box[1]), "white")
        sd = ImageDraw.Draw(sub)
        cx = w / 2                                         # Fenstermitte
        ey = sub.height - 13 * sc                          # Kante

        def P(r):
            return [(sub.width / 2 + (x - cx) * sc, ey - y * sc) for x, y in r]
        sd.polygon(P(rb[0]), fill=HOLZ, outline=TEXT)
        sd.polygon(P(ra[0]), fill=(150, 190, 230), outline=TEXT)
        if sc >= 7:
            sd.text((sub.width - 8, ey - 22 * sc), _t("Deckel"), fill=TEXT, font=_font(16), anchor="rm")
            sd.text((sub.width - 8, ey + 9 * sc), _t("Box"), fill=TEXT, font=_font(16), anchor="rm")
        im.paste(sub, box[:2])
        d.text(((box[0] + box[2]) / 2, 405), _t(label), fill=TEXT, font=_font(18), anchor="mm")
    im.save(os.path.join(OUT, "federverschluss.png"), optimize=True)


def slider_types():
    """Federriegel: Deckel + Wand mit Schlitzen, Riegel und Halter, Schnitt durch die geschlossene Box
    (Riegel zwischen Wand und innerer Lage)."""
    spec = SliderLatchSpec(inner=3.0)
    L = [np.array([[0, 0], [110, 0], [110, 45], [0, 45.]])]
    W = [np.array([[110, 0], [0, 0], [0, -35], [110, -35.]])]
    lid_slots, wall_slots, _, _, dims = slider_latch(L, W, spec)
    plate, _ = slider_plate(spec)
    im = Image.new("RGB", (1100, 470), "white")
    d = ImageDraw.Draw(im)
    blue, dark = (150, 190, 230), (190, 160, 110)
    sc, ox, oy = 2.6, 20, 160

    def P(r, s=sc, x0=ox, y0=oy):
        return [(x0 + x * s, y0 - y * s) for x, y in r]
    d.polygon(P(L[0]), fill=blue, outline=TEXT)
    d.polygon(P(W[0]), fill=HOLZ, outline=TEXT)
    for r in lid_slots + wall_slots:
        d.polygon(P(r), fill="white", outline=TEXT)
    d.text((ox + 4, oy - 40 * sc), _t("Deckel"), fill=TEXT, font=_font(15), anchor="lm")
    d.text((ox + 4, oy + 30 * sc), _t("Vorderwand"), fill=TEXT, font=_font(15), anchor="lm")
    d.text((ox + 55 * sc, 445), _t("Deckel und Vorderwand"), fill=TEXT, font=_font(18), anchor="mm")
    # Riegel und Halter
    s2, x2, y2 = 5.0, 330, 90
    d.polygon(P(plate[0], s2, x2, y2), fill=HOLZ, outline=TEXT)
    for r in plate[1:]:
        d.polygon(P(r, s2, x2, y2), fill="white", outline=TEXT)
    k = slider_key(spec)
    for i in range(2):
        d.polygon(P(k, s2, x2 + 40 + i * 90, y2 + 200), fill=HOLZ, outline=TEXT)
    d.text((x2 + 40 * s2, 445), _t("Riegel und Halter"), fill=TEXT, font=_font(18), anchor="mm")
    # Schnitt quer zur Wand: Wand links (z 0..t), Riegel dahinter, Deckel oben, Halter durch Wand und Riegel
    s3, x3, y3 = 6.0, 820, 150
    t = spec.thickness
    lid_c, wall_c = (100, 140, 190), dark

    def Q(pts):
        return [(x3 + z * s3, y3 - y * s3) for z, y in pts]
    d.polygon(Q([(0, -35), (t, -35), (t, 0), (0, 0)]), fill=wall_c, outline=TEXT)
    d.polygon(Q([(t, -dims["height"]), (2 * t, -dims["height"]), (2 * t, 0), (t, 0)]), fill=HOLZ, outline=TEXT)
    d.polygon(Q([(2 * t, -35), (3 * t, -35), (3 * t, 0), (2 * t, 0)]), fill=wall_c, outline=TEXT)
    top = spec.lid + spec.clearance + spec.head
    d.polygon(Q([(t, 0), (2 * t, 0), (2 * t, top), (t, top)]), fill=HOLZ, outline=TEXT)
    d.polygon(Q([(0, 0), (t - 0.08, 0), (t - 0.08, spec.lid), (0, spec.lid)]), fill=lid_c, outline=TEXT)
    d.polygon(Q([(2 * t + 0.08, 0), (34, 0), (34, spec.lid), (2 * t + 0.08, spec.lid)]), fill=lid_c, outline=TEXT)
    d.text((x3 + 3 * t * s3 + 8, y3 + 28 * s3), _t("innere Lage"), fill=TEXT, font=_font(15), anchor="lm")
    ky, kh = dims["key_y"], spec.key
    d.polygon(Q([(z, -y) for z, y in slider_key(spec) + [0, -ky - kh / 2]]), fill=(200, 160, 110), outline=TEXT)
    d.text((x3 - 8, y3 + 20 * s3), _t("Wand"), fill=TEXT, font=_font(15), anchor="rm")
    d.text((x3 + 36 * s3, y3 - 2 * s3), _t("Deckel"), fill=TEXT, font=_font(15), anchor="lm")
    d.text((x3 + 3 * t * s3 + 8, y3 + ky * -s3), _t("Halter"), fill=TEXT, font=_font(15), anchor="lm")
    d.text((x3 + 90, 445), _t("Schnitt"), fill=TEXT, font=_font(18), anchor="mm")
    im.save(os.path.join(OUT, "federriegel.png"), optimize=True)


def bend_example():
    """Biegescharnier zwischen zwei Kanten: vorher zwei Teile mit markierten Kanten, nachher ein Teil."""
    from tilaser.core.edgealign import Edge
    from tilaser.core.patterns import bend_between
    A = [np.array([[0, 0], [70, 0], [70, 45], [0, 45.]])]
    B = [np.array([[95, 0], [145, 0], [145, 30], [95, 30.]])]
    target = Edge("a", np.array([70., 45.]), np.array([0., 45.]), np.array([0., 1.]))
    moving = Edge("b", np.array([95., 30.]), np.array([95., 0.]), np.array([-1., 0.]))
    _, merged, slits, L, _ = bend_between(A, B, moving, target, 8, 90, 3)
    im = Image.new("RGB", (900, 470), "white")
    d = ImageDraw.Draw(im)
    sc, ox, oy = 2.8, 30, 380

    def P(r, x0=ox):
        return [(x0 + x * sc, oy - y * sc) for x, y in r]
    for r in A + B:
        d.polygon(P(r), fill=HOLZ, outline=TEXT)
    for e in (target, moving):
        d.line(P([e.a, e.b]), fill=(220, 120, 0), width=5)
    d.text((ox + 72 * sc, 440), _t("Vorher: zwei Kanten anklicken"), fill=TEXT, font=_font(18), anchor="mm")
    ox2 = 560
    d.polygon(P(merged[0].pts, ox2), fill=HOLZ, outline=TEXT)
    for q in slits:
        d.line(P(q.pts, ox2), fill=(200, 40, 40), width=1)
    d.text((ox2 + 35 * sc, 440), _t("Nachher: ein Teil mit Biegezone"), fill=TEXT, font=_font(18), anchor="mm")
    im.save(os.path.join(OUT, "biegezone_kanten.png"), optimize=True)


def numbering_example():
    """Teile nummerieren: gleiche Teile (auch gedreht) mit gleicher Nummer."""
    from tilaser.core.numbering import group_parts, number_paths, reading_order
    from tilaser.core.text_import import default_font
    L = np.array([[0, 0], [40, 0], [40, 12], [12, 12], [12, 30], [0, 30.]])
    sq = np.array([[0, 0], [28, 0], [28, 28], [0, 28.]])
    hole = g.circle_points(14, 14, 5)
    plate = np.array([[0, 0], [60, 0], [60, 22], [0, 22.]])

    def tf(rs, ang, dx, dy):
        m = g.translate(dx, dy) @ g.rotate(ang)
        return [g.apply_matrix(m, r) for r in rs]
    parts = [tf([L], 0, 0, 60), tf([sq, hole], 0, 60, 60), tf([L], 90, 150, 60), tf([plate], 0, 165, 66),
             tf([sq, hole], 25, 15, 5), tf([plate], 0, 60, 8), tf([L], 180, 175, 38)]
    order = reading_order(parts)
    groups = group_parts([parts[i] for i in order])
    font = default_font()
    im = Image.new("RGB", (900, 380), "white")
    d = ImageDraw.Draw(im)
    sc, ox, oy = 3.4, 30, 340

    def P(r):
        return [(ox + x * sc, oy - y * sc) for x, y in r]
    for k, i in enumerate(order):
        rs = parts[i]
        d.polygon(P(rs[0]), fill=HOLZ, outline=TEXT)
        for r in rs[1:]:
            d.polygon(P(r), fill="white", outline=TEXT)
        polys, _ = number_paths(str(groups[k] + 1), rs, font, 7.0) if font else ([], 0)
        for q in polys:
            d.polygon(P(q.pts), fill=(120, 70, 30))
    im.save(os.path.join(OUT, "teile_nummerieren.png"), optimize=True)


def hinge_types():
    """Die drei Arten des Biegescharniers nebeneinander."""
    rect = [g.Polyline(np.array([[0, 0], [70, 0], [70, 40], [0, 40]], float), True)]
    tiles = [tile(pt.living_hinge(rect, 14, 2.5, 2.0, 3, 0, k), rect, label, False, size=(300, 200), sc=3.8)
             for k, label in (("straight", "Normal"), ("triple", "Dreifach versetzt"), ("wave", "Wellenschlitze"))]
    sheet(tiles, 3, "scharnier_arten.png")


if __name__ == "__main__":
    main()
