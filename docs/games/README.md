# Games

All games use the common interface described in [ARCHITECTURE.md](../../ARCHITECTURE.md#game). The rules are implemented in `backend/src/aigameforge/games/`. The graphics are in `frontend/src/games/`.

| Game | Players | Randomness from the seed | Hidden information |
|---|---|---|---|
| [Tic Tac Toe](tic-tac-toe.md) | 2 | First moves | No |
| [Connect Four](connect-four.md) | 2 | First moves | No |
| [Snake](snake.md) | 1 | Positions of food and obstacles | No |
| [Treasure Hunt](treasure-hunt.md) | 1 | The whole map | Yes |
| [Asteroid Run](asteroid-run.md) | 1 | The whole course | Yes, rows beyond the board |

## Three kinds of numbers

- **Reward (`reward`)**: feedback after each move, used for learning.
- **Score (`score`)**: natural game points. Not compared between different games.
- **Outcome (`outcome`)**: a number from 0 to 1, used in statistics and comparisons.

## Difficulty levels

In two-player games the level sets how often the opponent plays a random move instead of its own: easy 50%, medium 20%, hard 0%. This does not apply to a human. In games for one player the board changes.

## Changing the rules

Every game has a rules version (`rules_version`). It must be raised after a rule change, because older replays would no longer be true. The test `test_rules_fingerprint.py` guards this.

## State key

A learning agent gets a simplified description of the situation, which lets it recognise similar boards:

| Game | What the key contains |
|---|---|
| Tic Tac Toe | The whole board from the player's point of view |
| Connect Four | Winning columns, columns to block, owner of the top disc in each column |
| Snake | Direction to the food and dangerous cells next to the head |
| Treasure Hunt | Direction to the nearest known goal, blocked neighbours, least visited neighbours |
| Asteroid Run | What comes first in the ship's column and the two next to it, and whether there are shots |

Such a key itself hints at what matters. Keep this in mind when comparing a learning agent with an LLM, which gets an ordinary description of the board.
