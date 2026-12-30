"""Kolektor statystyk (Observer) z szeregiem czasowym.

Subskrybuje zdarzenia świata (liczy dostarczenia) i co ustalony interwał zapisuje
próbkę stanu kolonii do ograniczonej historii. Historia zasila wykresy (Etap 6).
Moduł jest wolny od pygame — to czysta logika, łatwa do testów.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from antsim.core.events import EventBus


@dataclass(frozen=True)
class Sample:
    time: float            # czas symulacji [s]
    cumulative_food: int   # łącznie dostarczone jedzenie
    rate_per_min: float    # tempo dostarczeń w ostatnim interwale [szt./min]
    population: int         # liczebność kolonii
    efficiency: float       # dostarczenia na mrówkę na minutę
    avg_return_time: float  # średni czas powrotu jedzenie->gniazdo [s] (miara długości trasy)


class StatsCollector:
    def __init__(self, events: EventBus, sample_interval: float = 1.0,
                 history_size: int = 240) -> None:
        self.food_delivered = 0
        self.elapsed_time = 0.0
        self.sample_interval = sample_interval
        self.history: deque[Sample] = deque(maxlen=history_size)

        self._since_sample = 0.0
        self._food_at_last_sample = 0
        self._pick_time: dict[int, float] = {}     # id(mrówki) -> czas podniesienia jedzenia
        self._return_times: list[float] = []        # czasy powrotu w bieżącym interwale
        self._last_avg_return = 0.0
        events.subscribe("food_picked", self._on_food_picked)
        events.subscribe("food_delivered", self._on_food_delivered)
        events.subscribe("ant_removed", self._on_ant_removed)

    def _on_food_picked(self, ant=None, **_payload) -> None:
        if ant is not None:
            self._pick_time[id(ant)] = self.elapsed_time

    def _on_food_delivered(self, ant=None, **_payload) -> None:
        self.food_delivered += 1
        picked_at = self._pick_time.pop(id(ant), None) if ant is not None else None
        if picked_at is not None:
            self._return_times.append(self.elapsed_time - picked_at)

    def _on_ant_removed(self, ant, **_payload) -> None:
        # Bez tego nowa mrówka z tym samym id() odziedziczyłaby stary czas.
        self._pick_time.pop(id(ant), None)

    def tick(self, dt: float, world) -> None:
        self.elapsed_time += dt
        self._since_sample += dt
        if self._since_sample < self.sample_interval:
            return

        delivered = self.food_delivered - self._food_at_last_sample
        rate = delivered / (self._since_sample / 60.0)
        population = len(world.ants)
        efficiency = rate / population if population else 0.0
        if self._return_times:
            self._last_avg_return = sum(self._return_times) / len(self._return_times)
        self.history.append(
            Sample(self.elapsed_time, self.food_delivered, rate, population,
                   efficiency, self._last_avg_return)
        )
        self._food_at_last_sample = self.food_delivered
        self._return_times = []
        self._since_sample = 0.0
