# Connect Four

**Learning goal:** planning several moves ahead, attack and defence.

- The board has 7 columns and 6 rows. A disc falls to the lowest free cell.
- The first with four discs in a line wins: horizontal, vertical or diagonal.
- A full board without a line is a draw.
- **Actions:** numbers of columns that are not full, from `0` to `6`.

| | Win | Draw | Loss |
|---|---|---|---|
| Final reward | +1 | 0 | −1 |
| Score and outcome | 1 | 0.5 | 0 |

**Start in experiments:** the seed draws 0, 2 or 4 first moves, which never decide the game.

**Rules of Rule-Based Agent:** win, block, avoid moves that give the opponent an immediate win, prefer columns closer to the centre.
