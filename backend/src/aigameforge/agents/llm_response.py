"""Reading a move from a model response. The response is treated as untrusted."""

from dataclasses import dataclass

from aigameforge.games.base import Action
from aigameforge.llm.parsing import clean, last_object_with, visible_part

MAX_REASON = 200
MAX_EXCERPT = 300


@dataclass(frozen=True, slots=True)
class ParsedMove:
    """Result of parsing: a valid move or an error code.

    Attributes:
        action: The valid move, or `None` when there is none.
        reason: Justification given by the agent, not a record of its reasoning.
        error: Code of the problem; empty for a valid move.
    """

    action: Action | None
    reason: str = ""
    error: str = ""


def parse_move(text: str, legal: tuple[Action, ...]) -> ParsedMove:
    """Look for one of the legal moves in the response.

    Accepts a JSON object with an `action` field, even surrounded by text, or the
    bare name of a move. Does not guess a move from an ordinary sentence.

    Args:
        text: Model response.
        legal: Allowed moves.

    Returns:
        A move from `legal` or an error code: `empty`, `invalid_format`, `illegal_action`.
    """
    text = visible_part(text)
    if not text:
        return ParsedMove(None, error="empty")
    answer = last_object_with("action", text)
    if answer is None:
        bare = text.strip("\"'`. ").lower()
        if bare in legal:
            return ParsedMove(bare)
        return ParsedMove(None, error="invalid_format")
    action = answer["action"]
    if isinstance(action, bool) or not isinstance(action, str | int):
        return ParsedMove(None, error="invalid_format")
    normalized = str(action).strip().lower()
    if normalized not in legal:
        return ParsedMove(None, error="illegal_action")
    reason = answer.get("reason")
    return ParsedMove(normalized, clean(reason, MAX_REASON) if isinstance(reason, str) else "")
