# Snake

**Learning goal:** planning a path, avoiding collisions, managing space.

- The snake moves around the board and grows after eating food.
- Hitting a wall, an obstacle or its own body ends the game.
- **Actions:** `up`, `down`, `left`, `right`, without reversing on the spot. A move that causes a collision is legal, because avoiding it is part of the task.
- For agents the game is turn-based: it waits for a decision. For a human a clock runs after the first key, and no key press means going straight.

| Level | Board | Obstacles | Target: food eaten |
|---|---|---|---|
| Easy | 8×8 | 0 | 10 |
| Medium | 10×10 | 0 | 15 |
| Hard | 12×12 | 8 | 20 |

- **Rewards:** food +1, collision −1, ordinary move 0.
- **Score:** amount of food eaten.
- **Outcome:** score divided by the target, at most 1. Reaching the target ends the game with success.
- **Limit:** the game also ends after a number of moves without food equal to twice the number of cells. This prevents endless circling.
- **Obstacles** neither split the board nor create dead ends.

**Rules of Rule-Based Agent:** the shortest path to the food (BFS); when there is none, the move with the most available space.
