"""Maszyna stanów zachowania mrówki (State pattern).

Stan wie tylko, *czego mrówka teraz szuka* i *jaki ślad zostawia*. Wspólna
logika (złożenie wektorów sterowania, depozyt feromonu, ruch) żyje w klasie
bazowej, więc poszczególne stany są krótkie i czytelne.

* ``SearchingState`` — szuka jedzenia, zostawia ślad HOME, węszy ślad FOOD.
* ``ReturningState`` — niesie jedzenie, zostawia ślad FOOD, węszy ślad HOME.
"""

from __future__ import annotations

import random
from typing import TYPE_CHECKING

from antsim.behavior import steering
from antsim.core.vector import Vec2
from antsim.pheromones.grid import PheromoneGrid

if TYPE_CHECKING:
    from antsim.core.world import World
    from antsim.entities.ant import Ant


class AntState:
    """Bazowy stan — wspólny szkielet kroku mrówki."""

    deposit_layer: int = PheromoneGrid.HOME
    sense_layer: int = PheromoneGrid.FOOD

    def on_enter(self, ant: "Ant", world: "World") -> None:
        ant.time_since_goal = 0.0

    def update(self, ant: "Ant", world: "World", dt: float) -> None:
        raise NotImplementedError

    def _orient_along_trail(self, ant: "Ant", world: "World", fallback: Vec2) -> None:
        """Ustawia kurs wzdłuż najsilniejszego śladu (warstwa ``sense_layer``).

        Gdy w pobliżu nie ma śladu, używa kierunku zapasowego (``fallback``).
        Dzięki temu mrówka wychodząca z gniazda / ruszająca w powrót od razu
        wchodzi na istniejący wspólny szlak, zamiast błądzić.
        """
        cfg = world.config
        direction, strength = steering.strongest_trail_direction(
            world.pheromones, self.sense_layer, ant.position, cfg.sensor_distance
        )
        if direction is not None and strength > cfg.pheromone_sense_threshold:
            ant.heading = direction
        elif fallback.length_sq() > 0.0:
            ant.heading = fallback

    # --- Wspólne narzędzia dla podklas ---

    def _deposit_trail(self, ant: "Ant", world: "World") -> None:
        """Zostawia ślad, którego siła maleje z czasem od ostatniego celu.

        Daje to gradient: najsilniejszy ślad blisko źródła (gniazda/jedzenia).
        """
        cfg = world.config
        factor = max(0.0, 1.0 - ant.time_since_goal / cfg.deposit_decay_time)
        if factor <= 0.0:
            return
        world.pheromones.deposit(
            self.deposit_layer,
            ant.position.x,
            ant.position.y,
            cfg.deposit_amount * factor,
        )

    def _compose_direction(self, ant: "Ant", world: "World", seek_target: Vec2 | None,
                           home_vector: Vec2 | None = None) -> Vec2:
        """Składa składowe sterowania w jeden pożądany kierunek (znormalizowany)."""
        cfg = world.config
        profile = ant.profile
        contributions = [
            (ant.heading, cfg.momentum_weight),
            (steering.wander(), cfg.wander_weight * profile.wander_mult),
        ]

        ph_dir, ph_strength = steering.follow_pheromone(
            world.pheromones, self.sense_layer, ant.position, ant.heading, cfg
        )
        if ph_strength > cfg.pheromone_sense_threshold:
            strength = min(1.0, ph_strength / cfg.deposit_max)
            contributions.append((ph_dir, cfg.pheromone_weight * profile.pheromone_mult * strength))

        if seek_target is not None:
            contributions.append((steering.seek(ant.position, seek_target), cfg.seek_weight))
        if home_vector is not None:
            contributions.append((home_vector, cfg.home_vector_weight))

        edge = steering.avoid_edges(ant.position, cfg.width, cfg.height, cfg.perception_radius)
        contributions.append((edge, cfg.avoid_weight))
        if world.obstacles:
            obstacle_push = steering.avoid_obstacles(
                ant.position, world.obstacles, cfg.obstacle_avoid_lookahead
            )
            contributions.append((obstacle_push, cfg.avoid_weight))

        total_x = total_y = 0.0
        for (x, y), weight in contributions:
            total_x += x * weight
            total_y += y * weight
        result = Vec2(total_x, total_y).normalized()
        return result if result.length_sq() > 0.0 else ant.heading


class SearchingState(AntState):
    deposit_layer = PheromoneGrid.HOME
    sense_layer = PheromoneGrid.FOOD

    def on_enter(self, ant: "Ant", world: "World") -> None:
        super().on_enter(ant, world)
        # Eksplorator zawsze wychodzi "w teren" (szuka skrótów). Robotnica z pewnym
        # prawdopodobieństwem wskakuje na istniejący szlak FOOD, inaczej rusza
        # promieniście (zachowanie eksploracji/wydajności — patrz trail_rejoin_chance).
        away = (ant.position - world.nest.position).normalized()
        if not ant.profile.explores_on_exit and random.random() < world.config.trail_rejoin_chance:
            self._orient_along_trail(ant, world, fallback=away)
        elif away.length_sq() > 0.0:
            ant.heading = away

    def update(self, ant: "Ant", world: "World", dt: float) -> None:
        ant.time_since_goal += dt
        food = world.nearest_food(ant.position, world.config.perception_radius)

        if food is not None and food.contains(ant.position):
            food.take(1)
            ant.has_food = True
            world.events.emit("food_picked", ant=ant, food=food)
            ant.set_state(ReturningState(), world)
            return

        seek_target = food.position if food is not None else None
        desired = self._compose_direction(ant, world, seek_target)
        self._deposit_trail(ant, world)
        ant.move(desired, world, dt)


class ReturningState(AntState):
    deposit_layer = PheromoneGrid.FOOD
    sense_layer = PheromoneGrid.HOME

    def on_enter(self, ant: "Ant", world: "World") -> None:
        super().on_enter(ant, world)
        # Po podniesieniu jedzenia celuj wprost w gniazdo — to pewny, kierunkowy
        # start. Ślad HOME przy źródle jedzenia bywa rozmyty (mrówki schodziły się
        # z wielu stron), więc orientacja "na najsilniejszy HOME" myliłaby kurs;
        # właściwy szlak mrówka i tak złapie czujnikami w trakcie powrotu.
        toward = (world.nest.position - ant.position).normalized()
        if toward.length_sq() > 0.0:
            ant.heading = toward

    def update(self, ant: "Ant", world: "World", dt: float) -> None:
        ant.time_since_goal += dt
        nest = world.nest

        if nest.contains(ant.position):
            nest.store_food(1)
            ant.has_food = False
            world.events.emit("food_delivered", ant=ant)
            ant.set_state(SearchingState(), world)
            return

        sight_range = world.config.perception_radius + nest.radius
        within_sight = ant.position.distance_to(nest.position) < sight_range
        seek_target = nest.position if within_sight else None
        # Integracja drogi: prawdziwe mrówki pamiętają przybliżony kierunek gniazda.
        # Sam feromon nie mówi, w którą stronę szlaku iść, więc bez tej składowej
        # mrówki potrafiły wracać okrężną trasą lub oddalać się od gniazda.
        home_vector = steering.seek(ant.position, nest.position)
        desired = self._compose_direction(ant, world, seek_target, home_vector)
        self._deposit_trail(ant, world)
        ant.move(desired, world, dt)
