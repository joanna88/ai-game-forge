"""Learning through short lessons written by a language model.

The lessons are text added to later questions. The weights of the model never change.
"""

from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import AfterValidator, Field

from aigameforge.core.cancel import CancelToken
from aigameforge.core.seeds import derive_seed
from aigameforge.games.base import Action, GameSpec
from aigameforge.learning.base import BaseStrategy
from aigameforge.llm.base import LLMProvider, LLMRequest, LLMSettings, LLMTimeoutError
from aigameforge.llm.parsing import clean, last_object_with, visible_part
from aigameforge.llm.patience import ask_patiently

MAX_LESSONS = 8
MAX_LESSON = 160
_ATTEMPTS = 2
_MIN_TOKENS = 500
_MIN_SECONDS = 60.0
LISTED_GAMES = 10
_LISTED_MOVES = 15
_SHOWN_POSITIONS = 2


def _one_line(lesson: str) -> str:
    """Refuse a lesson that could imitate other parts of a question, e.g. an imported one.

    Args:
        lesson: One sentence of advice.

    Returns:
        The unchanged lesson.

    Raises:
        ValueError: When the lesson has more lines, control characters or extra spaces.
    """
    if lesson != clean(lesson, MAX_LESSON):
        raise ValueError("a lesson must be one line of plain text")
    return lesson


type Lesson = Annotated[str, Field(min_length=1, max_length=MAX_LESSON), AfterValidator(_one_line)]


class ReflectiveStrategy(BaseStrategy):
    """A short list of lessons.

    Attributes:
        kind: Always `reflective`.
        lessons: Short sentences added to every question.
    """

    kind: Literal["reflective"] = "reflective"
    lessons: tuple[Lesson, ...] = Field(default=(), max_length=MAX_LESSONS)


@dataclass(frozen=True, slots=True)
class PlayedMove:
    """A decision with the position it was made in and the reward it brought.

    Attributes:
        position: The board as text, before the move.
        action: The move.
        reward: Reward brought by the move.
    """

    position: str
    action: Action
    reward: float


@dataclass(frozen=True, slots=True)
class PlayedGame:
    """A finished training game seen by one player.

    Attributes:
        outcome: Outcome of the player from 0 to 1.
        ending: Why the game ended.
        moves: Moves of the player who learns.
    """

    outcome: float
    ending: str
    moves: tuple[PlayedMove, ...]


@dataclass(frozen=True, slots=True)
class Reflection:
    """Result of asking for lessons; `lessons` is `None` when no usable answer came.

    Attributes:
        lessons: The new list, or `None` when no usable answer came.
        error: Why there are no lessons; empty when there are.
        prompt_tokens: Tokens in the question.
        completion_tokens: Tokens in the answer.
    """

    lessons: tuple[str, ...] | None
    error: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0


def reflect(
    provider: LLMProvider,
    settings: LLMSettings,
    game: GameSpec,
    current: tuple[str, ...],
    games: list[PlayedGame],
    seed: int,
    cancel: CancelToken,
) -> Reflection:
    """Ask the model for a new list of lessons drawn from finished games.

    The answer is only a proposal. A learning experiment checks the lessons on other boards
    before they are used.

    Args:
        provider: Access to the model.
        settings: The model and its parameters.
        game: The game the lessons are about.
        current: Lessons used so far.
        games: Finished training games, the latest last.
        seed: Randomness of the answer.
        cancel: Cancellation signal.

    Returns:
        New lessons, or the reason why there are none.

    Raises:
        LLMUnavailableError: When the model does not work.
        RunCancelledError: When the operation was cancelled.
    """
    prompt = _prompt(current, games)
    prompt_tokens = completion_tokens = 0
    error = ""
    for attempt in range(_ATTEMPTS):
        question = LLMRequest(
            model=settings.model,
            system=f"You coach a player of {game.name}. Rules: {game.rules}",
            prompt=prompt,
            temperature=settings.temperature,
            max_tokens=max(settings.max_tokens, _MIN_TOKENS),
            timeout_seconds=max(settings.timeout_seconds, _MIN_SECONDS),
            seed=derive_seed(seed, "reflection", attempt),
            json_schema={
                "type": "object",
                "properties": {
                    "lessons": {
                        "type": "array",
                        "items": {"type": "string"},
                        "maxItems": MAX_LESSONS,
                    }
                },
                "required": ["lessons"],
            },
        )
        try:
            response = ask_patiently(provider, question, cancel)
        except LLMTimeoutError:
            error = "timeout"
            continue
        prompt_tokens += response.prompt_tokens or 0
        completion_tokens += response.completion_tokens or 0
        lessons = parse_lessons(response.text)
        if lessons:
            return Reflection(lessons, "", prompt_tokens, completion_tokens)
        error = "invalid_format"
    return Reflection(None, error, prompt_tokens, completion_tokens)


def parse_lessons(text: str) -> tuple[str, ...]:
    """Read lessons from an untrusted response.

    Every lesson becomes one line of limited length, so it cannot imitate other parts
    of a question. Repeated and empty lessons are dropped.

    Args:
        text: Response of the model.

    Returns:
        Lessons in the given order; empty when there are none.
    """
    answer = last_object_with("lessons", visible_part(text)) or {}
    items = answer.get("lessons")
    if not isinstance(items, list):
        return ()
    lessons: dict[str, str] = {}
    for item in items:
        if isinstance(item, str) and (lesson := clean(item, MAX_LESSON)):
            lessons.setdefault(lesson.lower(), lesson)
    return tuple(lessons.values())[:MAX_LESSONS]


def _prompt(current: tuple[str, ...], games: list[PlayedGame]) -> str:
    """Describe the games using game data only.

    Args:
        current: Lessons used so far.
        games: Training games to learn from.

    Returns:
        The question for the model.
    """
    listed = list(enumerate(games[-LISTED_GAMES:], 1))
    parts = ["Results of the player's latest games (outcome 0 is worst, 1 is best):"]
    for number, game in listed:
        actions = [move.action for move in game.moves[-_LISTED_MOVES:]]
        dots = "..., " if len(game.moves) > len(actions) else ""
        parts.append(
            f"Game {number}: outcome {game.outcome:.2f}, ended by {game.ending}, "
            f"{len(game.moves)} moves: {dots}{', '.join(actions)}"
        )
    for number, game in sorted(listed, key=lambda item: item[1].outcome)[:_SHOWN_POSITIONS]:
        last = game.moves[-1]
        parts.append(
            f"Game {number}, position before the player's last move:\n{last.position}\n"
            f"The player chose {last.action} and got reward {last.reward:+g}."
        )
    if current:
        parts.append("Current lessons:\n" + "\n".join(f"- {lesson}" for lesson in current))
    parts.append(
        f"Write a complete new list of 1 to {MAX_LESSONS} lessons that will help the player choose "
        "better moves on other boards. Keep current lessons that are correct. Each lesson is one "
        "short general sentence, without details of a particular game.\n"
        'Reply with one JSON object only: {"lessons": ["...", "..."]}'
    )
    return "\n\n".join(parts)
