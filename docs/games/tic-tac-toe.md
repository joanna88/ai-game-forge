# Tic Tac Toe

**Learning goal:** simple planning, spotting wins and blocking the opponent.

- A 3×3 board; players X and O take turns.
- The first with three marks in a line wins: horizontal, vertical or diagonal.
- A full board without a line is a draw.
- **Actions:** numbers of free cells from `0` to `8`, row by row from the top left.

| | Win | Draw | Loss |
|---|---|---|---|
| Final reward | +1 | 0 | −1 |
| Score and outcome | 1 | 0.5 | 0 |

**Start in experiments:** the seed draws 0 to 2 first moves. A human starts from an empty board.

**Rules of Rule-Based Agent:** win, block, take the centre, a corner, any cell.

**Limitation:** the game has few positions, so an agent can memorise them instead of generalising.
