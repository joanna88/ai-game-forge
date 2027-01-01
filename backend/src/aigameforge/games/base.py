"""Common game interface.

Agents see only an `Observation` and answer with one of the legal moves. The game checks every
move, so neither an agent nor a language model can break the rules.
"""

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from random import Random
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field

from aigameforge.core.errors import AppError

type Action = str
type Difficulty = Literal["easy", "medium", "hard"]
type RenderState = dict[str, object]


class IllegalActionError(AppError):
    """A move that is not on the legal list. The game state does not change."""

    def __init__(self, action: object) -> None:
        """Store a shortened form of the rejected move.

        Args:
            action: The rejected move.
        """
        super().__init__("illegal_action", f"Illegal move: {str(action)[:40]!r}.", 422)


class GameStateError(AppError):
    """An operation not allowed right now, e.g. a move after the game has ended."""

    def __init__(self, message: str) -> None:
        """Create an error with the given message.

        Args:
            message: What was done at the wrong time.
        """
        super().__init__("invalid_game_state", message, 409)


class GameConfig(BaseModel):
    """Settings of a single game.

    Attributes:
        difficulty: Difficulty level. In two-player games it only affects the
            opponent; in single-player games it changes the board.
        random_opening: Whether a two-player game starts with randomly drawn moves.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    difficulty: Difficulty = "easy"
    random_opening: bool = True


@dataclass(frozen=True, slots=True)
class GameSpec:
    """Fixed description of a game.

    Attributes:
        id: Identifier used in the API and the database.
        name: Display name.
        players: Number of players.
        rules_version: Raised on every rule change, because it protects replays.
        rules: Rules written for the model prompt.
    """

    id: str
    name: str
    players: int
    rules_version: str
    rules: str


@dataclass(frozen=True, slots=True)
class Observation:
    """What a player is allowed to know.

    The same knowledge comes in three forms: for programs, for a language model and for learning
    agents.

    Attributes:
        player: Player number, starting from 0.
        data: Data for computation. A copy, so changing it does not affect the game.
        text: Description for a language model.
        state_key: Simplified description of the situation for learning agents.
    """

    player: int
    data: Mapping[str, object]
    text: str
    state_key: str


@dataclass(frozen=True, slots=True)
class StepResult:
    """Effect of a move: each player's reward and whether the game has ended.

    Attributes:
        rewards: Rewards of all players for the move.
        finished: Whether the move ended the game.
    """

    rewards: tuple[float, ...]
    finished: bool


@dataclass(frozen=True, slots=True)
class GameResult:
    """Result of a finished game.

    Attributes:
        outcomes: Each player's outcome from 0 to 1, comparable in statistics.
        scores: Each player's natural game points.
        reason: Why the game ended, e.g. `win` or `collision`.
        moves: Number of moves made by players, without the random opening.
    """

    outcomes: tuple[float, ...]
    scores: tuple[float, ...]
    reason: str
    moves: int


class GameRecord(BaseModel):
    """Everything needed to replay a game.

    It holds the seed, the settings and the moves. Boards are not stored, because they can be
    computed again.

    Attributes:
        game_id: Identifier of the game.
        rules_version: Version of the rules under which the game was played.
        seed: Source of all randomness in the game.
        config: Settings of the game.
        actions: Moves of all players, in order.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    game_id: str
    rules_version: str
    seed: int = Field(ge=0)
    config: GameConfig
    actions: tuple[Action, ...]


