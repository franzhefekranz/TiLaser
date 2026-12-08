"""Gelaserte Bereiche mitverfolgen.

Aus dem gesendeten G-Code werden die Bewegungen mit Zeilennummer gelesen. Während der Auftrag läuft, sagen
die Bestätigungen der Steuerung (welche Zeilen angenommen sind) und die gemeldete Kopfposition, wie weit der
Laser wirklich ist: Die Steuerung puffert einige Zeilen im Voraus, deshalb wird zusätzlich der Abschnitt
gesucht, auf dem der Kopf gerade steht. Fertige Brennabschnitte werden gezählt – so lässt sich anzeigen, wie
oft eine Stelle schon gelasert wurde (mehrere Durchgänge, ein Auftrag mehrmals gestartet).
"""
from __future__ import annotations

import math
import re

import numpy as np

from .sender import clean_line

# Farben (RGBA) der Markierung: 1., 2., 3., ab 4. Mal gelasert – deutlich verschiedene Farbtöne (grün, blau,
# magenta, orange), halb durchsichtig, damit die Zeichnung darunter sichtbar bleibt
BURN_COLORS = ((46, 175, 60, 110), (30, 110, 235, 115), (220, 20, 140, 115), (255, 140, 0, 125))
BURN_NAMES = ("grün", "blau", "magenta", "orange")
BURN_WIDTH_PX = 10         # Breite des Streifens auf dem Bildschirm

_WORD = re.compile(r"([A-Z])\s*([-+]?(?:\d+\.?\d*|\.\d+))")


def job_moves(lines: list[str], offset=(0.0, 0.0), y_scale: float = 1.0) -> np.ndarray:
    """Bewegungen eines Auftrags: Array (N, 6) mit Zeile, x0, y0, x1, y1, brennt (1/0).

    Die Zeilennummer zählt wie beim Senden nur die bereinigten, nicht leeren Zeilen. Die Koordinaten werden
    in Zeichenflächen-Koordinaten zurückgerechnet (Auftragsversatz abgezogen, Y-Skalierung des Drehtischs
    herausgerechnet). Gebrannt wird bei G1/G2/G3 mit eingeschaltetem Laser (M3/M4) und S > 0; G0 nie
    (Lasermodus). Bögen werden als gerade Strecke zum Endpunkt angenähert."""
    ys = y_scale if abs(y_scale) > 1e-12 else 1.0
    ox, oy = offset
    x = y = None
    absolute, motion, laser, s = True, 0, False, 0.0
    out = []
    idx = 0
    for raw in lines:
        c = clean_line(raw)
        if not c:
            continue
        words = _WORD.findall(c.upper())
        nx, ny, moved = x, y, False
        for letter, val in words:
            v = float(val)
            if letter == "G":
                g = v if abs(v - round(v)) > 1e-9 else float(round(v))
                if g in (0, 1, 2, 3):
                    motion = int(g)
                elif g == 90:
                    absolute = True
                elif g == 91:
                    absolute = False
            elif letter == "M":
                m = int(round(v))
                if m in (3, 4):
                    laser = True
                elif m == 5:
                    laser = False
            elif letter == "S":
                s = v
            elif letter == "X":
                nx = v if absolute or x is None else x + v
                moved = True
            elif letter == "Y":
                ny = v if absolute or y is None else y + v
                moved = True
        if moved and nx is not None and ny is not None:
            if x is not None and y is not None and (abs(nx - x) > 1e-9 or abs(ny - y) > 1e-9):
                burn = motion in (1, 2, 3) and laser and s > 0
                out.append((idx, x - ox, y / ys - oy, nx - ox, ny / ys - oy, 1.0 if burn else 0.0))
            x, y = nx, ny
        idx += 1
    return np.array(out, float).reshape(-1, 6)


def _seg_dist(p, seg) -> tuple[float, float]:
    """Abstand von p zur Strecke und Lage des Fußpunkts (0…1)."""
    x0, y0, x1, y1 = seg
    dx, dy = x1 - x0, y1 - y0
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 < 1e-18 else max(0.0, min(1.0, ((p[0] - x0) * dx + (p[1] - y0) * dy) / L2))
    return math.hypot(p[0] - (x0 + t * dx), p[1] - (y0 + t * dy)), t


