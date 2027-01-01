"""Measure the speed of the games alone: random moves, no storage, no interface."""

import time
from random import Random

from aigameforge.games.base import GameConfig
from aigameforge.games.registry import create_game, list_games

GAMES = 1000


def main() -> None:
    """Play 1000 games of each kind and print the timings."""
    print(f"{'game':<15}{'level':<9}{'time [s]':>9}{'moves/game':>12}{'us/move':>9}")
    for spec in list_games():
        for level in ("easy", "hard") if spec.players == 1 else ("easy",):
            game = create_game(spec.id)
            config = GameConfig.model_validate({"difficulty": level})
            moves = 0
            start = time.perf_counter()
            for seed in range(GAMES):
                game.reset(seed, config)
                rng = Random(seed)
                while legal := game.legal_actions():
                    game.observe(game.current_player())
                    game.step(rng.choice(legal))
                    moves += 1
            elapsed = time.perf_counter() - start
            print(
                f"{spec.id:<15}{level:<9}{elapsed:>9.2f}{moves / GAMES:>12.1f}"
                f"{elapsed / moves * 1e6:>9.0f}"
            )


if __name__ == "__main__":
    main()
