"""Requirements shared by every registered game."""

import itertools
import json
from random import Random

import pytest

from aigameforge.core.errors import AppError
from aigameforge.games.base import (
    Difficulty,
    GameConfig,
    GameEnvironment,
    GameStateError,
    IllegalActionError,
)
from aigameforge.games.registry import create_game, list_games
from aigameforge.games.replay import replay

GAMES = [spec.id for spec in list_games()]
LEVELS: tuple[Difficulty, ...] = ("easy", "medium", "hard")
VARIANTS = list(itertools.product(GAMES, LEVELS))


def start(game_id: str, seed: int = 0, level: Difficulty = "easy") -> GameEnvironment:
    """Return a started game."""
    game = create_game(game_id)
    game.reset(seed, GameConfig(difficulty=level))
    return game


def play_randomly(game: GameEnvironment, seed: int) -> None:
    """Play randomly until the end."""
    rng = Random(seed)
    while game.result() is None:
        game.step(rng.choice(game.legal_actions()))


def test_all_games_are_registered() -> None:
    assert GAMES == ["tic_tac_toe", "connect_four", "snake", "treasure_hunt", "asteroid_run"]
    with pytest.raises(AppError, match="There is no such game"):
        create_game("chess")


@pytest.mark.parametrize(("game_id", "level"), VARIANTS)
def test_random_games_keep_all_rules(game_id: str, level: Difficulty) -> None:
    for seed in range(50):
        game = start(game_id, seed, level)
        rng = Random(seed)
        moves = 0
        while game.result() is None:
            legal = game.legal_actions()
            assert legal
            assert len(set(legal)) == len(legal)
            assert 0 <= game.current_player() < game.spec.players
            result = game.step(rng.choice(legal))
            moves += 1
            assert len(result.rewards) == game.spec.players
            assert result.finished == (game.result() is not None)
            assert moves <= 5000
        final = game.result()
        assert final is not None
        assert final.moves == moves
        assert len(final.outcomes) == len(final.scores) == game.spec.players
        assert all(0 <= outcome <= 1 for outcome in final.outcomes)
        assert game.legal_actions() == ()


@pytest.mark.parametrize(("game_id", "level"), VARIANTS)
def test_replay_equals_original(game_id: str, level: Difficulty) -> None:
    for seed in range(10):
        game = start(game_id, seed, level)
        rng = Random(seed)
        frames = [json.dumps(game.render_state())]
        while game.result() is None:
            game.step(rng.choice(game.legal_actions()))
            frames.append(json.dumps(game.render_state()))
        stored = type(game.record()).model_validate_json(game.record().model_dump_json())
        assert [json.dumps(state) for state in replay(stored)] == frames


@pytest.mark.parametrize("game_id", GAMES)
def test_reset_clears_everything(game_id: str) -> None:
    used = start(game_id, 1)
    play_randomly(used, 1)
    used.reset(2)
    fresh = start(game_id, 2)
    assert used.render_state() == fresh.render_state()
    assert used.observe(0) == fresh.observe(0)
    assert used.record() == fresh.record()
    assert used.result() is None


@pytest.mark.parametrize("game_id", GAMES)
def test_seeds_give_different_starts(game_id: str) -> None:
    starts = {json.dumps(start(game_id, seed).render_state()) for seed in range(50)}
    assert len(starts) > 10


@pytest.mark.parametrize("game_id", GAMES)
@pytest.mark.parametrize("action", ["", "99", "-1", "UP", " up", "rm -rf /", 0, None])
def test_illegal_action_changes_nothing(game_id: str, action: str) -> None:
    game = start(game_id)
    before = (game.render_state(), game.legal_actions(), game.record())
    with pytest.raises(IllegalActionError):
        game.step(action)
    assert (game.render_state(), game.legal_actions(), game.record()) == before


@pytest.mark.parametrize("game_id", GAMES)
def test_calls_in_wrong_order_are_rejected(game_id: str) -> None:
    game = create_game(game_id)
    for call in (game.legal_actions, game.render_state, game.result, game.record):
        with pytest.raises(GameStateError):
            call()
    with pytest.raises(ValueError, match="seed"):
        game.reset(-1)
    game.reset(0)
    with pytest.raises(ValueError, match="There is no player"):
        game.observe(game.spec.players)
    play_randomly(game, 0)
    with pytest.raises(GameStateError):
        game.step("0")


@pytest.mark.parametrize("game_id", GAMES)
def test_observation_is_a_copy(game_id: str) -> None:
    game = start(game_id)
    before = json.dumps(game.render_state())
    for value in (*game.observe(0).data.values(), *game.render_state().values()):
        if isinstance(value, list):
            for item in value:
                if isinstance(item, list):
                    item.clear()
            value.clear()
    assert json.dumps(game.render_state()) == before


def test_replay_rejects_changed_rules_and_bad_actions() -> None:
    record = start("snake").record()
    with pytest.raises(AppError, match="The rules have changed"):
        list(replay(record.model_copy(update={"rules_version": "0"})))
    with pytest.raises(IllegalActionError):
        list(replay(record.model_copy(update={"actions": ("left",)})))
