"""Settings of experiments and Playground games."""

from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    model_validator,
)

from aigameforge.core.errors import AppError
from aigameforge.games.base import Difficulty
from aigameforge.llm.base import LLMSettings
from aigameforge.llm.parsing import clean
from aigameforge.metrics.comparison import RECOMMENDED_GAMES

type Detail = Literal["full", "sampled", "summary"]

FULL_DETAIL_GAMES = 100
HUMAN = "human"
# Files exported by earlier versions contain these identifiers.
_OLD_AGENT_IDS = {
    "rule_based": "fixed_rules",
    "learning_value": "score_table",
    "learning_reflective": "llm_notes",
}


def _current_id(value: object) -> object:
    """Replace an old identifier of an agent with the present one.

    Args:
        value: The identifier before it is checked.

    Returns:
        The present identifier, or the value unchanged.
    """
    return _OLD_AGENT_IDS.get(value, value) if isinstance(value, str) else value


type AgentId = Annotated[str, BeforeValidator(_current_id), Field(max_length=50)]
type OpponentId = Annotated[Literal["random", "fixed_rules"], BeforeValidator(_current_id)]


class ModelChoice(BaseModel):
    """A model at a given provider with its parameters.

    Attributes:
        provider: Identifier of the provider, e.g. `ollama`.
        settings: The model and its parameters.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: str = Field(max_length=50)
    settings: LLMSettings


class LiveSettings(BaseModel):
    """Which games of an experiment can be watched live.

    Attributes:
        every: Show every N-th game.
        numbers: Show games with these numbers, counted from 1.
        delay_ms: Pause after each move of a shown game.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    every: int | None = Field(default=None, ge=1)
    numbers: tuple[Annotated[int, Field(ge=1)], ...] = Field(default=(), max_length=1000)
    delay_ms: int = Field(default=500, ge=0, le=10_000)

    def includes(self, number: int) -> bool:
        """Check whether a game was chosen for watching.

        Args:
            number: Number of the game, from 1.

        Returns:
            `True` when the game should be shown live.
        """
        return number in self.numbers or (self.every is not None and number % self.every == 0)


class _Common(BaseModel):
    """Settings shared by all kinds.

    Attributes:
        name: Optional name given by the user.
        game_id: The game.
        difficulty: Board difficulty, or strength of the Fixed Rules opponent.
        seed: Source of all randomness.
        detail: How much to store about decisions; `None` picks it by the number of games.
        live: Games to be watched.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    # Control characters could change what a terminal shows, e.g. after an import.
    name: Annotated[str, AfterValidator(lambda name: clean(name, 100))] = Field(
        default="", max_length=100
    )
    game_id: str = Field(max_length=50)
    difficulty: Difficulty = "easy"
    seed: int = Field(default=0, ge=0, lt=2**63)
    detail: Detail | None = None
    live: LiveSettings = LiveSettings()


class _Tested(_Common):
    """Settings of experiments that test one agent.

    Attributes:
        agent_id: The tested agent.
        model: The model, for agents that need one.
        strategy_id: A stored strategy to start from, for agents that learn.
        opponent_id: The opponent in two-player games.
    """

    agent_id: AgentId
    model: ModelChoice | None = None
    strategy_id: str | None = Field(default=None, max_length=50)
    opponent_id: OpponentId = "random"

    def stored_detail(self, games: int) -> Detail:
        """Return the chosen level of detail, or the default for this number of games.

        Args:
            games: Number of games in the experiment.

        Returns:
            The level chosen by the user, or the one suited to the number of games.
        """
        return self.detail or ("full" if games <= FULL_DETAIL_GAMES else "sampled")


class SeriesConfig(_Tested):
    """Many games of one agent, without learning.

    Attributes:
        kind: Always `series`.
        games: Number of games to play.
    """

    kind: Literal["series"] = "series"
    games: int = Field(default=RECOMMENDED_GAMES, ge=1, le=100_000)

    @property
    def total_games(self) -> int:
        """Number of games to play."""
        return self.games


class LearningConfig(_Tested):
    """A learning experiment.

    Attributes:
        kind: Always `learning`.
        rounds: How many times a new strategy is proposed.
        games_per_round: Training games before each proposal.
        validation_games: Games deciding whether a new strategy is accepted.
        test_games: Games played before and after learning for the final verdict.
    """

    kind: Literal["learning"] = "learning"
    rounds: int = Field(default=3, ge=1, le=100)
    games_per_round: int = Field(default=10, ge=1, le=100_000)
    validation_games: int = Field(default=50, ge=1, le=10_000)
    test_games: int = Field(default=RECOMMENDED_GAMES, ge=1, le=10_000)

    @property
    def total_games(self) -> int:
        """Largest possible number of games; rejected strategies may make it smaller."""
        return (
            2 * self.test_games
            + self.rounds * self.games_per_round
            + (self.rounds + 1) * self.validation_games
        )


class PlayerConfig(BaseModel):
    """One seat in a Playground game: any agent or `human`.

    Attributes:
        agent_id: Identifier of the agent, or `human`.
        model: The model, for agents that need one.
        strategy_id: A stored strategy to start from, for agents that learn.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    agent_id: AgentId
    model: ModelChoice | None = None
    strategy_id: str | None = Field(default=None, max_length=50)


class MatchConfig(_Common):
    """A single Playground game.

    Attributes:
        kind: Always `match`.
        players: Who takes each seat, in the order of seats.
    """

    kind: Literal["match"] = "match"
    players: tuple[PlayerConfig, ...] = Field(min_length=1, max_length=2)

    @property
    def total_games(self) -> int:
        """Always one."""
        return 1

    def stored_detail(self, _games: int) -> Detail:
        """A single game is always stored in full.

        Args:
            _games: Not used; the level of detail does not depend on it here.

        Returns:
            Always `full`.
        """
        return "full"

    @property
    def human_seats(self) -> frozenset[int]:
        """Seats taken by people."""
        return frozenset(i for i, p in enumerate(self.players) if p.agent_id == HUMAN)

    @model_validator(mode="after")
    def _no_live_choice(self) -> "MatchConfig":
        """Every Playground game is live, so choosing games makes no sense.

        Returns:
            The unchanged settings.

        Raises:
            ValueError: When some games were chosen for watching.
        """
        if self.live.every or self.live.numbers:
            raise ValueError("a Playground game is always live")
        return self


type ExperimentConfig = SeriesConfig | LearningConfig
type AnyConfig = SeriesConfig | LearningConfig | MatchConfig

_ADAPTER: TypeAdapter[AnyConfig] = TypeAdapter(
    Annotated[SeriesConfig | LearningConfig | MatchConfig, Field(discriminator="kind")]
)


def load_config(data: object) -> AnyConfig:
    """Read stored or imported settings.

    Args:
        data: Stored or imported data, not checked yet.

    Returns:
        Settings of the right kind.

    Raises:
        AppError: When they are not valid.
    """
    try:
        return _ADAPTER.validate_python(data)
    except ValidationError as error:
        raise AppError("invalid_config", "The experiment settings are not valid.", 422) from error
