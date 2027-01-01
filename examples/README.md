# Sample experiments

Real results, made on 2026-12-30 and 2026-12-31 on a Mac with 8 GB of memory. Add them with `make examples`, then open **Experiments**. Importing replays every game and checks that it gives the recorded result.

All experiments use seed 1 and the easy level; in two-player games the opponent is random. The language model is Qwen3 1.7B in Ollama, temperature 0.2.

## 1. An agent that learns: Snake

`1-snake-learns.json`: Learning (value), 3 rounds of 200 training games.

| Random player | Before | After | Difference (95% interval) | Verdict |
|---|---|---|---|---|
| 0.02 | 0.02 | 0.96 | +0.94 (+0.92 to +0.96) | Improved |

Without a language model and within seconds, the agent learns which moves are dangerous and where the food is. The test boards were never used for learning.

## 2. An agent that does not learn enough: Connect Four

`2-connect-four-too-few-games.json`: the same agent, 3 rounds of 100 training games.

| Random player | Before | After | Difference (95% interval) | Verdict |
|---|---|---|---|---|
| 0.55 | 0.55 | 0.57 | +0.03 (−0.10 to +0.15) | No evidence of improvement |

Connect Four has far more situations. The verdict warns against taking a small difference for progress. With 10,000 training games [the agent does improve](../docs/agents/README.md#measurements).

## 3. Three agents on the same boards: Tic Tac Toe

`3-tic-tac-toe-*.json`, 100 games each. Tick all three and press *Compare*.

| Agent | Outcome | 95% interval |
|---|---|---|
| Random | 0.47 | 0.38 to 0.57 |
| Qwen3 1.7B | 0.52 | 0.42 to 0.62 |
| Rule-Based | 0.94 | 0.88 to 0.97 |

The language model made no invalid moves, yet it plays about as well as a random player. A few fixed rules are far better.

## 4. A language model that writes lessons: Tic Tac Toe

`4-tic-tac-toe-qwen-lessons.json`: Learning (reflective), 3 rounds of 10 training games. It took 21 minutes.

Verdict: no evidence of improvement. In every round the model wrote eight lessons, for example "If your opponent is about to win, block their winning line immediately". With each set of lessons it did worse on the validation boards (0.50, 0.60 and 0.57 instead of 0.65), so none was accepted. Open the strategy versions to read the lessons.

## 5. Three agents in Snake

`5-snake-*.json`, 30 games each.

| Agent | Outcome | 95% interval | Moves per game |
|---|---|---|---|
| Random | 0.02 | 0.00 to 0.14 | 12.9 |
| Qwen3 1.7B | 0.00 | 0.00 to 0.12 | 4.5 |
| Rule-Based | 1.00 | 0.88 to 1.00 | 57.2 |

Open a *Replay* of the language model and look at the reasons it gives. It often says that it approaches the food and hits a wall a few moves later.

## 6. Asteroid Run

`6-asteroid-run-*.json`: 30 games of each player, and the learning agent with 3 rounds of 200 training games.

| Agent | Outcome | 95% interval | Moves per game |
|---|---|---|---|
| Random | 0.27 | 0.14 to 0.44 | 9.0 |
| Qwen3 1.7B | 0.26 | 0.14 to 0.44 | 8.9 |
| Rule-Based | 1.00 | 0.89 to 1.00 | 30.0 |

The learning agent went from 0.29 to 0.71 on 100 test boards (+0.36 to +0.50): improved. The language model flies like a random player, although it sees the whole board and always answers in the right format.

## Repeating an experiment

*Use these settings again* on the page of an experiment starts the same one. Agents without a language model give exactly the same result. A language model may answer slightly differently on another computer.
