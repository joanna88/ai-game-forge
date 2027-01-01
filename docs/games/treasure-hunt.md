# Treasure Hunt

**Learning goal:** exploring a map, avoiding obstacles and saving moves.

- The agent starts on a map with obstacles, coins and one hidden treasure.
- It sees a 5×5 square around itself, also behind obstacles, and remembers explored cells. The treasure appears only when it comes into view.
- Finding the treasure ends the game with success.
- **Actions:** `up`, `down`, `left`, `right`. Entering an obstacle or leaving the map is illegal.
- The treasure and coins are always reachable. The shortest path to the treasure is at least as long as the side of the map.

| Level | Map | Obstacles | Coins | Move limit |
|---|---|---|---|---|
| Easy | 6×6 | 10% | 2 | 72 |
| Medium | 8×8 | 20% | 3 | 128 |
| Hard | 10×10 | 25% | 4 | 200 |

- **Rewards:** treasure +1, coin +0.1, every move −0.01.
- **Score:** 100 for the treasure, 10 per coin, −1 per move, never below 0.
- **Outcome:** 0 without the treasure. With it: 0.5 + 0.5 × (shortest path ÷ number of moves).

Only the scoring system knows the shortest path. The agent does not know where the treasure is, so an outcome of 1 also takes luck.

A viewer sees the whole map. A human playing alone sees as much as an agent.

**Rules of Rule-Based Agent:** go to the visible treasure, then to a nearby coin, otherwise to the nearest unexplored area.
