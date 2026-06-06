from antsim.behavior.profiles import EXPLORER, FORAGER
from antsim.behavior.states import SearchingState
from antsim.core.simulation import Simulation
from antsim.core.vector import Vec2
from antsim.core.world import World
from antsim.entities.ant import Ant
from antsim.pheromones.grid import PheromoneGrid
from config.settings import SimulationConfig


def test_profile_constants():
    assert EXPLORER.wander_mult > FORAGER.wander_mult
    assert EXPLORER.pheromone_mult < FORAGER.pheromone_mult
    assert EXPLORER.explores_on_exit and not FORAGER.explores_on_exit


def test_spawn_respects_explorer_ratio_extremes():
    sim0 = Simulation(SimulationConfig(ant_count=40, explorer_ratio=0.0, food_source_count=0), seed=1)
    assert all(a.profile is FORAGER for a in sim0.world.ants)
    sim1 = Simulation(SimulationConfig(ant_count=40, explorer_ratio=1.0, food_source_count=0), seed=1)
    assert all(a.profile is EXPLORER for a in sim1.world.ants)


def test_set_explorer_ratio_exact_count():
    sim = Simulation(SimulationConfig(ant_count=100, explorer_ratio=0.0, food_source_count=0), seed=1)
    sim.set_explorer_ratio(0.1)
    explorers = sum(1 for a in sim.world.ants if a.profile is EXPLORER)
    assert explorers == 10
    assert sim.config.explorer_ratio == 0.1


def test_explorer_ignores_trail_on_exit_but_forager_follows():
    cfg = SimulationConfig(width=400, height=400, food_source_count=0, trail_rejoin_chance=1.0)
    world = World(cfg)
    start = Vec2(world.nest.position.x, world.nest.position.y + 5)  # away = w dół (0, 1)
    # Silny szlak FOOD dokładnie w zasięgu czujnika, na prawo (+x).
    world.pheromones.deposit(PheromoneGrid.FOOD, start.x + cfg.sensor_distance, start.y, 250.0)

    forager = Ant(start, SearchingState(), FORAGER)
    explorer = Ant(start, SearchingState(), EXPLORER)
    forager.state.on_enter(forager, world)
    explorer.state.on_enter(explorer, world)

    assert forager.heading.x > 0.5          # robotnica weszła na szlak (+x)
    assert explorer.heading.x < 0.2         # eksplorator zignorował szlak
    assert explorer.heading.y > 0.9         # ...i ruszył promieniście (w dół)
