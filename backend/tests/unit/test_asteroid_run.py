"""Asteroid Run scenarios."""

import pytest

from aigameforge.agents.fixed_rules import FixedRulesAgent
from aigameforge.agents.rules.asteroid_run import describe_moves
from aigameforge.games.asteroid_run import MAX_SHOTS, SIZE, AsteroidRun
from aigameforge.games.base import Difficulty, GameConfig, IllegalActionError

LEVELS: tuple[Difficulty, ...] = ("easy", "medium", "hard")


@pytest.fixture
def game() -> AsteroidRun:
    """An easy game with an empty course and the ship in column 4."""
    run = AsteroidRun()
    run.reset(0)
    run._asteroids, run._wrecks = set(), set()
    return run


def test_empty_space_leads_to_the_target(game: AsteroidRun) -> None:
    rewards = [game.step("straight").rewards[0] for _ in range(30)]
    result = game.result()
    assert rewards == [0.0] * 29 + [1.0]
    assert result is not None
    assert (result.reason, result.outcomes, result.scores) == ("target", (1.0,), (30.0,))


@pytest.mark.parametrize("kind", ["_asteroids", "_wrecks"])
def test_collision_does_not_count_the_row(game: AsteroidRun, kind: str) -> None:
    getattr(game, kind).add((4, 5))
    for action in ("straight", "straight", "straight"):
        game.step(action)
    assert game.step("right").rewards == (-1.0,)
    result = game.result()
    assert result is not None
    assert (result.reason, result.scores) == ("collision", (3.0,))
    assert result.outcomes == (0.1,)


def test_edges_are_not_legal(game: AsteroidRun) -> None:
    for _ in range(4):
        game.step("left")
    assert game.legal_actions() == ("straight", "right", "shoot")
    with pytest.raises(IllegalActionError):
        game.step("left")


def test_shot_destroys_only_the_nearest_asteroid(game: AsteroidRun) -> None:
    game._asteroids = {(1, 4), (3, 4), (2, 5)}
    game.step("shoot")
    assert game.result() is None
    assert game._asteroids == {(3, 4), (2, 5)}
    assert game.render_state()["hit"] == [SIZE - 2, 4]
    game.step("straight")
    assert game.render_state()["hit"] is None


def test_wreck_stops_the_shot_and_far_asteroids_are_out_of_range(game: AsteroidRun) -> None:
    game._wrecks, game._asteroids = {(2, 4)}, {(3, 4), (SIZE + 1, 3)}
    game.step("shoot")
    assert (2, 4) in game._wrecks
    assert (3, 4) in game._asteroids
    game.step("left")
    game._asteroids.add((2 + SIZE, 3))
    game._asteroids.remove((SIZE + 1, 3))
    game.step("shoot")
    assert (2 + SIZE, 3) in game._asteroids


def test_shots_run_out_and_recharge(game: AsteroidRun) -> None:
    for _ in range(MAX_SHOTS):
        game.step("shoot")
    assert "shoot" not in game.legal_actions()
    for _ in range(3):
        game.step("straight")
    assert game.render_state()["shots"] == 1  # one every 6 rows
    for _ in range(18):
        game.step("straight")
    assert game.render_state()["shots"] == MAX_SHOTS


def test_agent_does_not_see_the_course_beyond_the_board(game: AsteroidRun) -> None:
    game._asteroids = {(SIZE - 1, 0), (SIZE, 1)}
    assert game.observe(0).data["asteroids"] == [[0, 0]]
    assert game.player_view(0)["asteroids"] == [[0, 0]]


def test_state_key_describes_the_lanes(game: AsteroidRun) -> None:
    game._asteroids, game._wrecks = {(1, 3), (4, 4)}, {(2, 5)}
    assert game.observe(0).state_key == "lanes:1a,-,2w|shots:2"


@pytest.mark.parametrize("level", LEVELS)
def test_every_course_can_be_finished(level: Difficulty) -> None:
    """Follow all ways that shoot only at an asteroid directly ahead."""
    for seed in range(200):
        game = AsteroidRun()
        game.reset(seed, GameConfig(difficulty=level))
        blocked = game._asteroids | game._wrecks
        reached = {(game._column, game._shots)}
        for row in range(1, game._level.target + 1):
            following = set()
            for column, shots in reached:
                for target in (column - 1, column, column + 1):
                    if 0 <= target < SIZE and (row, target) not in blocked:
                        following.add((target, shots))
                if shots and (row, column) in game._asteroids:
                    following.add((column, shots - 1))
            gain = row % game._level.recharge == 0
            reached = {(column, min(shots + gain, MAX_SHOTS)) for column, shots in following}
            assert reached, f"seed {seed}, row {row}"


def test_rules_shoot_only_when_they_must(game: AsteroidRun) -> None:
    agent = FixedRulesAgent("asteroid_run")

    def pick() -> tuple[str, str]:
        decision = agent.decide(game.observe(0), game.legal_actions())
        return decision.action, decision.reason

    game._asteroids = {(1, 4)}
    assert pick()[1] == "Safest way through."
    game._asteroids = {(1, column) for column in range(SIZE)}
    assert pick() == ("shoot", "Clearing the way.")
    game._wrecks = {(1, column) for column in range(SIZE)}
    assert pick()[1] == "No safe move."


def test_effects_of_moves_are_described(game: AsteroidRun) -> None:
    def effects() -> list[str]:
        lines = describe_moves(game.observe(0), game.legal_actions())
        return [line.split(": ", 1)[1] for line in lines]

    game._asteroids, game._wrecks = {(4, 4)}, {(1, 3)}
    assert effects() == [
        "column 3, CRASH into the wreck at once",
        "column 4, 3 free rows, then an asteroid",
        "column 5 is free as far as you can see",
        "destroys the asteroid 4 rows ahead",
    ]
    game._asteroids, game._wrecks = {(3, 4)}, {(2, 4)}
    assert effects()[3] == "hits nothing useful"
    game._wrecks = {(1, 4)}
    assert effects()[3] == "column 4, CRASH into the wreck at once"
