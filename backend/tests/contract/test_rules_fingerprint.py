"""Detect rule changes that would break stored replays."""

import hashlib
import json
from random import Random

import pytest

from aigameforge.games.base import Difficulty, GameConfig
from aigameforge.games.registry import create_game

LEVELS: tuple[Difficulty, ...] = ("easy", "medium", "hard")
# If this fails after an intended rule change: raise the game's `rules_version`
# and enter the new fingerprint together with the new version.
FINGERPRINTS = {
    "tic_tac_toe": ("1", "c951d92a64fbde60"),
    "connect_four": ("1", "78f44c75c1a3d7e9"),
    "snake": ("1", "b23edb58f0ecce8c"),
    "treasure_hunt": ("1", "fc2e7ba20004280d"),
    "asteroid_run": ("1", "e11d8951af18d00e"),
}


def fingerprint(game_id: str) -> str:
    """Return a digest of 60 random games."""
    digest = hashlib.sha256()
    game = create_game(game_id)
    for level in LEVELS:
        for seed in range(20):
            game.reset(seed, GameConfig(difficulty=level))
            rng = Random(seed)
            while legal := game.legal_actions():
                step = game.step(rng.choice(legal))
                digest.update(json.dumps([game.render_state(), step.rewards]).encode())
            digest.update(repr(game.result()).encode())
    return digest.hexdigest()[:16]


@pytest.mark.parametrize("game_id", FINGERPRINTS)
def test_rules_change_requires_new_version(game_id: str) -> None:
    version = create_game(game_id).spec.rules_version
    assert (version, fingerprint(game_id)) == FINGERPRINTS[game_id]
