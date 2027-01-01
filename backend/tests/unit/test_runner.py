"""Tests of running a single game."""

import pytest

from aigameforge.agents.base import Agent, Decision
from aigameforge.agents.llm_agent import LLMAgent
from aigameforge.agents.random_agent import RandomAgent
from aigameforge.core.cancel import CancelToken, RunCancelledError
from aigameforge.core.seeds import derive_seed
from aigameforge.experiments.runner import run_episode
from aigameforge.games.base import Action, GameConfig, GameResult, IllegalActionError, Observation
from aigameforge.games.registry import create_game
from aigameforge.games.replay import replay
from aigameforge.llm.base import LLMSettings
from tests.fakes import FirstLegalProvider, ScriptedProvider

NO_OPENING = GameConfig(random_opening=False)


class ListAgent(Agent):
    """Play the given moves and remember what the runner reported."""

    def __init__(self, moves: str) -> None:
        """Store the moves."""
        self._moves = list(moves)
        self.rewards: list[float] = []
        self.results: list[GameResult] = []

    def decide(self, observation: Observation, legal: tuple[Action, ...]) -> Decision:
        """Return the next move."""
        return Decision(self._moves.pop(0))

    def feedback(self, reward: float) -> None:
        """Remember the reward."""
        self.rewards.append(reward)

    def end_episode(self, result: GameResult) -> None:
        """Remember the result."""
        self.results.append(result)


def test_both_players_learn_the_result() -> None:
    winner, loser = ListAgent("012"), ListAgent("34")
    episode = run_episode(create_game("tic_tac_toe"), [winner, loser], 1, NO_OPENING)
    assert episode.result.outcomes == (1.0, 0.0)
    assert winner.rewards == [0, 0, 0, 0, 1]
    assert loser.rewards == [0, 0, 0, 0, -1]
    assert winner.results == loser.results == [episode.result]
    assert [stats.reward for stats in episode.players] == [1, -1]
    assert list(replay(episode.record))[-1]["finished"]


def test_illegal_move_of_a_faulty_agent_is_not_hidden() -> None:
    with pytest.raises(IllegalActionError):
        run_episode(create_game("tic_tac_toe"), [ListAgent("0"), ListAgent("0")], 1, NO_OPENING)


def test_wrong_number_or_shared_agents_are_rejected() -> None:
    game = create_game("tic_tac_toe")
    shared = RandomAgent()
    for agents in ([shared], [shared, shared]):
        with pytest.raises(ValueError, match="agent of its own"):
            run_episode(game, agents, 1)


def test_cancellation_between_moves() -> None:
    cancel = CancelToken()
    agent = ListAgent("012")
    with pytest.raises(RunCancelledError):
        run_episode(
            create_game("tic_tac_toe"),
            [agent, ListAgent("34")],
            1,
            NO_OPENING,
            cancel=cancel,
            on_move=lambda event: cancel.cancel() if event.number == 2 else None,
        )
    assert agent.rewards == [0, 0]
    assert agent.results == []


def test_forfeit_loses_to_the_opponent() -> None:
    settings = LLMSettings(model="fake")
    llm = LLMAgent(ScriptedProvider("?"), settings, max_retries=0, on_failure="forfeit")
    episode = run_episode(create_game("tic_tac_toe"), [ListAgent("0"), llm], 1, NO_OPENING)
    assert (episode.result.reason, episode.result.outcomes) == ("forfeit", (1.0, 0.0))
    assert episode.players[1].invalid_attempts == 1
    assert episode.record.actions == ("0",)


def test_statistics_include_model_usage() -> None:
    llm = LLMAgent(FirstLegalProvider(), LLMSettings(model="fake"))
    episode = run_episode(create_game("connect_four"), [llm, RandomAgent()], 3)
    model, rival = episode.players
    assert (model.prompt_tokens, model.completion_tokens) == (10 * model.moves, 5 * model.moves)
    assert rival.prompt_tokens is None
    assert model.fallback_moves == model.invalid_attempts == 0


def test_derived_seeds_are_stable_and_separate() -> None:
    assert derive_seed(1, "game") == derive_seed(1, "game")
    assert len({derive_seed(s, label) for s in range(100) for label in ("game", "agent")}) == 200
    assert 0 <= derive_seed(1, "agent", 0) < 2**63