class GameEnvironment(ABC):
    """Base of every game.

    Enforces the order of calls and the legality of moves. A concrete game fills in the methods
    that start with an underscore. All randomness must come from `self._rng`, otherwise replays
    stop being faithful.

    Typical use: call `reset`, then `observe`, `legal_actions` and `step` until `result` is not
    `None`.

    Attributes:
        spec: Fixed description of the game.
    """

    spec: ClassVar[GameSpec]

    _seed: int
    _config: GameConfig
    _rng: Random

    def __init__(self) -> None:
        """Create a game that has to be started with `reset`."""
        self._started = False
        self._actions: list[Action] = []
        self._result: GameResult | None = None

    def reset(self, seed: int, config: GameConfig | None = None) -> None:
        """Start a new game and remove all traces of the previous one.

        Args:
            seed: Non-negative source of randomness. The same seed gives the same game.
            config: Game settings; defaults when omitted.

        Raises:
            ValueError: When the seed is negative (Python treats -1 and 1 the same).
        """
        if seed < 0:
            raise ValueError("The seed cannot be negative")
        self._seed = seed
        self._config = config or GameConfig()
        self._rng = Random(seed)
        self._actions = []
        self._result = None
        self._setup()
        self._started = True

    def current_player(self) -> int:
        """Return the number of the player to move.

        Returns:
            Number from 0.
        """
        return 0

    def legal_actions(self) -> tuple[Action, ...]:
        """Return legal moves in a fixed order; an empty list once the game is over.

        Returns:
            Identifiers of moves.
        """
        self._require_started()
        return () if self._result else self._legal()

    def observe(self, player: int) -> Observation:
        """Return what the given player knows.

        Args:
            player: Number of the player, from 0.

        Returns:
            The same knowledge as data, text and a state key.

        Raises:
            ValueError: When there is no such player.
        """
        self._require_started()
        if not 0 <= player < self.spec.players:
            raise ValueError(f"There is no player {player}")
        return self._observe(player)

    def step(self, action: Action) -> StepResult:
        """Make a move for the current player.

        Args:
            action: Identifier of the move.

        Returns:
            Rewards for the move and whether it ended the game.

        Raises:
            IllegalActionError: When the move is illegal; the game state does not change.
            GameStateError: When the game has not started or is already over.
        """
        self._require_started()
        if self._result:
            raise GameStateError("The game is already over.")
        if action not in self._legal():
            raise IllegalActionError(action)
        self._actions.append(action)
        rewards = self._apply(action)
        return StepResult(rewards, self._result is not None)

    def result(self) -> GameResult | None:
        """Return the result, or `None` while the game is in progress.

        Returns:
            Outcomes, points and the reason of the end.
        """
        self._require_started()
        return self._result

    def render_state(self) -> RenderState:
        """Return the full state for a viewer. It must never be passed to an agent.

        In some games it contains things hidden from the player, e.g. the treasure.

        Returns:
            Board elements that can be stored as JSON.
        """
        self._require_started()
        return {
            "game": self.spec.id,
            "player": self.current_player(),
            "moves": len(self._actions),
            "finished": self._result is not None,
            "last_action": self._actions[-1] if self._actions else None,
            **self._render(),
        }

    def player_view(self, player: int) -> RenderState:
        """Return the state for a person who plays. Hides what that player must not know.

        Args:
            player: Number of the player, from 0.

        Returns:
            Board elements that can be stored as JSON.
        """
        return self.render_state()

    def record(self) -> GameRecord:
        """Return a record of the game so far, for a later replay.

        Returns:
            The seed, the settings and the moves.
        """
        self._require_started()
        return GameRecord(
            game_id=self.spec.id,
            rules_version=self.spec.rules_version,
            seed=self._seed,
            config=self._config,
            actions=tuple(self._actions),
        )

    def _finish(self, outcomes: tuple[float, ...], scores: tuple[float, ...], reason: str) -> None:
        """End the game with the given result.

        Args:
            outcomes: Outcome of each player from 0 to 1.
            scores: Natural game points of each player.
            reason: Why the game ended.
        """
        self._result = GameResult(outcomes, scores, reason, len(self._actions))

    def _require_started(self) -> None:
        """Check that `reset` was called.

        Raises:
            GameStateError: When the game has not been started.
        """
        if not self._started:
            raise GameStateError("The game has not been started.")

    @abstractmethod
    def _setup(self) -> None:
        """Prepare the initial state from `_config` and `_rng`."""

    @abstractmethod
    def _legal(self) -> tuple[Action, ...]:
        """Return the legal moves of a game in progress.

        Returns:
            Identifiers of moves.
        """

    @abstractmethod
    def _apply(self, action: Action) -> tuple[float, ...]:
        """Make a checked move and return rewards; call `_finish` if the game ends.

        Args:
            action: Identifier of the move.

        Returns:
            One reward per player.
        """

    @abstractmethod
    def _observe(self, player: int) -> Observation:
        """Build a player's observation.

        Args:
            player: Number of the player, from 0.

        Returns:
            The same knowledge as data, text and a state key.
        """

    @abstractmethod
    def _render(self) -> RenderState:
        """Return the board elements for a viewer, ready to be stored as JSON.

        Returns:
            Board elements with names used by the web page.
        """
