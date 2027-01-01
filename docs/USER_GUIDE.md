# User guide

How to go from an empty application to an answer to the question: **does this agent really get better?** Installation is described in the [README](../README.md#installation-and-usage). For a first contact the [tutorial](TUTORIAL.md) is a better start: it explains the screens in pictures and leads through ready scenarios.

## 1. A quick look with ready results

`make examples` adds a few finished experiments, so that you have something to look at. What they show is described in [examples](../examples/README.md). You can delete them like any others.

## 2. Play a game

![Playground with a game of Asteroid Run](images/playground.png)

1. Open **Playground** and choose a game.
2. Choose the players. *Human* means you.
3. Start the game.

| Game | How a person plays |
|---|---|
| Tic Tac Toe, Connect Four | Click the board, or move with `Tab` and press `Enter` |
| Snake | Arrow keys. The snake starts moving after the first key |
| Asteroid Run | ← and → steer, ↑ shoots. The ship starts flying after the first key |
| Treasure Hunt | Arrow keys or the buttons under the board. You see only the discovered part of the map |

You can pause and stop the game. The slider sets the time between the moves of agents. A stopped game is not stored, so it has no replay.

## 3. Connect a language model

Not needed for the Random, Rule-Based and Learning (value) agents.

1. Start Ollama and download a model, see [README](../README.md#connecting-a-model).
2. In **Models & Agents** choose the model and press the test button. The model gets one simple position. You see its answer and its response time.
3. Press *Use as default*.

A yellow warning means that the model may take more than half of your memory.

| Setting | Meaning |
|---|---|
| Temperature | Low: the model repeats its favourite choice. High: more variety and more mistakes |
| Max tokens | Longest answer. 200 is enough for a move with a short reason |
| Limit (s) | Longest time for one decision, including repeated attempts |

*Download from Hugging Face* on the same page first shows the size and licence. Nothing is downloaded until you agree.

## 4. Run an experiment

Open **Experiments → New experiment** and choose what to check:

- ***How well an agent plays*** plays many games and shows the average outcome.
- ***Whether an agent learns*** plays a test before learning, trains, plays the same test again and gives a verdict.

Advice:

- **Look at the expected time** on the right before you start. Without a language model 1000 games take seconds. A small local model needs about 1–2 seconds for every move.
- **Use at least 100 test games.** With fewer, only huge differences can be noticed.
- **Keep the same seed** in experiments that you want to compare. They are then played on the same boards.
- Start with a short trial, for example 5 games with a language model.

During the experiment you can pause it, stop it or press *Watch the next game*. Experiments wait in a queue and run one at a time.

## 5. Read the result

![Result of a learning experiment](images/learning.png)

| What you see | What it means |
|---|---|
| **Outcome** | From 0 (worst) to 1 (best). In two-player games: loss 0, draw 0.5, win 1 |
| **95% interval** | The true average is probably somewhere in this range. The more games, the narrower it is |
| **Improved** | The whole interval of the difference is above zero, on boards never used for learning |
| **No evidence of improvement** | The difference may be chance. It does not prove that the agent cannot learn |
| **Random player** | What one gets without thinking. A useful agent has to be clearly better |
| **Random fallback moves** | The model gave no valid move, so one was drawn. With many of them the result says little about the model |

Growing results during *training* are not proof: the agent plays there on boards it learns from and tries random moves. Only the test before and after counts. More in [TESTING](../TESTING.md#how-learning-is-measured).

"Learning" always means a changed strategy: ratings of moves or written lessons. The weights of the language model never change.

## 6. Look into decisions

![Replay with the Agent Inspector](images/inspector.png)

Every stored game has a *Replay*. Click a move to open the **Agent Inspector**. It shows what the agent saw, which moves were legal, what it chose, the reason it gave and the reward.

- The reason is text written by the model. It is not a record of how it really decided, and it can be false.
- *Moves only* in the list of games means that the details of that game were not stored. By default an experiment with more than 100 games stores the details of every tenth game and of all faulty decisions. Change it in *More settings → Stored details*.

Strategy versions with their changes are linked from the experiment and listed in **Models & Agents**.

## 7. Compare

![Comparison of three agents](images/comparison.png)

Tick two or more experiments on the list and press *Compare*. The first one chosen is the reference. To compare two models, run the same experiment twice with different models: same game, difficulty, opponent and seed. *Use these settings again* helps with that.

Experiments on different boards cannot be compared directly, and the page says so.

## 8. Keep, move and delete results

- *Export JSON* saves the complete experiment, *Export CSV* a table of games, for example for a spreadsheet.
- The JSON file can be imported on another computer, see below.
- *Experiments → Storage* shows the space taken by results and deletes old ones after confirmation. Nothing is ever deleted automatically.
- To copy everything, stop the application and copy the `data` directory.

## From the terminal

Run these in the project directory. `--project backend` tells `uv` where the application is; without it you will see `Failed to spawn: aigameforge`.

```bash
uv run --project backend aigameforge run --game snake --agent rule_based --games 1000
uv run --project backend aigameforge run --game snake --agent llm --model qwen3:1.7b --games 10
uv run --project backend aigameforge run --kind learning --game snake --agent learning_value --rounds 10 --train 300
uv run --project backend aigameforge list
uv run --project backend aigameforge export IDENTIFIER results.json   # or results.csv
uv run --project backend aigameforge import results.json              # one or more files
uv run --project backend aigameforge clean --older-than 30            # only counts; --yes deletes
```

- Results go to the same database that the web page uses.
- `Ctrl+C` stops an experiment and keeps the finished games.
- `uv run --project backend aigameforge run --help` shows all options.
- The page does not show such an experiment live, only its stored games.
- A Mac stays awake during an experiment as long as the lid is open. This does not work in Docker.

For bigger models you can use a free GPU: [Kaggle](KAGGLE.md).

## When something does not work

| Problem | What to do |
|---|---|
| The page says that the session is not valid | The application was restarted. Open the new link from the terminal |
| `Failed to spawn: aigameforge` | Add `--project backend` and run the command in the project directory |
| Port 8000 is taken | Set `AIGAMEFORGE_PORT=8001` in `.env` |
| Ollama is not running | `brew services start ollama`, then *Check again* in **Models & Agents** |
| "The model did not answer in time 5 times in a row" | Choose a smaller model or a longer time limit |
| "Less than 200 MB of disk space is left" | Delete old experiments or free some space |
| An experiment is *Interrupted* | The application was closed during it. Finished games are kept, but it cannot be continued |
| "The database cannot be opened" | Move `data/aigameforge.db` elsewhere or restore a copy. A new database is created at the next start |
