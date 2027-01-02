# Agents

Every agent gets an observation and a list of legal moves and returns one move. It has no access to the game itself, so it cannot peek at hidden data. The code is in `backend/src/aigameforge/agents/`.

| Agent | Identifier | Where a move comes from | LLM | Learns |
|---|---|---|---|---|
| Random | `random` | A draw | No | No |
| Fixed Rules | `fixed_rules` | Rules written by a programmer for each game | No | No |
| LLM | `llm` | The answer of a language model, without memory of earlier games | Yes | No |
| LLM + Rules | `llm_rules` | The answer of a language model, which is told by rules what every move leads to. Only Asteroid Run | Yes | No |
| LLM + Notes | `llm_notes` | The answer of a language model that also gets notes from earlier games | Yes | Yes, it writes the notes |
| Score Table | `score_table` | The best score in a table of situations and moves | No | Yes, it corrects the scores |
| Human | `human` | You, in the Playground | No | – |

The identifiers are used in the terminal, in settings and in result files. Files with the earlier identifiers `rule_based`, `learning_reflective` and `learning_value` can still be imported.

## Random

Draws a legal move from the given seed. Every other agent should be better.

## Fixed Rules

Applies the fixed rules described with each game in [docs/games](../games/README.md). As an opponent it can be weakened: depending on the difficulty level, some of its moves are replaced with random ones.

## LLM

1. It gets the rules, a description of the state, the legal moves, and its last five moves in this game with their rewards.
2. The model answers in the format `{"action": "...", "reason": "short justification"}`.
3. The program checks the format and legality. JSON surrounded by text is accepted, but a move is never guessed from an ordinary sentence.
4. After an error the model gets up to two more attempts, with a note on what was wrong.
5. If it still fails, a random legal move is played and clearly marked as a fallback. The agent can also be set to forfeit the game.

The time limit covers the whole decision, including retries. If the model is not running at all, the application waits up to half a minute for it and then the game is interrupted, because random moves would pass for its result. The same happens when the model does not answer 5 times in a row.

The justification is text given by the model, not proof of how it really decided. The content of a `<think>` block is discarded.

### Measurements with a real model

Qwen3 1.7B (Q4_K_M) in Ollama 0.40.26, temperature 0.2, easy level, 6 games of each kind, at most 40 moves per game. In two-player games the opponent was random. Measured on 2026-12-30 with `benchmarks/llm.py --games 6`.

| Game | Model's moves | Valid at first try | Median time | Longest | Finished games | Outcome of finished games |
|---|---|---|---|---|---|---|
| Tic Tac Toe | 21 | 100% | 0.87 s | 1.18 s | 6 of 6 | 0.58 |
| Connect Four | 33 | 100% | 0.89 s | 1.23 s | 6 of 6 | 0.83 |
| Snake | 28 | 100% | 1.50 s | 1.79 s | 6 of 6 | 0.02 |
| Treasure Hunt | 228 | 100% | 1.49 s | 1.97 s | 1 of 6 | 0.61 |

The model follows the format perfectly, but **a valid move is not a good move**:

- In Snake it usually hits a wall after about 5 moves. A random agent does no worse.
- In Treasure Hunt it often goes back and forth between two cells.
- Its justifications can be false, e.g. it says that it approaches the food while moving away from it.

Six games are too few to judge playing strength. They only show that the connection works and how long it takes.

## Agents that learn

**Learning a strategy is not training a model.** LLM weights never change. What changes is the data the agent uses to choose a move.

### Score Table

This agent has neither rules nor tools. It fills in a table by itself: for every situation it met, the score of each move (tabular Q-learning). It usually picks the best known move, and during training it sometimes tries another one, less often as games go by. During evaluation it does not experiment.

