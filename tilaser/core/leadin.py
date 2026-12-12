"""Anfahrweg, Überschnitt und Startpunkt an einer Ecke für geschlossene Schnittkonturen.

* Startpunkt an einer Ecke: Die Kontur beginnt an der Ecke, die dem eigentlich gewählten Start am nächsten
  liegt. An einer Ecke fällt die kleine Marke, die beim Ein- und Ausschalten des Lasers entsteht, kaum auf.
* Anfahrweg: Ein kurzes gerades Stück im Abfall führt auf den Startpunkt zu – bei Außenkonturen von außen,
  bei Löchern von innen. Der Laser ist schon in Bewegung, wenn er die Kontur erreicht.
* Überschnitt: Nach dem Umlauf läuft der Schnitt noch ein Stück über den Startpunkt hinaus. So bleibt an
  der Stelle, an der sich Anfang und Ende treffen, kein dünner Steg stehen.
"""
from __future__ import annotations

import numpy as np


def _ring(pts) -> np.ndarray:
    """Punkte einer geschlossenen Kontur ohne doppelten Endpunkt."""
    p = np.asarray(pts, float).reshape(-1, 2)
    if len(p) > 1 and np.allclose(p[0], p[-1]):
        p = p[:-1]
    return p


def corner_indices(pts, min_angle: float = 30.0) -> np.ndarray:
    """Indizes der Ecken: Punkte, an denen die Kontur um mindestens ``min_angle`` Grad abknickt."""
    p = _ring(pts)
    n = len(p)
    if n < 3:
        return np.zeros(0, int)
    a = p - np.roll(p, 1, axis=0)
    b = np.roll(p, -1, axis=0) - p
    la, lb = np.hypot(*a.T), np.hypot(*b.T)
    ok = (la > 1e-9) & (lb > 1e-9)
    cos = np.where(ok, (a * b).sum(1) / np.maximum(la * lb, 1e-18), 1.0)
    turn = np.degrees(np.arccos(np.clip(cos, -1, 1)))
    return np.flatnonzero(ok & (turn >= min_angle))


def start_at_corner(pts, ref=None, min_angle: float = 30.0) -> np.ndarray:
    """Geschlossene Kontur so drehen, dass sie an einer Ecke beginnt – an der, die ``ref`` (Standard:
    der bisherige Startpunkt) am nächsten liegt. Ohne Ecke (Kreis) bleibt sie unverändert."""
    p = _ring(pts)
    idx = corner_indices(p, min_angle)
    if not len(idx):
        return p
    r = p[0] if ref is None else np.asarray(ref, float)
    k = int(idx[np.argmin(np.hypot(*(p[idx] - r).T))])
    return np.roll(p, -k, axis=0)


def signed_area(pts) -> float:
    p = _ring(pts)
    return 0.5 * float(np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1]))


def lead_and_overcut(pts, lead_in: float = 0.0, overcut: float = 0.0, hole: bool = False) -> np.ndarray:
    """Brennweg einer geschlossenen Kontur (Start = pts[0]) mit Anfahrweg und Überschnitt.

    Der Anfahrweg steht senkrecht auf der Kontur (an einer Ecke auf der Winkelhalbierenden) und liegt auf
    der Abfallseite: außen bei Außenkonturen, innen bei Löchern (``hole``). Der Überschnitt folgt der
    Kontur über den Startpunkt hinaus (höchstens eine halbe Konturlänge)."""
    p = _ring(pts)
    if len(p) < 3:
        return np.vstack([p, p[:1]]) if len(p) else p
    loop = np.vstack([p, p[:1]])
    out = [loop]
    if overcut > 0:
        seg = np.hypot(*np.diff(loop, axis=0).T)
        L = float(seg.sum())
        rest = min(overcut, 0.5 * L)
        extra = []
        for i, s in enumerate(seg):
            if rest <= 1e-9:
                break
            if s >= rest:
                extra.append(loop[i] + (loop[i + 1] - loop[i]) * (rest / s))
                rest = 0.0
            else:
                extra.append(loop[i + 1])
                rest -= s
        if extra:
            out.append(np.array(extra))
    path = np.vstack(out)
    if lead_in > 0:
        # Richtung zur Abfallseite: Normale der beiden Kanten am Startpunkt gemittelt
        ccw = signed_area(p) > 0
        def outward(d):                                # nach außen zeigende Normale einer Kante
            n = np.array([d[1], -d[0]]) if ccw else np.array([-d[1], d[0]])
            return n / max(1e-12, float(np.hypot(*n)))
        d_in, d_out = p[0] - p[-1], p[1] - p[0]
        n = outward(d_in) + outward(d_out)
        if np.hypot(*n) < 1e-9:
            n = outward(d_out)
        n = n / np.hypot(*n)
        if hole:
            n = -n
        path = np.vstack([p[:1] + n * lead_in, path])
    return path


def cut_path(pts, lead_in: float = 0.0, overcut: float = 0.0, corner: bool = False, hole: bool = False,
             ref=None) -> np.ndarray:
    """Alles zusammen: optional an die Ecke drehen, dann Anfahrweg und Überschnitt."""
    p = start_at_corner(pts, ref) if corner else _ring(pts)
    if lead_in <= 0 and overcut <= 0:
        return np.vstack([p, p[:1]])
    return lead_and_overcut(p, lead_in, overcut, hole)

