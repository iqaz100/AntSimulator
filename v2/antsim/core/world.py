"""Świat symulacji — agregat (Aggregate Root).

Jedyny właściciel stanu: gniazdo, mrówki, jedzenie, przeszkody i siatka
feromonów. Udostępnia też zapytania przestrzenne używane przez zachowania.
Nie wie nic o pygame ani o renderowaniu.
"""

from __future__ import annotations

import math

from antsim.core.events import EventBus
from antsim.core.vector import Vec2
from antsim.entities.food import Food
from antsim.entities.nest import Nest
from antsim.entities.obstacle import Obstacle
from antsim.pheromones.grid import PheromoneGrid
from config.settings import SimulationConfig


class World:
    def __init__(self, config: SimulationConfig) -> None:
        self.config = config
        self.events = EventBus()
        self.nest = Nest(Vec2(config.width / 2.0, config.height / 2.0), config.nest_radius)
        self.ants: list = []
        self.foods: list[Food] = []
        self.obstacles: list[Obstacle] = []
        self.pheromones = PheromoneGrid(
            width=config.width,
            height=config.height,
            cell_size=config.cell_size,
            evaporation=config.evaporation,
            diffusion=config.diffusion,
            max_value=config.deposit_max,
        )

    def point_in_obstacle(self, point: Vec2) -> bool:
        """Czy punkt leży wewnątrz którejkolwiek przeszkody."""
        return any(obstacle.contains(point) for obstacle in self.obstacles)

    def nearest_food(self, position: Vec2, radius: float) -> Food | None:
        """Najbliższe niepuste źródło, którego *brzeg* jest w zasięgu ``radius``."""
        best: Food | None = None
        best_distance = radius
        for food in self.foods:
            if food.is_empty():
                continue
            distance = position.distance_to(food.position) - food.radius
            if distance <= best_distance:
                best_distance = distance
                best = food
        return best

    def nearest_free_point(self, point: Vec2) -> Vec2:
        """Najbliższe (w przybliżeniu) miejsce na planszy poza przeszkodami.

        Przeszukuje coraz większe okręgi wokół punktu. Gdy wolnego miejsca nie ma,
        zwraca punkt wejściowy.
        """
        if not self.point_in_obstacle(point):
            return point
        width, height = self.config.width, self.config.height
        step = 4.0
        for ring in range(1, int(math.hypot(width, height) / step) + 1):
            for i in range(16):
                candidate = point + Vec2.from_angle(math.pi / 8.0 * i, ring * step)
                if (0.0 <= candidate.x <= width and 0.0 <= candidate.y <= height
                        and not self.point_in_obstacle(candidate)):
                    return candidate
        return point