class BurnTracker:
    """Verfolgt, welche Bewegungen eines Auftrags schon ausgeführt sind.

    update() liefert die neu fertigen Brennabschnitte (Indizes in ``moves``) und den gerade laufenden
    Abschnitt als (Index, Anteil 0…1) oder None."""

    LAG = 24            # ohne Positionsmeldung: so viele bestätigte Zeilen gelten noch als im Puffer
    BLIND = 10          # so viele Fortschrittsmeldungen ohne Position abwarten, bevor ohne Position markiert wird
    # Mehr Zeilen kann keine Steuerung im Voraus angenommen haben (Planer bis ~128 Blöcke + Empfangspuffer).
    # Bewusst großzügig: Steuerungen mit großem Planer (ESP32/FluidNC, grblHAL) puffern bei kurzen Rasterzeilen
    # weit mehr als 48 Zeilen – ein knapper Wert ließ die Markierung dem Laser vorauslaufen. Maßgeblich ist die
    # Kopfposition; diese Grenze greift nur, wenn sie länger keinen passenden Abschnitt findet.
    BUFFER = 300

    def __init__(self, lines: list[str], offset=(0.0, 0.0), y_scale: float = 1.0, tol: float = 0.3):
        self.moves = job_moves(lines, offset, y_scale)
        self.offset = offset
        self.ys = y_scale if abs(y_scale) > 1e-12 else 1.0
        self.tol = tol
        self.done = 0                     # alle Bewegungen davor sind ausgeführt
        self.acked = 0
        self.had_pos = False
        self.blind = 0                    # Bestätigungen ohne jede Positionsmeldung bisher

    def _finish_upto(self, k: int) -> list[int]:
        k = min(k, len(self.moves))
        if k <= self.done:
            return []
        new = [i for i in range(self.done, k) if self.moves[i, 5] > 0]
        self.done = k
        return new

    def _count_blind(self) -> int:
        self.blind += 1
        return self.blind

    def _sent_end(self) -> int:
        """Erste Bewegung, deren Zeile noch nicht bestätigt ist."""
        return int(np.searchsorted(self.moves[:, 0], self.acked, side="left")) if len(self.moves) else 0

    def update(self, acked: int | None = None, pos=None):
        if acked is not None:
            self.acked = max(self.acked, int(acked))
        end = self._sent_end()
        current = None
        new: list[int] = []
        if pos is not None and len(self.moves):
            self.had_pos = True
            p = (pos[0] - self.offset[0], pos[1] / self.ys - self.offset[1])
            # was mehr als den Puffer vor der letzten bestätigten Zeile liegt, ist sicher ausgeführt – auch
            # wenn der Kopf gerade über dieselbe Stelle fährt (zweiter Durchgang derselben Kontur)
            sure = int(np.searchsorted(self.moves[:, 0], self.acked - self.BUFFER, side="left"))
            new = self._finish_upto(sure)
            hi = min(end, self.done + 4000)
            for k in range(self.done, hi):
                d, t = _seg_dist(p, self.moves[k, 1:5])
                if d <= self.tol:
                    # steht der Kopf am Ende dieses und am Anfang des nächsten Abschnitts, zählt dieser als fertig
                    if t > 0.999 and k + 1 < hi:
                        continue
                    new += self._finish_upto(k)
                    current = (k, t)
                    break
        elif not self.had_pos and acked is not None and self._count_blind() > self.BLIND:
            # Steuerung meldet keine Position (z. B. Marlin während eines Auftrags): mit Abstand nachziehen.
            # Erst nach einigen Meldungen – am Anfang füllt sich der Puffer schneller als die erste
            # Positionsmeldung kommt, sonst liefe die Markierung dem Laser voraus.
            lag_end = int(np.searchsorted(self.moves[:, 0], self.acked - self.LAG, side="left")) if len(self.moves) else 0
            new = self._finish_upto(lag_end)
        return new, current

    def finish(self) -> list[int]:
        """Auftrag ist fertig: alles Bestätigte ist ausgeführt."""
        return self._finish_upto(self._sent_end() if self.acked else len(self.moves))


def seg_key(x0: float, y0: float, x1: float, y1: float, grid: float = 0.01) -> tuple:
    """Schlüssel für einen Abschnitt unabhängig von der Richtung – gleiche Stelle = gleicher Schlüssel."""
    a = (round(x0 / grid), round(y0 / grid))
    b = (round(x1 / grid), round(y1 / grid))
    return (a, b) if a <= b else (b, a)
