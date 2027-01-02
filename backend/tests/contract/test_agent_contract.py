"""Requirements shared by every registered agent in every game."""

import pytest

from aigameforge.agents.base import Agent
from aigameforge.agents.mistakes import MistakeAgent
from aigameforge.agents.registry import LLMAccess, create_agent, list_agents
from aigameforge.core.errors import AppError
from aigameforge.experiments.runner import EpisodeResult, MoveEvent, run_episode
from aigameforge.games.base import Difficulty, GameConfig
from aigameforge.games.registry import create_game, list_games
from aigameforge.llm.base import LLMSettings
from tests.fakes import FirstLegalProvider

AGENTS = [spec.id for spec in list_agents()]
GAMES = [spec.id for spec in list_games()]
PAIRS = [(spec.id, game) for spec in list_agents() for game in (spec.games or GAMES)]
LEVELS: tuple[Difficulty, ...] = ("easy", "hard")


def make(agent_id: str, game_id: str) -> Agent:
    """Return an agent, with a scripted model if it needs one."""
    llm = LLMAccess(FirstLegalProvider(), LLMSettings(model="fake"))
    return create_agent(agent_id, create_game(game_id).spec, llm)


def play(
    agent_id: str, game_id: str, level: Difficulty, seed: int, *, training: bool = False
) -> tuple[EpisodeResult, list[MoveEvent]]:
    """Play one game with fresh agents and return its result and moves."""
    game = create_game(game_id)
    agents = [make(agent_id, game_id) for _ in range(game.spec.players)]
    events: list[MoveEvent] = []
    result = run_episode(
        game,
        agents,
        seed,
        GameConfig(difficulty=level),
        training=training,
        on_move=events.append,
    )
    return result, events


def test_registered_agents() -> None:
    assert AGENTS == ["random", "fixed_rules", "llm", "llm_rules", "score_table", "llm_notes"]


@pytest.mark.parametrize(("agent_id", "game_id"), PAIRS)
@pytest.mark.parametrize("level", LEVELS)
def test_every_agent_finishes_every_game_legally(
    agent_id: str, game_id: str, level: Difficulty
) -> None:
    for seed in range(5):
        episode, events = play(agent_id, game_id, level, seed, training=seed % 2 == 1)
        assert all(event.decision.action in event.legal for event in events)
        assert all(event.decision.reason for event in events)
        assert len(events) == episode.result.moves == len(episode.record.actions)
        assert sum(stats.moves for stats in episode.players) == len(events)


@pytest.mark.parametrize(("agent_id", "game_id"), PAIRS)
def test_same_seed_gives_same_game(agent_id: str, game_id: str) -> None:
    first, _ = play(agent_id, game_id, "easy", 7)
    second, _ = play(agent_id, game_id, "easy", 7)
    assert first.record == second.record


def test_creation_errors() -> None:
    game = create_game("snake").spec
    with pytest.raises(AppError, match="no such agent"):
        create_agent("oracle", game)
    with pytest.raises(AppError, match="needs a model"):
        create_agent("llm", game)
    with pytest.raises(AppError, match="does not know this game"):
        make("llm_rules", "snake")


def average(agent_id: str, game_id: str, level: Difficulty, games: int = 60) -> float:
    """Return the agent's average outcome, against a random opponent if there is one."""
    game = create_game(game_id)
    agent = make(agent_id, game_id)
    total = 0.0
    for seed in range(games):
        seat = seed % game.spec.players
        agents = [make("random", game_id) for _ in range(game.spec.players)]
        agents[seat] = agent
        episode = run_episode(game, agents, seed, GameConfig(difficulty=level))
        total += episode.result.outcomes[seat]
    return total / games


@pytest.mark.parametrize("game_id", GAMES)
def test_rules_clearly_beat_random(game_id: str) -> None:
    assert average("fixed_rules", game_id, "hard") > average("random", game_id, "hard") + 0.3


def test_difficulty_changes_opponent_strength() -> None:
    game = create_game("connect_four")
    scores = []
    for level in ("easy", "medium", "hard"):
        total = 0.0
        for seed in range(100):
            opponent = MistakeAgent(make("fixed_rules", game.spec.id), level)
            episode = run_episode(game, [make("random", game.spec.id), opponent], seed)
            total += episode.result.outcomes[1]
        scores.append(total)
    assert scores[0] < scores[2]
    assert scores == sorted(scores)
