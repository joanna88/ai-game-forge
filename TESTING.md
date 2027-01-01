# Testing strategy

There are two different questions:

1. **Does the program work correctly?** Automated tests answer this.
2. **Does the agent really learn?** The evaluation protocol answers this.

## Program tests

| Kind | What it checks |
|---|---|
| Documentation | Files, links, language |
| Code style | Ruff: formatting, Google-style docstrings including Returns, Yields and Raises, common security mistakes; MyPy in strict mode; ESLint and TypeScript |
| Unit | Single functions and rules |
| Integration | API, database, queue, terminal and engine working together |
| Architecture | Allowed imports between modules |
| Security | Access, paths, limits |
| Contract | The same requirements for every game, agent and provider; types of the page agree with the API |
| Experimental | Verdicts about learning |
| Samples | Sample experiments can be imported and replayed; the Kaggle notebook is valid and asks before a download |
| Performance | 1000 stored games in under 30 s, memory that does not grow with the number of games |
| Frontend | Views, events, reconnecting |

### Rules

- Tests use neither the internet nor a real model. A double with known answers replaces the model.
- Tests with a real model carry the `local_model` marker and run separately with `make test-model`.
- The Transformers provider is tested with a tiny random model built on the spot. This test is skipped unless `make install-transformers` was run.
- Randomness always comes from a given seed.
- Every fixed bug gets a test that would have caught it.
- Coverage: at least 85% of the whole backend and 95% of the `games`, `agents`, `learning`, `metrics` and `experiments` modules.

### Key cases

| Area | Examples |
|---|---|
| Games | Win in every direction, draw, full column, collision, reachable treasure |
| LLM responses | Empty, cut off, broken JSON, JSON inside text, non-existent move, too long, no response |
| Modes | Same result in fast and live mode, faithful replay |
| Control | Pause, stop while the model is answering, closing the program, crash |
| Live view | Order of events, missing events, lost connection, restarted backend, foreign pages refused |
| Interface | Playing as a person, consent before a download, text of a model shown only as text |
| Failures | Almost full disk, damaged or newer database, silent model, server that disappears for a moment |
| Every API address | Refuses a request without a session and a change requested by a foreign page |
| Results | Metrics compared with an example computed by hand, export and import, forged packages |

### Manual review

The interface is also viewed in a real browser (Chromium) at desktop and phone size, with the application running. This is done by hand and is not part of `make check`.

### Installation from scratch

Before a release, a copy without libraries and results is installed and started with the commands from the README. This is repeated in a clean Linux container, where the automated tests run too. It is done by hand.

On GitHub the same checks run automatically for every push to `main` and every pull request ([workflow](.github/workflows/ci.yml)): documentation, backend on Python 3.12 and 3.13, and frontend. Tests with a real model or PyTorch are skipped there.

The Kaggle notebook is run from start to finish in a container that imitates Kaggle's directories, with a tiny model and without a GPU. The full experiment was also run by hand on Kaggle itself, with a real model and a GPU.

### Long runs

`make bench-endurance MINUTES=20` starts the real server in a temporary directory and keeps it busy: experiments one after another, live events, questions from a page and deleting old results. It prints memory, open files and the slowest answer. In a run of 20 minutes the server finished 82 experiments; its memory stayed between 57 and 144 MB and did not grow.

`make audit` checks libraries for known vulnerabilities. It needs the internet, so it is not part of `make check`.

## How learning is measured

### Splitting the games

| Phase | Learning | Seeds | Purpose |
|---|---|---|---|
| `baseline` | Off | Test | Result before learning |
| `train` | On | Training | Collecting experience |
| `validation` | Off | Validation | Whether to accept a new strategy |
| `test` | Off | Test, same as `baseline` | Result after learning |

The seed sets are disjoint. The agent does not learn from test games, and their results are not used to choose a strategy.

### Verdict

The difference in `outcome` (0–1) after and before learning is computed for every pair of games with the same seed. A 95% confidence interval is then found by bootstrap.

| Interval | Verdict |
|---|---|
| Entirely above zero | Improved |
| Contains zero | No evidence of improvement |
| Entirely below zero | Worse |

The result always comes with the number of games, the Random Agent's result, the share of fallback moves, and the model with its parameters.

### How many games are enough

Approximate uncertainty of a success rate near 50% (Wilson interval, 95%):

| Games | Uncertainty |
|---|---|
| 20 | ± 20 percentage points |
| 100 | ± 10 percentage points |
| 200 | ± 7 percentage points |

The default is 100 test games. With fewer, the application shows a warning, and below 20 it never says "improved" or "worse".

### Checking the check itself

- **An agent that learns:** `value` in Snake has to get the verdict "improved".
- **An agent that only pretends to learn:** it plays at random and changes its strategy without getting better. In 10 experiments at most one may end with "improved". Such an agent often passes validation by luck, which is why the final test uses separate seeds.
- **Pure chance:** in 400 comparisons of random results the share of false verdicts agrees with a 95% interval.

### Pitfalls

- **A new seed is not always a new board.** Tic Tac Toe and Connect Four start empty, so two predictable players would repeat the same game forever. The seed therefore also draws the first few moves, never deciding the game, and players take turns starting.
- **Tic Tac Toe has few positions.** An agent can memorise them. A good result does not prove generalisation; the other games are better for that.
- **Repeated attempts.** With many comparisons one may look good by chance. Repeat an important result with a new experiment seed.
- **A result holds for a specific opponent.** Doing better against a random player does not mean playing better against everyone.

## Running the tests

```bash
make check            # everything
make check-docs       # documentation only
make check-backend    # Ruff, MyPy, Pytest with coverage
make test-model       # a real model in Ollama; skipped when there is none
make check-frontend   # ESLint, TypeScript, Vitest, build
```
