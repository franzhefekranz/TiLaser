"""Hilfslinien und Messen (ohne Qt).

Eine Hilfslinie ist ("v", x) – senkrecht bei x – oder ("h", y) – waagrecht bei y, in Weltkoordinaten (mm,
Y nach oben). Teile und Zeichenpunkte rasten an ihnen ein.
"""
from __future__ import annotations

import math


def clean(guides) -> list[tuple[str, float]]:
    """Gespeicherte Liste prüfen: nur ("v"|"h", Zahl)."""
    out = []
    for g in guides or []:
        try:
            o, p = g[0], float(g[1])
        except (TypeError, ValueError, IndexError):
            continue
        if o in ("v", "h") and math.isfinite(p):
            out.append((o, p))
    return out


def positions(guides, orient: str) -> list[float]:
    return [p for o, p in guides if o == orient]


def snap_value(v: float, pos, tol: float) -> float | None:
    """Nächste Hilfslinie zu v innerhalb tol (Rückgabe: ihre Lage) oder None."""
    best = None
    for p in pos:
        d = abs(p - v)
        if d <= tol and (best is None or d < abs(best - v)):
            best = p
    return best


def snap_point(x: float, y: float, guides, tol: float) -> tuple[float | None, float | None]:
    """Punkt an senkrechte (x) und waagrechte (y) Hilfslinien fangen; je Achse None, wenn keine nah genug."""
    return snap_value(x, positions(guides, "v"), tol), snap_value(y, positions(guides, "h"), tol)


def snap_bbox(bb, guides, tol: float) -> tuple[float | None, float | None]:
    """Verschiebung (dx, dy), die eine Kante oder die Mitte des Rahmens bb = (x0, y0, x1, y1) genau auf die
    nächste Hilfslinie legt; je Achse None, wenn keine näher als tol ist."""
    res: list[float | None] = []
    for orient, a, b in (("v", bb[0], bb[2]), ("h", bb[1], bb[3])):
        best = None
        for p in positions(guides, orient):
            for c in (a, (a + b) / 2, b):
                d = p - c
                if abs(d) <= tol and (best is None or abs(d) < abs(best)):
                    best = d
        res.append(best)
    return res[0], res[1]


def measure(a, b) -> dict:
    """Abstand, Versatz und Winkel (Grad, gegen die x-Achse, gegen den Uhrzeigersinn) von a nach b."""
    dx, dy = float(b[0] - a[0]), float(b[1] - a[1])
    return {"dist": math.hypot(dx, dy), "dx": dx, "dy": dy,
            "angle": math.degrees(math.atan2(dy, dx)) if (dx or dy) else 0.0}


def constrain_angle(a, b, step_deg: float = 15.0):
    """b so auf einen Strahl von a legen, dass der Winkel ein Vielfaches von step_deg ist (Länge bleibt)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    r = math.hypot(dx, dy)
    if r < 1e-12:
        return (a[0], a[1])
    ang = round(math.degrees(math.atan2(dy, dx)) / step_deg) * step_deg
    return (a[0] + r * math.cos(math.radians(ang)), a[1] + r * math.sin(math.radians(ang)))


def ruler_steps(px_per_mm: float, min_px: float = 60.0) -> tuple[float, float]:
    """Abstand der beschrifteten Striche und der kleinen Striche (mm) für das Lineal bei diesem Zoom."""
    major = 10000.0
    for s in (0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000):
        if s * px_per_mm >= min_px:
            major = float(s)
            break
    for div in (10, 5, 2, 1):
        if major / div * px_per_mm >= 5:
            return major, major / div
    return major, major
