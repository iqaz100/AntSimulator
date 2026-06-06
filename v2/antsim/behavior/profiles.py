"""Profile (role) mrówek — eksplorator vs. robotnica.

Profil modyfikuje sterowanie pojedynczej mrówki przez mnożniki nakładane na wagi
z konfiguracji (dzięki temu zmiany globalnych nastaw nadal działają):

* **Robotnica** (większość) — eksploatuje istniejący szlak (mnożniki = 1).
* **Eksplorator** (mniejszość) — mocno błądzi i słabo podąża za feromonem,
  a z gniazda zawsze wychodzi „w teren" (nie wskakuje na szlak). Dzięki temu
  odkrywa skróty i warianty trasy, których robotnice potem nie znajdują.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AntProfile:
    name: str
    wander_mult: float = 1.0       # mnożnik siły błądzenia
    pheromone_mult: float = 1.0    # mnożnik wpływu feromonu na kierunek
    explores_on_exit: bool = False  # czy z gniazda wychodzi w teren (ignoruje szlak)


FORAGER = AntProfile("forager")
EXPLORER = AntProfile("explorer", wander_mult=4.0, pheromone_mult=0.15, explores_on_exit=True)
