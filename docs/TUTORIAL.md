# Tutorial

A guided tour: first what the screens show, then six scenarios to try. Scenarios 1 to 5 need no language model.

**Contents**

- [Preparation](#preparation)
- [What the Dashboard shows](#what-the-dashboard-shows)
- [What the page of an experiment shows](#what-the-page-of-an-experiment-shows)
- [Scenario 1: play against the computer](#scenario-1-play-against-the-computer)
- [Scenario 2: check whether an agent learns](#scenario-2-check-whether-an-agent-learns)
- [Scenario 3: watch a game during an experiment](#scenario-3-watch-a-game-during-an-experiment)
- [Scenario 4: compare a language model with other players](#scenario-4-compare-a-language-model-with-other-players)
- [Scenario 5: find out why an agent lost](#scenario-5-find-out-why-an-agent-lost)
- [Scenario 6: test your own language model](#scenario-6-test-your-own-language-model)
- [Where to find what](#where-to-find-what)

## Preparation

```bash
make install    # once
make examples   # adds 13 finished experiments
make run        # prints a link; open it in the browser
```

With Docker, `make docker` starts the application without the samples. Scenarios 4 and 5 use them; the others do not.

Three ideas are enough to understand the screens:

| Word | Meaning |
|---|---|
| **Agent** | A player controlled by a program: random moves, fixed rules, a language model or learning. [All agents in one table](../README.md#agents) |
| **Experiment** | Many games of one agent, played quickly and without drawing |
| **Outcome** | The result of a game from 0 (worst) to 1 (best). In two-player games: loss 0, draw 0.5, win 1 |

## What the Dashboard shows

![Dashboard with numbered elements](images/dashboard-guide.png)

*The samples, with one game being played in the Playground.*

| | Element | What it tells you |
|---|---|---|
| **1** | Menu | The four areas of the application |
| **2** | Experiments | How many there are and how many wait in the queue |
| **3** | Games played | All stored games, also from training and the Playground |
| **4** | Average outcome | One number for all agents and games together. Good for a glance, not for conclusions, because it mixes very different players |
| **5** | Playing now | Agents that are playing at the moment. A list with links appears below |
| **6** | Best result | The best agent in this game, with the conditions under it. An agent needs at least 20 games to be listed. Click its name to open the experiment |
| **7** | Columns | One column is one experiment, the latest on the right, and the bright one is the best. The name of the agent is below; with more than five experiments it appears after pointing at the column |
| **8** | Recent experiments | The last five, with their state or verdict |

**How to read it.** In Snake the columns are either very low or almost full. The low ones are the random player and the language model; the high ones are Fixed Rules and Score Table. They are separate columns and not a line, because they are different players and not the progress of one.

"Best" means the best under the given conditions. A result against a random opponent on the *easy* level says nothing about a stronger opponent.

## What the page of an experiment shows

Click *Snake: learning from results* on the list in **Experiments**.

![Page of a learning experiment with numbered elements](images/experiment-guide.png)

| | Element | What it tells you |
|---|---|---|
| **1** | Did the agent improve? | The verdict, only for learning experiments |
| **2** | Bars | The test before and after learning, and a random player on the same boards |
| **3** | Difference | How much the outcome changed. The 95% interval says where the true change probably lies. If all of it is above zero, the agent improved |
| **4** | Summary | Outcome, share of wins, time of one decision and tokens used by a language model |
| **5** | Progress | How the games went, in order. In *Training* the agent tries random moves on purpose, so it plays worse there than in the test |
| **6** | Results | The same in numbers, for every part of the experiment, with the reasons why games ended |
| **7** | Strategy versions | What the agent knew after each round and whether it was accepted. Click a version to see its contents |
| **8** | Games | Every game, with a *Replay* |

Under the list of games there are buttons for repeating the experiment, exporting and deleting it.

## Scenario 1: play against the computer

**Question:** how good is the Fixed Rules player?

1. Open **Playground** and choose *Tic Tac Toe*.
2. Set *Player 1* to **Human** and *Player 2* to **Fixed Rules**.
3. Press *Start the game* and click a free place on the board. A few first moves may already be there: they are drawn at random, so that games differ.

**What to look at:** the list of moves under the board. Click a move of the computer to see why it was made, for example that it blocked your line.

![Playground with a game of Asteroid Run](images/playground.png)

Then try *Asteroid Run*. Steer with ← and →, and shoot with ↑. You can also set the player to *Fixed Rules* and just watch.

## Scenario 2: check whether an agent learns

**Question:** can an agent that knows nothing learn to play Snake?

![Form of a new experiment](images/builder.png)

1. Open **Experiments → New experiment** and choose *Whether an agent learns*.
2. Set the game to *Snake*, the agent to *Score Table* and *Training per round* to **200**. Leave 3 rounds, 50 validation games and 100 test games.
3. Open *More settings* and set the seed to **1**.
4. Look at *Before you start*: 1,000 games should take a few seconds. Press *Start the experiment*.

**What you should see:** *Improved*, from 0.02 to 0.96. This agent gives the same result for the same settings, so your numbers should match.

**Where to look next:**

- *Progress*: the outcome in training grows from round to round.
- *Results*: before learning every game ended with a collision; afterwards 86 of 100 reached the target.

**Now an example without success.** Repeat it with *Connect Four*, *Training per round* 100 and a random opponent, or open the sample *Connect Four: too few games to learn*. The outcome rises from 0.55 to 0.57, but the verdict is *No evidence of improvement*: such a small difference can be luck.

## Scenario 3: watch a game during an experiment

**Question:** what is going on while hundreds of games are played?

1. In **New experiment** choose *How well an agent plays*, the game *Snake*, the agent *Fixed Rules* and **300** games.
2. Under *Watching live* choose *Every N-th game* and set *N* to **100**.
3. Start the experiment.

![Experiment with a game shown live](images/live.png)

**What you should see:** the first 99 games pass at once. Then game 100 is shown move by move, with the chosen action, its reward and the reason. After it the experiment speeds up again until game 200.

**What you can do:** the slider changes the speed, *Pause* stops playing for a while, *Stop* ends the experiment and keeps the finished games. *Watch the next game* shows one more game at any moment; it is most useful in slow experiments with a language model.

Open the **Dashboard** at the same time: *Playing now* shows the active agent.

## Scenario 4: compare a language model with other players

**Question:** is a small language model better at Tic Tac Toe than chance? The samples contain the answer.

1. Open **Experiments** and tick *Tic Tac Toe: Random*, then *Tic Tac Toe: Qwen3 1.7B* and *Tic Tac Toe: Fixed Rules*. The first one ticked is the reference for the others.
2. Press *Compare 3*.

![Comparison of three players](images/comparison.png)

**What you should see:** outcomes 0.47, 0.52 and 0.94. The intervals of the random player and of the language model overlap widely, so there is no clear difference between them. The Fixed Rules player is clearly better.

**What it means:** the model answered with an allowed move every time and gave sensible reasons, yet it played no better than chance. Good sentences are not good moves.

The comparison is fair because all three played with the same seed, that is on the same boards. If you compare your own experiments, keep the game, level, opponent and seed the same.

## Scenario 5: find out why an agent lost

**Question:** why does the language model lose so quickly in Snake?

1. Open the sample *Snake: Qwen3 1.7B*. The outcome is 0.00 and a game takes 4.5 moves on average.
2. In *Games* press *Replay* next to the first game.
3. Click the last move on the list.

![Replay with the Agent Inspector](images/inspector.png)

**What to look at:** the **Agent Inspector** shows what the agent saw, the allowed moves, the chosen one, the reason and the reward. The model goes up several times in a row and hits the wall, while writing "Moving up to avoid the food and reach the target score". Avoiding food is the opposite of the goal.

The reason is text written by the model. It does not show how the choice was really made.

**The same question about lessons:** open *Tic Tac Toe: Qwen3 1.7B writes lessons* and click the versions in *Strategy versions*. The advice sounds reasonable, but the model played worse with each set, so all three were rejected.

## Scenario 6: test your own language model

**Question:** how does a model on your computer play? You need [Ollama with a model](../README.md#connecting-a-model).

![Models and agents](images/models.png)

1. In **Models & Agents** press *Choose* next to the model, then *Test*. It gets one simple position, and you see its answer and time.
2. Press *Use as default*.
3. In **New experiment** choose *How well an agent plays*, a game and the agent *LLM*. Start with **5** games.
4. Look at the expected time. On a Mac with 8 GB of memory, the 30 sample games of Snake took about 4.5 minutes.
5. When it works, repeat it with more games. Run the same settings with the agent *Random* and compare both as in scenario 4.

**What to look at:** besides the outcome, *rejected answers* and *random fallback moves* in the summary. When there are many of them, the model does not follow the format, and the result says little about how it plays.

In *Asteroid Run* there is also the agent *LLM + Rules*. The program then tells the model what each move leads to. Compare it with *LLM* to see whether the model had trouble reading the board.

To check whether the model can learn from its own notes, choose *Whether an agent learns* and *LLM + Notes*. This takes much longer; for bigger models there is a [Kaggle notebook](KAGGLE.md).

## Where to find what

| I want to… | Go to |
|---|---|
| see the best player of a game | **Dashboard**, card of the game |
| play or watch one game | **Playground** |
| know whether an agent has learned | **Experiments** → the experiment → *Did the agent improve?* |
| see what it has learned | the experiment → *Strategy versions* (*scores* or *notes*), or **Models & Agents** → *Latest strategies* |
| see how games ended | the experiment → *Results* |
| understand one move | the experiment → *Games* → *Replay* → click the move |
| compare players or models | **Experiments** → tick two or more → *Compare* |
| repeat an experiment with one change | the experiment → *Use these settings again* |
| take the numbers to a spreadsheet | the experiment → *Export CSV* |
| free some disk space | **Experiments** → *Storage* |

Details of every screen, commands for the terminal and solutions to problems are in the [user guide](USER_GUIDE.md).
