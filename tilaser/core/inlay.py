"""Intarsien: Einlegeteil und Aussparung, die stramm ineinanderpassen.

Der Laser nimmt beim Schneiden einen Streifen der Schnittbreite k weg – je k/2 auf beiden Seiten der
Linie. Eine ausgeschnittene Aussparung wird dadurch um k/2 größer, ein ausgeschnittenes Teil um k/2 kleiner;
zusammen fehlen k. Deshalb wird die Linie der Aussparung um k/2 nach innen und die des Einlegeteils um k/2
nach außen versetzt – beide haben danach genau das Maß der Vorlage. Mit „Passung“ wird das Einlegeteil
zusätzlich größer (> 0: stramm, Presspassung) oder kleiner (< 0: Spiel).

Die äußeren Ecken des Einlegeteils werden dabei gerundet: Der Laser rundet die inneren Ecken der Aussparung
mit seinem Radius ab, scharfe Ecken am Einlegeteil würden dort klemmen.
"""
from __future__ import annotations

from . import geometry as g
from .boolean import offset_shapes


def inlay_paths(design: list[g.Polyline], kerf: float, fit: float = 0.0):
    """(Aussparung, Einlegeteil) als geschlossene Konturen an derselben Stelle wie die Vorlage."""
    closed = [p for p in design if p.closed and len(p.pts) >= 3]
    if not closed:
        raise ValueError("Die Vorlage braucht mindestens eine geschlossene Kontur.")
    if kerf < 0:
        raise ValueError("Die Schnittbreite darf nicht negativ sein.")
    pocket = offset_shapes(closed, -kerf / 2) if kerf > 0 else [p.copy() for p in closed]
    grow = kerf / 2 + fit
    insert = offset_shapes(closed, grow, round_joins=True) if abs(grow) > 1e-9 else [p.copy() for p in closed]
    if not pocket:
        raise ValueError("Die Vorlage ist zu schmal für diese Schnittbreite – die Aussparung verschwindet.")
    if not insert:
        raise ValueError("Mit diesem Spiel verschwindet das Einlegeteil – Passung erhöhen.")
    return pocket, insert
