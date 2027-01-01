"""Playing the games of an experiment: storage, progress, pause and live view.

Fast and live games use the same code. A live game only waits after each move and
sends events.
"""

import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from aigameforge.agents.base import Agent
from aigameforge.agents.mistakes import MistakeAgent
from aigameforge.agents.registry import create_agent
from aigameforge.core.seeds import derive_seed
from aigameforge.experiments.config import AnyConfig, MatchConfig
from aigameforge.experiments.control import RunControl
from aigameforge.experiments.records import Phase, PlayedEpisode
from aigameforge.experiments.runner import MoveEvent, run_episode
from aigameforge.experiments.store import ExperimentStore
from aigameforge.games.base import GameConfig, RenderState
from aigameforge.games.registry import create_game
from aigameforge.live.bus import Publish

SAMPLE_EVERY = 10
_SAVE_EVERY = 50
_SAVE_SECONDS = 2.0
_PROGRESS_SECONDS = 0.25


@dataclass(frozen=True, slots=True)
class Played:
    """The part of a finished game that is needed after it was stored.

    Attributes:
        outcome: Outcome of the tested agent from 0 to 1.
        moves: Number of moves of the tested agent.
        fallback_moves: Number of moves drawn at random after failed answers.
    """

    outcome: float
    moves: int
    fallback_moves: int


class Arena:
    """Play and store the games of one experiment.

    Every kind of experiment uses it, so fast, live and Playground games follow the same rules.

    Attributes:
        experiment_id: Identifier of the experiment.
        control: Pausing, stopping and the speed of watched games.
        game: The game that is played.
    """

    def __init__(
        self,
        experiment_id: str,
        config: AnyConfig,
        store: ExperimentStore,
        control: RunControl,
        publish: Publish,
    ) -> None:
        """Prepare for playing; no game starts yet.

        Args:
            experiment_id: The experiment the games belong to.
            config: Its settings.
            store: Where games are stored.
            control: Pause, stop and speed.
            publish: Receiver of events.
        """
        self.experiment_id = experiment_id
        self.control = control
        self.game = create_game(config.game_id)
        self._config = config
        self._game_config = GameConfig(difficulty=config.difficulty)
        self._detail = config.stored_detail(config.total_games)
        self._store = store
        self._publish = publish
        self._played = 0
        self._announced = 0.0

    def play(
        self,
        agent: Agent,
        seeds: Sequence[int],
        phase: Phase,
        *,
        strategy_id: str | None = None,
        start: int = 0,
        training: bool = False,
    ) -> list[Played]:
        """Play one game per seed; the agent takes turns at every seat.

        Args:
            agent: The tested agent.
            seeds: One seed per game.
            phase: Part of the experiment the games belong to.
            strategy_id: The strategy used by the agent, if it is stored.
            start: Number of the first game within the phase; decides about seats.
            training: Whether the agent may learn.

        Returns:
            Results of the games, in the order of seeds.

        Raises:
            RunCancelledError: When stopped. Finished games are stored.
            LLMUnavailableError: When the model stopped working.
        """
        results: list[Played] = []
        waiting: list[PlayedEpisode] = []
        saved_at = time.monotonic()
        try:
            for number, seed in enumerate(seeds, start):
                seat = number % self.game.spec.players
                agents = self._seated(agent, seat)
                game = self._play_one(agents, seat, seed, phase, number, training=training)
                waiting.append(game)
                stats = game.episode.players[seat]
                results.append(
                    Played(game.episode.result.outcomes[seat], stats.moves, stats.fallback_moves)
                )
                now = time.monotonic()
                if len(waiting) >= _SAVE_EVERY or now - saved_at >= _SAVE_SECONDS:
                    self._store.add_games(self.experiment_id, strategy_id, phase, waiting)
                    waiting, saved_at = [], now
                self._progress(phase)
        finally:
            if waiting:
                self._store.add_games(self.experiment_id, strategy_id, phase, waiting)
        return results

    def play_match(self, agents: Sequence[Agent], seed: int) -> None:
        """Play a single game with the given agents and store it.

        Args:
            agents: Agents in the order of seats.
            seed: Seed of the game.
        """
        game = self._play_one(agents, 0, seed, "play", 0, training=False)
        self._store.add_games(self.experiment_id, None, "play", [game])

    def reference(self, agent: Agent, seeds: Sequence[int]) -> list[float]:
        """Return outcomes of another agent on the same seeds, without storing the games.

        Args:
            agent: The agent to compare with.
            seeds: One seed per game.

        Returns:
            Outcomes from 0 to 1, in the order of seeds.
        """
        outcomes = []
        for number, seed in enumerate(seeds):
            seat = number % self.game.spec.players
            agents = self._seated(agent, seat)
            episode = run_episode(
                self.game, agents, seed, self._game_config, cancel=self.control.cancel
            )
            outcomes.append(episode.result.outcomes[seat])
        return outcomes

    def _play_one(
        self,
        agents: Sequence[Agent],
        seat: int,
        seed: int,
        phase: Phase,
        number: int,
        *,
        training: bool,
    ) -> PlayedEpisode:
        """Play one game, send its events when it is watched and keep the chosen details.

        Args:
            agents: Agents in the order of seats.
            seat: Seat of the tested agent.
            seed: Seed of the game.
            phase: Part of the experiment.
            number: Number of the game within its phase, from 0.
            training: Whether the agent learns from the game.

        Returns:
            The finished game, ready to be stored.
        """
        self._played += 1
        sequence = self._played
        humans = self._config.human_seats if isinstance(self._config, MatchConfig) else frozenset()
        live = (
            isinstance(self._config, MatchConfig)
            or self._config.live.includes(sequence)
            or self.control.take_watch_request()
        )
        everything = live or self._detail == "full"
        if self._detail == "sampled" and sequence % SAMPLE_EVERY == 0:
            everything = True
        kept: list[MoveEvent] = []

        def on_start() -> None:
            """Announce the start of a watched game."""
            if live:
                # A watched game takes a while, so the counter must not wait for its end.
                self._progress(phase, done=sequence - 1, now=True)
                self._send(
                    "game_started",
                    {"game": sequence, "phase": phase, "seat": seat, "state": self._view(humans)},
                )

        def on_move(event: MoveEvent) -> None:
            """Keep the chosen details of a move, show it to viewers and wait before the next one.

            Args:
                event: The move with the position before it.
            """
            if everything or (self._detail == "sampled" and event.decision.errors):
                kept.append(event)
            if live:
                self._send(
                    "move",
                    {"game": sequence, "state": self._view(humans), **_described(event)},
                )
            self.control.between_moves(slow=live and event.player not in humans)

        episode = run_episode(
            self.game,
            agents,
            seed,
            self._game_config,
            training=training,
            cancel=self.control.cancel,
            on_start=on_start,
            on_move=on_move,
        )
        if live:
            result = episode.result
            self._send(
                "game_finished",
                {
                    "game": sequence,
                    "outcomes": result.outcomes,
                    "scores": result.scores,
                    "ending": result.reason,
                },
            )
        return PlayedEpisode(number, sequence, seat, episode, kept)

    def _view(self, humans: frozenset[int]) -> RenderState:
        """Return the board; a person who plays sees only what they may know.

        Args:
            humans: Seats taken by people.

        Returns:
            Board elements that can be stored as JSON.
        """
        if humans and self.game.result() is None:
            return self.game.player_view(min(humans))
        return self.game.render_state()

    def _progress(self, phase: Phase, *, done: int | None = None, now: bool = False) -> None:
        """Announce progress, but not more often than a viewer can follow unless `now` is set.

        Args:
            phase: Part of the experiment.
            done: Number of finished games. By default counted by the arena.
            now: Whether to announce it even if the previous announcement was a moment ago.
        """
        moment = time.monotonic()
        if now or moment - self._announced >= _PROGRESS_SECONDS:
            self._announced = moment
            self._send(
                "progress",
                {
                    "done": self._played if done is None else done,
                    "total": self._config.total_games,
                    "phase": phase,
                },
            )

    def _send(self, kind: str, data: Mapping[str, object]) -> None:
        """Publish an event with the identifier of the experiment.

        Args:
            kind: Kind of event.
            data: Contents of the event.
        """
        self._publish(kind, {"experiment_id": self.experiment_id, **data})

    def _seated(self, agent: Agent, seat: int) -> list[Agent]:
        """Return players in order: the agent at its seat and opponents at the others.

        Args:
            agent: The tested agent.
            seat: Seat of the tested agent.

        Returns:
            One agent per seat.
        """
        players = range(self.game.spec.players)
        return [agent if player == seat else self._opponent() for player in players]

    def _opponent(self) -> Agent:
        """Create the opponent chosen in the settings.

        Difficulty decides how often a rule-based one makes mistakes.

        Returns:
            A new agent.
        """
        assert not isinstance(self._config, MatchConfig)  # noqa: S101 - for the type checker
        agent = create_agent(self._config.opponent_id, self.game.spec)
        if self._config.opponent_id == "rule_based":
            return MistakeAgent(agent, self._config.difficulty)
        return agent


