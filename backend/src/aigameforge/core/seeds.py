"""Deriving independent seeds from a single one."""

import hashlib


def derive_seed(seed: int, *labels: object) -> int:
    """Return a seed that depends on the given seed and labels.

    This gives the game and each agent separate yet repeatable randomness.
    The result is the same on every computer.

    Args:
        seed: Base seed.
        labels: Labels that tell uses apart, e.g. `"agent", 0`.

    Returns:
        A non-negative number that fits an SQLite INTEGER column.
    """
    text = "/".join(map(str, (seed, *labels)))
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:8]) >> 1
