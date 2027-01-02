"""Agent backed by a language model."""

import time
from collections import deque
from collections.abc import Callable
from random import Random
from typing import Literal

from aigameforge.agents.base import Agent, Decision, EpisodeContext, ForfeitError
from aigameforge.agents.llm_response import MAX_EXCERPT, parse_move
from aigameforge.core.seeds import derive_seed
from aigameforge.games.base import Action, Observation
from aigameforge.llm.base import (
    LLMProvider,
    LLMRequest,
    LLMResponse,
    LLMSettings,
    LLMTimeoutError,
    LLMUnavailableError,
)
from aigameforge.llm.parsing import clean, visible_part
from aigameforge.llm.patience import ask_patiently

type Effects = Callable[[Observation, tuple[Action, ...]], tuple[str, ...]]

HISTORY = 5
# After so many silent decisions in a row the results would describe random moves.
MAX_SILENT = 5
_FORMAT = (
    'Reply with one JSON object only: {"action": "<one legal action>", '
    '"reason": "<one short sentence>"}'
)
_CORRECTIONS = {
    "empty": "Your previous reply was empty.",
    "invalid_format": "Your previous reply was not the requested JSON object.",
    "illegal_action": "Your previous action was not legal.",
}


class LLMAgent(Agent):
    """Ask the model for a move, check the answer and ask again after an error.

    The model only proposes a move. The answer has to match one of the legal moves, otherwise it
    is rejected.
    """

    def __init__(
        self,
        provider: LLMProvider,
        settings: LLMSettings,
        *,
        max_retries: int = 2,
        on_failure: Literal["random", "forfeit"] = "random",
        lessons: tuple[str, ...] = (),
        effects: Effects | None = None,
        patient: bool = True,
    ) -> None:
        """Configure the agent.

        Args:
            provider: Access to the model.
            settings: The model and its parameters. The timeout covers the whole
                decision, including retries.
            max_retries: Number of retries after an invalid answer.
            on_failure: What to do when every attempt fails: play a random move
                marked as a fallback, or forfeit the game.
            lessons: Short advice from earlier games, added to every question.
            effects: Rules that say what every move leads to, added to every question.
            patient: Whether to wait for a server that has disappeared for a moment.
        """
        self._patient = patient
        self._silent = 0  # decisions in a row without any answer, also from earlier games
        self._lessons = lessons
        self._effects = effects
        self._provider = provider
        self._settings = settings
        self._attempts = max_retries + 1
        self._on_failure = on_failure

    def start_episode(self, context: EpisodeContext) -> None:
        """Forget the previous game.

        Args:
            context: Description of the game, the player's number, the seed and the cancellation
                signal.
        """
        self._context = context
        self._rng = Random(derive_seed(context.seed, "fallback"))
        self._requests = 0
        self._history: deque[tuple[Action, float]] = deque(maxlen=HISTORY)

    def decide(self, observation: Observation, legal: tuple[Action, ...]) -> Decision:
        """Return the model's move, or a fallback move after failed attempts.

        Args:
            observation: What the player knows about the position.
            legal: Moves allowed now.

        Returns:
            The move with the codes of failed attempts and the number of tokens.

        Raises:
            ForfeitError: When all attempts failed and forfeiting was chosen.
            LLMUnavailableError: When the model does not work. The game stops, because
                random moves would pass for the model's result.
            RunCancelledError: When the game was cancelled.
        """
        deadline = time.monotonic() + self._settings.timeout_seconds
        errors: list[str] = []
        prompt_tokens: int | None = None
        completion_tokens: int | None = None
        excerpt = ""
        while len(errors) < self._attempts:
            self._context.cancel.raise_if_cancelled()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                errors.append("timeout")
                break
            request = self._request(observation, legal, errors[-1] if errors else "", remaining)
            try:
                response = self._ask(request)
            except LLMTimeoutError:
                errors.append("timeout")
                self._count_silence()
                break
            self._silent = 0
            prompt_tokens = _add(prompt_tokens, response.prompt_tokens)
            completion_tokens = _add(completion_tokens, response.completion_tokens)
            excerpt = clean(visible_part(response.text), MAX_EXCERPT)
            move = parse_move(response.text, legal)
            if move.action is not None:
                self._history.append((move.action, 0.0))
                return Decision(
                    action=move.action,
                    reason=move.reason,
                    errors=tuple(errors),
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    response_excerpt=excerpt,
                )
            errors.append(move.error)
        if self._on_failure == "forfeit":
            raise ForfeitError(tuple(errors))
        action = self._rng.choice(legal)
        self._history.append((action, 0.0))
        return Decision(
            action=action,
            reason="Fallback move: the model gave no valid move.",
            errors=tuple(errors),
            fallback=True,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            response_excerpt=excerpt,
        )

    def _ask(self, request: LLMRequest) -> LLMResponse:
        """Send a question, waiting for a busy provider when the agent is patient.

        Args:
            request: The question with its limits.

        Returns:
            The answer of the model.
        """
        if self._patient:
            return ask_patiently(self._provider, request, self._context.cancel)
        return self._provider.generate(request, self._context.cancel)

    def _count_silence(self) -> None:
        """Give up on a model that has stopped answering.

        Raises:
            LLMUnavailableError: After too many decisions in a row without an answer.
        """
        self._silent += 1
        if self._silent >= MAX_SILENT:
            raise LLMUnavailableError(
                f"The model did not answer in time {self._silent} times in a row. "
                "Choose a smaller model or a longer time limit."
            )

    def feedback(self, reward: float) -> None:
        """Add the reward to the latest move so that the model can see it.

        Args:
            reward: Reward received by this agent.
        """
        if self._history:
            action, total = self._history[-1]
            self._history[-1] = (action, total + reward)

    def _request(
        self, observation: Observation, legal: tuple[Action, ...], error: str, timeout: float
    ) -> LLMRequest:
        """Build the question from game data. Lessons are the only earlier words of the model.

        Args:
            observation: What the player knows about the position.
            legal: Moves allowed now.
            error: Code of the previous failed attempt, or an empty text.
            timeout: Seconds left for the answer.

        Returns:
            A question that contains the rules, the position and the legal moves.
        """
        self._requests += 1
        parts = [observation.text]
        if self._effects:
            effects = "\n".join(f"- {line}" for line in self._effects(observation, legal))
            parts.append(f"What each action leads to:\n{effects}")
        if self._lessons:
            advice = "\n".join(f"- {lesson}" for lesson in self._lessons)
            parts.append(f"Notes from earlier games. They may be wrong; the rules win:\n{advice}")
        if self._history:
            moves = "; ".join(f"{action} (reward {total:+g})" for action, total in self._history)
            parts.append(f"Your recent moves, oldest first: {moves}")
        parts.append(f"Legal actions: {', '.join(legal)}")
        if error:
            parts.append(f"{_CORRECTIONS[error]} Choose one of the legal actions.")
        parts.append(_FORMAT)
        return LLMRequest(
            model=self._settings.model,
            system=f"You are playing {self._context.game.name}. {self._context.game.rules}",
            prompt="\n\n".join(parts),
            temperature=self._settings.temperature,
            max_tokens=self._settings.max_tokens,
            timeout_seconds=timeout,
            seed=derive_seed(self._context.seed, "llm", self._requests),
            json_schema={
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": list(legal)},
                    "reason": {"type": "string"},
                },
                "required": ["action", "reason"],
            },
        )


def _add(total: int | None, value: int | None) -> int | None:
    """Add up tokens, keeping `None` when no number is known.

    Args:
        total: The sum so far, or `None`.
        value: The number to add, or `None`.

    Returns:
        The sum, or `None` when both numbers are unknown.
    """
    return total if value is None else (total or 0) + value