def phase_seeds(seed: int, seed_set: str, count: int, start: int = 0) -> list[int]:
    """Return seeds of consecutive games from the set `train`, `validation` or `test`.

    Different sets never share a seed in practice: a seed is a 63-bit number computed from the
    name of its set, so a repetition is about as likely as guessing it.

    Thanks to this an agent is never tested on boards it was trained on.

    Args:
        seed: Seed of the experiment.
        seed_set: Name of the set.
        count: Number of seeds.
        start: Number of the first game.

    Returns:
        Seeds in the order of games.
    """
    return [derive_seed(seed, seed_set, number) for number in range(start, start + count)]


def _described(event: MoveEvent) -> dict[str, object]:
    """Return a move with the same fields as a stored decision.

    Args:
        event: The move with the position before it.

    Returns:
        Names of fields with their values.
    """
    decision = event.decision
    return {
        "move": event.number,
        "player": event.player,
        "observation": event.observation.text,
        "state_key": event.observation.state_key,
        "legal": event.legal,
        "action": decision.action,
        "rewards": event.rewards,
        "reason": decision.reason,
        "errors": decision.errors,
        "fallback": decision.fallback,
        "response_excerpt": decision.response_excerpt,
        "latency_ms": event.latency_ms,
        "prompt_tokens": decision.prompt_tokens,
        "completion_tokens": decision.completion_tokens,
    }
