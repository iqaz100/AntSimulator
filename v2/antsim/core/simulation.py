"""Symulacja — orkiestracja kroku modelu.

Buduje świat z konfiguracji (fabryka) i wykonuje kolejne kroki czasu. Jest
całkowicie niezależna od pygame, więc daje się testować jednostkowo.
"""

from __future__ import annotations

import math
import random

from antsim.behavior.profiles import EXPLORER, FORAGER
from antsim.behavior.states import SearchingState
from antsim.core.vector import Vec2
from antsim.core.world import World
from antsim.entities.ant import Ant
from antsim.entities.food import Food
from antsim.entities.obstacle import Obstacle
from antsim.pheromones.grid import PheromoneGrid
from antsim.stats.collector import StatsCollector
from config.settings import SimulationConfig

# Najdłuższy ruch mrówki w jednym podkroku [px]. Bez podziału szybka mrówka
# (suwak do 1000 px/s) przeskakiwałaby narożniki przeszkód i wąskie szlaki.
_MAX_MOVE_PER_SUBSTEP = 8.0


class Simulation:
    def __init__(self, config: SimulationConfig, seed: int | None = None) -> None:
        if seed is not None:
            random.seed(seed)
        self.config = config
        self.world = World(config)
        self.stats = StatsCollector(
            self.world.events,
            sample_interval=config.stats_sample_interval,
            history_size=config.stats_history_size,
        )
        self._populate()

    # --- Budowa stanu początkowego (fabryka) ---

    def _populate(self) -> None:
        self._spawn_ants(self.config.ant_count)
        for _ in range(self.config.food_source_count):
            self._spawn_food()

    def _spawn_ants(self, count: int) -> None:
        nest = self.world.nest
        for _ in range(count):
            offset = Vec2.from_angle(
                random.uniform(0.0, 2.0 * math.pi),
                random.uniform(0.0, nest.radius),
            )
            position = self.world.nearest_free_point(nest.position + offset)
            self.world.ants.append(Ant(position, SearchingState()))
        self._assign_roles()

    def _assign_roles(self) -> None:
        """Utrzymuje dokładny odsetek eksploratorów w całej kolonii."""
        ants = self.world.ants
        explorers = round(len(ants) * self.config.explorer_ratio)
        for index, ant in enumerate(ants):
            ant.profile = EXPLORER if index < explorers else FORAGER

    def _spawn_food(self) -> None:
        cfg = self.config
        nest = self.world.nest
        for _ in range(50):
            position = Vec2(
                random.uniform(cfg.food_radius, cfg.width - cfg.food_radius),
                random.uniform(cfg.food_radius, cfg.height - cfg.food_radius),
            )
            if position.distance_to(nest.position) >= cfg.food_min_distance_from_nest:
                self.world.foods.append(Food(position, cfg.food_amount, cfg.food_radius))
                return

    # --- Interakcja użytkownika (sterowanie) ---

    def add_ants(self, count: int) -> None:
        self._spawn_ants(count)

    def set_population(self, target: int) -> None:
        """Ustawia liczebność kolonii — dodaje nowe lub usuwa nadmiarowe mrówki."""
        target = max(0, target)
        current = len(self.world.ants)
        if target > current:
            self._spawn_ants(target - current)
        elif target < current:
            removed = self.world.ants[target:]
            del self.world.ants[target:]
            for ant in removed:
                self.world.events.emit("ant_removed", ant=ant)
            self._assign_roles()

    def set_explorer_ratio(self, ratio: float) -> None:
        """Ustawia odsetek eksploratorów i przelicza role w istniejącej kolonii."""
        self.config.explorer_ratio = max(0.0, min(1.0, ratio))
        self._assign_roles()

    def add_food_at(self, position: Vec2) -> None:
        """Stawia źródło jedzenia (w całości na planszy); pomija wnętrze przeszkody."""
        cfg = self.config
        position = self._clamp_to_board(position, cfg.food_radius)
        if self.world.point_in_obstacle(position):
            return
        self.world.foods.append(Food(position, cfg.food_amount, cfg.food_radius))

    def _clamp_to_board(self, point: Vec2, margin: float = 0.0) -> Vec2:
        """Przycina punkt do planszy z marginesem (na ciasnej planszy: do środka)."""
        def clamp(value: float, size: float) -> float:
            edge = min(margin, size / 2.0)
            return max(edge, min(size - edge, value))

        return Vec2(clamp(point.x, self.config.width), clamp(point.y, self.config.height))

    def add_obstacle_at(self, position: Vec2) -> None:
        """Stawia kwadratową przeszkodę wyśrodkowaną na punkcie.

        Pomija miejsce na gnieździe, środek źródła jedzenia oraz punkty już pokryte
        przeszkodą — dzięki temu trzymanie PPM maluje ścianę bez nakładania
        duplikatów co klatkę. Mrówki z zajętego miejsca są wypychane na zewnątrz.
        """
        cfg = self.config
        size = cfg.obstacle_place_size
        if position.distance_to(self.world.nest.position) < self.world.nest.radius + size:
            return
        if self.world.point_in_obstacle(position):
            return
        obstacle = Obstacle(position.x - size / 2.0, position.y - size / 2.0, size, size)
        if any(obstacle.contains(food.position) for food in self.world.foods):
            return
        self.world.obstacles.append(obstacle)
        self._free_trapped_ants()

    def _free_trapped_ants(self) -> None:
        for ant in self.world.ants:
            ant.position = self.world.nearest_free_point(ant.position)

    def resize(self, width: int, height: int) -> None:
        """Dopasowuje świat do nowych wymiarów okna (np. pełny ekran).

        Buduje nową siatkę feromonów, przenosząc nakładający się fragment starej
        (szlaki nie znikają przy zmianie rozmiaru), oraz przycina pozycje mrówek,
        gniazda i jedzenia do nowych granic. Przeszkody spoza planszy oraz te, na
        które nasunęło się gniazdo lub jedzenie, są usuwane.
        """
        width = max(1, int(width))
        height = max(1, int(height))
        self.config.width = width
        self.config.height = height

        old = self.world.pheromones
        new_grid = PheromoneGrid(
            width, height, self.config.cell_size,
            old.evaporation, old.diffusion, old.max_value,
        )
        rows = min(old.rows, new_grid.rows)
        cols = min(old.cols, new_grid.cols)
        new_grid.grid[:, :rows, :cols] = old.grid[:, :rows, :cols]
        self.world.pheromones = new_grid

        nest = self.world.nest
        nest.position = self._clamp_to_board(nest.position, nest.radius)
        for food in self.world.foods:
            food.position = self._clamp_to_board(food.position, food.radius)
        self.world.obstacles = [
            obstacle for obstacle in self.world.obstacles
            if obstacle.x < width and obstacle.y < height
            and obstacle.distance_to(nest.position) > nest.radius
            and not any(obstacle.contains(food.position) for food in self.world.foods)
        ]
        for ant in self.world.ants:
            ant.position = self._clamp_to_board(ant.position)
        self._free_trapped_ants()

    def clear_obstacles(self) -> None:
        self.world.obstacles.clear()

    def clear_pheromones(self) -> None:
        self.world.pheromones.clear()

    # --- Krok symulacji ---

    def step(self, dt: float) -> None:
        substeps = max(1, math.ceil(self.config.ant_speed * dt / _MAX_MOVE_PER_SUBSTEP))
        for _ in range(substeps):
            for ant in self.world.ants:
                ant.update(self.world, dt / substeps)
        self.world.pheromones.update(dt)
        self._prune_depleted_food()
        self.stats.tick(dt, self.world)

    def _prune_depleted_food(self) -> None:
        """Usuwa wyczerpane źródła jedzenia (np. po wielu kliknięciach myszą)."""
        if any(food.is_empty() for food in self.world.foods):
            self.world.foods = [food for food in self.world.foods if not food.is_empty()]
