"""Reading JSON from model responses. Every response is treated as untrusted."""

import json
import re

MAX_RESPONSE = 8000


def clean(text: str, limit: int) -> str:
    """Remove control characters and extra whitespace, then shorten the text.

    Args:
        text: Any text, e.g. from a model.
        limit: Largest number of characters.

    Returns:
        One line of at most `limit` characters.
    """
    printable = "".join(char if char.isprintable() else " " for char in text)
    short = " ".join(printable.split())
    return short if len(short) <= limit else short[: limit - 1] + "…"


def visible_part(text: str) -> str:
    """Shorten the response and drop its `<think>` block, even an unclosed one.

    Args:
        text: Response of the model.

    Returns:
        The part meant for the reader; it may be empty.
    """
    return re.sub(r"<think>.*?(</think>|\Z)", "", text[:MAX_RESPONSE], flags=re.DOTALL).strip()


def last_object_with(key: str, text: str) -> dict[str, object] | None:
    """Return the last JSON object that has the given field, i.e. the final answer.

    Args:
        key: Name of the required field.
        text: Response of the model.

    Returns:
        The object, or `None` when there is none.
    """
    decoder = json.JSONDecoder()
    found = None
    position = text.find("{")
    while position != -1:
        following = position + 1
        try:
            value, following = decoder.raw_decode(text, position)
        except (ValueError, RecursionError):
            pass
        else:
            if key in value:
                found = value
        position = text.find("{", following)
    return found
