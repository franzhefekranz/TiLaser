"""Skalen-Generator: Lineal- und Kreisskalen mit Teilstrichen und Zahlen.

Alles wird als einfache Linie erzeugt (Striche und Zahlen in Einlinienschrift) – zum Gravieren auf einer
Ebene „Schneiden“ mit wenig Leistung. Typische Anwendungen: Lineale, Messschieber-Skalen, Drehknopf-Skalen,
Winkelmesser und Gradscheiben.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from . import geometry as g
from .hershey import font_id, text_polylines


@dataclass
class ScaleSpec:
    kind: str = "linear"          # "linear" oder "circle"
    # Lineal
    length: float = 100.0         # mm
    step: float = 1.0             # mm zwischen zwei Teilstrichen
    # Kreis
    radius: float = 40.0          # mm (Grundkreis, an dem die Striche ansetzen)
    start: float = 90.0           # Grad: Lage des ersten Strichs (90 = oben)
    sweep: float = 360.0          # Grad: überstrichener Winkel
    divisions: int = 72           # Anzahl Teilstriche über den Winkel
    clockwise: bool = True
    # gemeinsam
    mid_every: int = 5            # jeder n-te Strich mittellang (0 = keine)
    major_every: int = 10         # jeder n-te Strich lang und beschriftet
    minor_len: float = 2.0
    mid_len: float = 3.5
    major_len: float = 5.0
    outward: bool = True          # Lineal: Striche nach oben; Kreis: nach außen
    labels: bool = True
    label_start: float = 0.0      # Wert am ersten Hauptstrich
    label_step: float = 10.0      # Wertzuwachs je Hauptstrich
    label_size: float = 3.0       # mm Schriftgröße
    label_gap: float = 1.0        # mm Abstand Strichende – Zahl
    rotate_labels: bool = True    # Kreis: Zahlen mit dem Strich mitdrehen (sonst waagerecht)
    baseline: bool = True         # Grundlinie bzw. Grundkreis mitzeichnen
    font: str = "futural"


def _fmt(v: float) -> str:
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s.replace(".", ",")


def _label(text: str, spec: ScaleSpec) -> list[g.Polyline]:
    """Zahl, zentriert um (0, 0)."""
    polys = text_polylines(text, font_id(spec.font), spec.label_size)
    if not polys:
        return []
    x0, y0, x1, y1 = g.bbox_of(polys)
    return [g.Polyline(p.pts - [(x0 + x1) / 2, (y0 + y1) / 2], False) for p in polys]


def _tick_len(i: int, spec: ScaleSpec) -> tuple[float, bool]:
    major = spec.major_every > 0 and i % spec.major_every == 0
    if major:
        return spec.major_len, True
    if spec.mid_every > 0 and i % spec.mid_every == 0:
        return spec.mid_len, False
    return spec.minor_len, False


def linear_scale(spec: ScaleSpec) -> list[g.Polyline]:
    """Lineal von x = 0 bis length auf der Grundlinie y = 0."""
    if spec.step <= 0 or spec.length <= 0:
        raise ValueError("Länge und Strichabstand müssen größer als 0 sein.")
    n = int(math.floor(spec.length / spec.step + 1e-9))
    if n > 20000:
        raise ValueError("Zu viele Teilstriche – größeren Strichabstand wählen.")
    sgn = 1.0 if spec.outward else -1.0
    out: list[g.Polyline] = []
    if spec.baseline:
        out.append(g.Polyline(np.array([[0, 0], [n * spec.step, 0]], float), False))
    k = 0
    for i in range(n + 1):
        x = i * spec.step
        L, major = _tick_len(i, spec)
        out.append(g.Polyline(np.array([[x, 0], [x, sgn * L]], float), False))
        if major and spec.labels:
            val = spec.label_start + k * spec.label_step
            k += 1
            lab = _label(_fmt(val), spec)
            if lab:
                h = g.bbox_of(lab)[3] - g.bbox_of(lab)[1]
                cy = sgn * (L + spec.label_gap + h / 2)
                out += [g.Polyline(p.pts + [x, cy], False) for p in lab]
    return out


def circle_scale(spec: ScaleSpec) -> list[g.Polyline]:
    """Kreisskala um (0, 0)."""
    if spec.radius <= 0 or spec.divisions <= 0 or spec.sweep <= 0:
        raise ValueError("Radius, Winkel und Teilung müssen größer als 0 sein.")
    full = abs(spec.sweep - 360.0) < 1e-9
    n = spec.divisions
    d_ang = spec.sweep / n
    sgn_a = -1.0 if spec.clockwise else 1.0
    sgn_r = 1.0 if spec.outward else -1.0
    if not spec.outward and spec.major_len >= spec.radius:
        raise ValueError("Die Striche sind länger als der Radius – kürzere Striche oder größeren Radius wählen.")
    out: list[g.Polyline] = []
    if spec.baseline:
        a = np.radians(spec.start + sgn_a * np.linspace(0, spec.sweep, max(16, int(spec.sweep / 2)) + 1))
        out.append(g.Polyline(np.c_[spec.radius * np.cos(a), spec.radius * np.sin(a)], full))
        if full:
            out[-1] = g.Polyline(out[-1].pts[:-1], True)
    k = 0
    for i in range(n if full else n + 1):
        ang = math.radians(spec.start + sgn_a * i * d_ang)
        u = np.array([math.cos(ang), math.sin(ang)])
        L, major = _tick_len(i, spec)
        r0, r1 = spec.radius, spec.radius + sgn_r * L
        out.append(g.Polyline(np.array([u * r0, u * r1]), False))
        if major and spec.labels:
            val = spec.label_start + k * spec.label_step
            k += 1
            lab = _label(_fmt(val), spec)
            if not lab:
                continue
            bb = g.bbox_of(lab)
            half = 0.5 * math.hypot(bb[2] - bb[0], bb[3] - bb[1]) if not spec.rotate_labels else \
                0.5 * (bb[3] - bb[1])
            rl = r1 + sgn_r * (spec.label_gap + half)
            if rl <= 0:
                continue
            m = g.translate(*(u * rl))
            if spec.rotate_labels:                      # Fuß der Zahl zeigt zur Mitte
                m = m @ g.rotate(math.degrees(ang) - 90.0)
            out += [p.transformed(m) for p in lab]
    return out


def make_scale(spec: ScaleSpec) -> list[g.Polyline]:
    return circle_scale(spec) if spec.kind == "circle" else linear_scale(spec)