A situation is described by a [simplified state key](../games/README.md#state-key), so knowledge is useful on new boards. **Limitation:** the simplification leaves information out, so the agent will not reach perfect play.

### Measurements

Average outcome (0–1) before and after learning, on 300 test games with seeds never used in training. 10 rounds of 300 training games each, experiment seed 0. Measured on 2026-12-30 and 2026-12-31 with the [full protocol](../../TESTING.md#how-learning-is-measured).

| Game | Opponent | Random player | Before | After | Difference (95% interval) | Verdict |
|---|---|---|---|---|---|---|
| Tic Tac Toe | Random | 0.47 | 0.47 | 0.73 | +0.26 (+0.19 to +0.33) | Improved |
| Tic Tac Toe | Fixed Rules, easy | 0.26 | 0.26 | 0.61 | +0.35 (+0.29 to +0.40) | Improved |
| Connect Four | Random | 0.54 | 0.54 | 0.53 | −0.01 (−0.08 to +0.07) | No evidence |
| Snake, easy | – | 0.02 | 0.02 | 0.96 | +0.94 (+0.93 to +0.96) | Improved |
| Snake, hard | – | 0.00 | 0.00 | 0.62 | +0.62 (+0.58 to +0.65) | Improved |
| Treasure Hunt, easy | – | 0.28 | 0.28 | 0.80 | +0.52 (+0.48 to +0.57) | Improved |
| Treasure Hunt, hard | – | 0.15 | 0.15 | 0.38 | +0.23 (+0.18 to +0.28) | Improved |
| Asteroid Run, easy | – | 0.28 | 0.28 | 0.88 | +0.60 (+0.57 to +0.63) | Improved |
| Asteroid Run, hard | – | 0.10 | 0.10 | 0.55 | +0.45 (+0.41 to +0.48) | Improved |

Connect Four has far more positions, so 3,000 games are not enough. After 10,000 games (10 rounds of 1000) the outcome rose from 0.54 to 0.72 (+0.11 to +0.26), which counts as improved.

This is one experiment seed per game. You can repeat a row with another seed: `make bench-learning GAME=snake`, or `uv run aigameforge run --help` in the `backend` directory for all options.

### LLM + Notes

```mermaid
flowchart LR
    A[Training games] --> B[Stored experience]
    B --> C[LLM proposes lessons]
    C --> D[New strategy version]
    D --> E{"No worse on validation seeds?"}
    E -- yes --> F[Accepted]
    E -- no --> G[Rejected, previous one stays]
    F --> A
    G --> A
```

The model sees the results and moves of the latest training games, the last positions of the two worst ones, and the current lessons. It does not see its own justifications. The new lessons are added to later questions as notes that may be wrong.

- By default reflection happens after every 10 games, so that a single case does not change the strategy.
- A strategy holds at most 8 short lessons, because small models get lost in long prompts.
- Every version records what changed and why. It is possible to go back to an earlier one.

First experiments with Qwen3 1.7B, 3 rounds of 10 training games, measured on 2026-12-30:

| Game | Test games | Random player | Before | After | Difference (95% interval) | Verdict | Time |
|---|---|---|---|---|---|---|---|
| Tic Tac Toe, random opponent | 40 | 0.41 | 0.53 | 0.55 | +0.03 (−0.15 to +0.20) | No evidence | 13 min |
| Snake, easy | 30 | 0.01 | 0.01 | 0.01 | +0.01 (−0.01 to +0.02) | No evidence | 20 min |

The lessons sound sensible, for example "If your opponent is about to win, block their winning line". The model can write such advice, but there is no sign that it can follow it. In half of the rounds it only repeated the lessons it already had. With so few games only a large improvement could have been noticed.

A longer experiment on [Kaggle](../KAGGLE.md) with the uncompressed Qwen3 1.7B in Transformers: Tic Tac Toe, random opponent, at most 5 rounds of 10 training games, 40 validation games, seed 0. Measured on 2027-01-01.

| Test games | Random player | Before | After | Difference (95% interval) | Verdict | Time |
|---|---|---|---|---|---|---|
| 100 | 0.45 | 0.55 | 0.58 | +0.04 (−0.09 to +0.17) | No evidence | 38 min |

Two rounds brought accepted lessons; in the other three the model repeated the ones it had. Some lessons are wrong, for example "play in the same cell they just played to block it".

The share of fallback moves fell from 22% to 3%. Before learning, a fifth of the moves was therefore random, so even a real difference could come from answers in the right format and not from better play. Ollama forces answers to have the expected format, while Transformers only asks for it, which is a likely reason for so many invalid answers.

**The output of learning** is a strategy: a list of lessons. The improved agent is the same program with the same model and these lessons in its prompt. No new model is created.

A small model may fail to draw useful lessons. No improvement is then a true result of the experiment, not a bug to hide.

## Reinforcement learning in the future

A new algorithm can be added as another `TrainableAgent` class; the learning protocol then works for it without changes. It receives states, actions and rewards, so the games do not have to change.
