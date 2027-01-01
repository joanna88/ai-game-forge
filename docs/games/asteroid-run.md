# Asteroid Run

**Learning goal:** looking ahead, choosing between dodging and shooting, saving a limited resource.

- A spaceship flies at the bottom of an 8×8 field. After every action everything else comes down one row.
- **Asteroids** can be destroyed. **Wrecks** cannot, and they stop a shot.
- **Actions:** `left`, `straight`, `right`, `shoot`. Moving off the board and shooting without shots are not legal. A move that causes a collision is legal, because avoiding it is part of the task.
- `shoot` destroys the nearest visible asteroid in the ship's column. The ship keeps its column in that move.
- The ship starts with 3 shots, which is also the maximum. A new one comes after a fixed number of rows.
- For agents the game is turn-based: it waits for a decision. For a human a clock runs after the first key, and no key press means flying straight.

| Level | Target: rows | Obstacles | Of them wrecks | Barriers across the whole field | A new shot every |
|---|---|---|---|---|---|
| Easy | 30 | 20% | 30% | Rare | 6 rows |
| Medium | 45 | 30% | 40% | Sometimes | 8 rows |
| Hard | 60 | 40% | 50% | Often | 10 rows |

- **Rewards:** reaching the target +1, collision −1, ordinary move 0.
- **Score:** rows passed.
- **Outcome:** rows passed divided by the target. Destroyed asteroids give no points, so that shooting is a tool and not a goal.
- **Every course can be finished.** The generator hides a way through it.
- **Hidden information:** only the rows on the board are visible, also to a viewer.

**Rules of Rule-Based Agent:** it checks all plans for the visible rows, picks one that survives longest and saves shots. In 200 games of each level its average outcome was 1.00 (easy), 1.00 (medium) and 0.98 (hard). A random player got 0.29, 0.15 and 0.09.
