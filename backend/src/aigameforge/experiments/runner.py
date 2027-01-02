"""Running one game from start to finish."""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from aigameforge.agents.base import Agent, Decision, EpisodeContext, ForfeitError
from aigameforge.core.cancel import CancelToken
from aigameforge.core.seeds import derive_seed
from aigameforge.games.base import (
    Action,
    GameConfig,
    GameEnvironment,
    GameRecord,
    GameResult,
    Observation,
)


@dataclass(frozen=True, slots=True)
class MoveEvent:
    """Full description of a move, for viewers, storage and the Agent Inspector.

    Attributes:
        number: Number of the move in the game.
        player: Number of the player who made the move.
        observation: What the player saw before the move.
        legal: Moves that were allowed.
        decision: The agent's decision with its reason.
        rewards: Rewards of all players for the move.
        latency_ms: Time of the decision in milliseconds.
    """

    number: int
    player: int
    observation: Observation
    legal: tuple[Action, ...]
    decision: Decision
    rewards: tuple[float, ...]
    latency_ms: float


@dataclass(slots=True)
class PlayerStats:
    """Summary of one player's game. Tokens are `None` when nobody reported them.

    Attributes:
        moves: Number of moves of this player.
        reward: Sum of the rewards.
        invalid_attempts: Number of rejected answers.
        fallback_moves: Number of moves drawn at random after failed answers.
        prompt_tokens: Tokens in questions, or `None` when unknown.
        completion_tokens: Tokens in answers, or `None` when unknown.
        decision_ms: Total time of the decisions in the game, in milliseconds.
    """

    moves: int = 0
    reward: float = 0.0
    invalid_attempts: int = 0
    fallback_moves: int = 0
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    decision_ms: float = 0.0


@dataclass(frozen=True, slots=True)
class EpisodeResult:
    """Result of a game, the data needed to replay it and player statistics.

    Attributes:
        record: Everything needed to replay the game.
        result: How the game ended for each player.
        players: Statistics of every player.
        duration_ms: Time of the game in milliseconds, without waiting for a viewer.
    """

    record: GameRecord
    result: GameResult
    players: tuple[PlayerStats, ...]
    duration_ms: float


def run_episode(
    game: GameEnvironment,
    agents: Sequence[Agent],
    seed: int,
    config: GameConfig | None = None,
    *,
    training: bool = False,
    cancel: CancelToken | None = None,
    on_start: Callable[[], None] | None = None,
    on_move: Callable[[MoveEvent], None] | None = None,
) -> EpisodeResult:
    """Play one game.

    In each turn the agent gets an observation, chooses a move, and every player gets a reward.
    All games in the application are played by this function.

    Args:
        game: The game; it will be reset.
        agents: Agents in player order, each a separate object.
        seed: Seed of the game. The game and agents derive separate randomness from it.
        config: Game settings.
        training: Whether agents may learn.
        cancel: Cancellation signal, checked before every move.
        on_start: Function called once the board is ready.
        on_move: Function called after every move.

    Returns:
        The game result. An agent that forfeits loses.

    Raises:
        ValueError: When the number of agents does not match the game.
        IllegalActionError: When an agent returned an illegal move, i.e. has a bug.
        RunCancelledError: When the game was cancelled.
        LLMUnavailableError: When the model stopped working.
    """
    if len(agents) != game.spec.players or len({id(agent) for agent in agents}) != len(agents):
        raise ValueError("Every player needs an agent of its own")
    cancel = cancel or CancelToken()
    started = time.perf_counter()
    game.reset(derive_seed(seed, "game"), config)
    for player, agent in enumerate(agents):
        agent_seed = derive_seed(seed, "agent", player)
        agent.start_episode(EpisodeContext(game.spec, player, agent_seed, training, cancel))

    if on_start:
        on_start()
    waited = 0.0  # time spent in `on_move`, e.g. on slowing a game down for a viewer
    stats = tuple(PlayerStats() for _ in agents)
    result = None
    number = 0
    while result is None:
        cancel.raise_if_cancelled()
        player = game.current_player()
        legal = game.legal_actions()
        observation = game.observe(player)
        asked = time.perf_counter()
        try:
            decision = agents[player].decide(observation, legal)
        except ForfeitError as forfeit:
            stats[player].invalid_attempts += len(forfeit.errors)
            outcomes = tuple(float(other != player) for other in range(len(agents)))
            result = GameResult(outcomes, outcomes, "forfeit", number)
            break
        latency_ms = (time.perf_counter() - asked) * 1000
        rewards = game.step(decision.action).rewards
        number += 1
        _count(stats[player], decision, latency_ms)
        for agent, stat, reward in zip(agents, stats, rewards, strict=True):
            stat.reward += reward
            agent.feedback(reward)
        if on_move:
            called = time.perf_counter()
            on_move(MoveEvent(number, player, observation, legal, decision, rewards, latency_ms))
            waited += time.perf_counter() - called
        result = game.result()

    for agent in agents:
        agent.end_episode(result)
    duration_ms = (time.perf_counter() - started - waited) * 1000
    return EpisodeResult(game.record(), result, stats, duration_ms)


def _count(stats: PlayerStats, decision: Decision, latency_ms: float) -> None:
    """Add a decision to the player's statistics.

    Args:
        stats: Statistics to update.
        decision: The decision made by the player.
        latency_ms: Time of the decision in milliseconds.
    """
    stats.moves += 1
    stats.decision_ms += latency_ms
    stats.invalid_attempts += len(decision.errors)
    stats.fallback_moves += decision.fallback
    if decision.prompt_tokens is not None:
        stats.prompt_tokens = (stats.prompt_tokens or 0) + decision.prompt_tokens
    if decision.completion_tokens is not None:
        stats.completion_tokens = (stats.completion_tokens or 0) + decision.completion_tokens
