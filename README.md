# AI Game Forge

[![CI](https://github.com/joanna88/ai-game-forge/actions/workflows/ci.yml/badge.svg)](https://github.com/joanna88/ai-game-forge/actions/workflows/ci.yml)

![AI Game Forge: robots play Tic Tac Toe, Snake and Asteroid Run on arcade machines in a workshop](docs/images/cover.jpeg)

Language models (LLMs) and simpler agents play games on your own computer, and you find out **whether they really get better**.

**Start here:** [quick start](#installation-and-usage) · [tutorial with pictures](docs/TUTORIAL.md) · [sample results](examples/README.md) · [Kaggle notebook](docs/KAGGLE.md)

## What you can do

- Pick a game: Tic Tac Toe, Connect Four, Snake, Treasure Hunt or Asteroid Run.
- Pick an [agent](#agents): random moves, fixed rules, an LLM, or one that learns. You can also play yourself.
- Connect a local model through Ollama, Hugging Face Transformers or llama.cpp. Optionally, a model in the Hugging Face cloud.
- Play, say, 1000 games in fast mode, without drawing the board.
- Watch selected games live, or replay them later move by move.
- Compare models and agents, and results before and after learning.

## A look inside

| | |
|---|---|
| **Playground.** Play yourself or watch agents. <br> ![A game of Asteroid Run](docs/images/playground.png) | **Did the agent improve?** A verdict based on boards never used for learning. <br> ![Verdict of a learning experiment](docs/images/learning.png) |
| **Comparison.** Several players on the same boards. <br> ![Comparison of three players](docs/images/comparison.png) | **Agent Inspector.** What the agent saw, chose and why. <br> ![Replay with the Agent Inspector](docs/images/inspector.png) |

These screenshots show real results from the [sample experiments](examples/README.md). The illustration at the top was generated with Gemini.

## Agents

An agent is a player controlled by a program. Half of them need a language model, the others work without one. All play with the same rules, so they can be compared.

| Agent | Language model | How it chooses a move | Learns from its games | Games |
|---|---|---|---|---|
| **Without a model** | | | | |
| Random `random` | No | Draws any legal move. The reference point for the others | No | All |
| Fixed Rules `fixed_rules` | No | Follows rules written by a programmer | No | All |
| Score Table `score_table` | No | Takes the move with the best score in its table of situations | **Yes**, it corrects the scores | All |
| **With a model** | | | | |
| LLM `llm` | **Yes** | Asks the model, which sees only the position | No | All |
| LLM + Rules `llm_rules` | **Yes** | Asks the model and tells it what each move leads to | No | Asteroid Run |
| LLM + Notes `llm_notes` | **Yes** | Asks the model and adds notes from earlier games | **Yes**, the model writes the notes | All |

The names in `code` are used in the terminal, in settings and in the [Kaggle notebook](docs/KAGGLE.md). Details and measurements: [docs/agents](docs/agents/README.md).

## What the Dashboard shows

The **Dashboard** is the first page after signing in.

![Dashboard with the sample experiments](docs/images/dashboard.png)

| Element | What it tells you |
|---|---|
| **Experiments, Games played** | How much has been done and whether something waits in the queue |
| **Average outcome** | The average of all agents, from 0 (worst) to 1 (best) |
| **Playing now** | Agents that are playing at the moment, with links |
| **Card of a game** | The best result with its author and conditions. Every column is one experiment, the latest on the right, and the bright one is the best |
| **Recent experiments** | The last five with their state or verdict (below the visible part) |

The other areas are **Playground** (single games), **Experiments** (many games, verdicts, comparisons) and **Models & Agents** (models, agents and their strategies).

## Scenarios to try

The [tutorial](docs/TUTORIAL.md) leads through them step by step and says where to look and what you should see.

| Question | Scenario | Language model |
|---|---|---|
| How good is the Fixed Rules player? | [Play against the computer](docs/TUTORIAL.md#scenario-1-play-against-the-computer) | Not needed |
| Can an agent learn Snake from nothing? | [Check whether an agent learns](docs/TUTORIAL.md#scenario-2-check-whether-an-agent-learns) | Not needed |
| What happens during hundreds of games? | [Watch a game during an experiment](docs/TUTORIAL.md#scenario-3-watch-a-game-during-an-experiment) | Not needed |
| Is a small language model better than chance? | [Compare players](docs/TUTORIAL.md#scenario-4-compare-a-language-model-with-other-players) | Not needed, uses samples |
| Why did the agent lose? | [Look into its decisions](docs/TUTORIAL.md#scenario-5-find-out-why-an-agent-lost) | Not needed, uses samples |
| How does my model play? | [Test your own model](docs/TUTORIAL.md#scenario-6-test-your-own-language-model) | Needed |

## Requirements

- Python 3.12 or newer (developed on 3.13) and [uv](https://docs.astral.sh/uv/)
- Node.js 22.22 or newer with npm
- Optionally Ollama, needed only by agents that use an LLM
- Alternatively only Docker (with Compose 2.24 or newer) instead of Python and Node.js

No paid API or cloud account is needed. Internet access is used for installation, for downloading models, and only if you turn on a cloud model yourself.

## Installation and usage

In the project directory:

```bash
make install   # libraries go to backend/.venv and frontend/node_modules
make examples  # optional: adds finished experiments to look at
make run       # builds the web page and starts the application
```

The terminal prints a link with a token, such as `http://127.0.0.1:8000/#token=...`. Open it in your browser. The link is different every time. Stop the application with `Ctrl+C`.

### With Docker

```bash
make docker         # builds the image and starts the application; Ctrl+C stops it
make docker-clean   # removes the container and keeps the data
```

Open the link from the terminal, as above. Python and Node.js are not needed on the computer.

- **Ollama runs outside Docker**, and the application connects to it by itself. On a Mac, containers cannot use the Apple GPU, so a model inside one would be much slower.
- Results are kept in the Docker volume `aigameforge_data`. They are separate from the `data/` directory used by `make run`.
- `docker volume rm aigameforge_data` deletes them for good.
- The Transformers provider is not included in the image.
- On Linux, Ollama has to listen on an address that Docker can reach, not only on `127.0.0.1`. This setup was tried on a Mac only.

Docker takes part of the memory. With 8 GB, `make run` leaves more room for the model.

## Connecting a model

The application works without any model. Only agents that use an LLM need one.

**Ollama (recommended).** On a Mac with [Homebrew](https://brew.sh):

```bash
brew install ollama
brew services start ollama   # runs in the background, also after a restart
ollama pull qwen3:1.7b       # 1.4 GB
make test-model              # plays a trial game with the model
```

To remove the model use `ollama rm qwen3:1.7b`; to stop Ollama use `brew services stop ollama`.

**Other options:**

| Option | How to turn it on |
|---|---|
| Transformers | `make install-transformers` (about 900 MB with PyTorch). `make install` removes it again |
| llama-server | Start it yourself, e.g. `llama-server -m model.gguf --port 8080`, and set `AIGAMEFORGE_LLAMA_SERVER_URL` in `.env` |
| Hugging Face cloud, **paid** | Set `AIGAMEFORGE_HF_TOKEN` and `AIGAMEFORGE_HF_CLOUD_ENABLED=true` in `.env`. The game state is then sent to an external company |

Models downloaded by the application go to `data/models`. Safetensors models work with Transformers; give a GGUF file to `llama-server`.

## Settings and commands

Settings are optional. To change them, copy `.env.example` to `.env`.

| Command | What it does |
|---|---|
| `make examples` | Adds the sample experiments |
| `make kaggle-package` | Packs the program for a [Kaggle notebook](docs/KAGGLE.md) |
| `make dev` | Development mode with live page reload |
| `make check` | All tests and quality checks |
| `make bench` | Measures game speed |
| `make bench-endurance` | Runs the server for a long time and watches its memory |
| `make audit` | Checks libraries for known vulnerabilities |
| `make test-model` | Tests with a real model in Ollama |
| `make bench-model` | Measures a model in all games; choose it with `MODEL=name` |
| `make bench-learning` | Checks whether an agent learns; choose the game with `GAME=name` |
| `make format` | Formats Python code |

**Is port 8000 taken?** Set another one in `.env`, e.g. `AIGAMEFORGE_PORT=8001`. `make dev`, however, needs ports 8000 and 5173.

## Limitations

- Small models play weakly. Qwen3 1.7B is no better than chance in most games here, and its written lessons have not helped so far.
- Learning changes the strategy, never the weights of a language model.
- An interrupted experiment cannot be continued; its finished games stay.
- The application is for one person on one computer.
- Developed on a Mac with 8 GB of memory. The automated tests also pass on Linux. Windows was not tried.
- The page was reviewed only in Chromium, not in Safari or Firefox.
- The paid Hugging Face cloud, `llama-server` and a real model download were tried only with substitutes. They need an account, consent or an extra program.

## How it was made

This project was created with **AI-assisted coding (Claude Code) and a human in the loop at every stage**. A person set the requirements, made the key decisions, checked the results of each stage before the next one started, reviewed the code and ran the tests.

## Documentation

| File | Contents |
|---|---|
| **[docs/TUTORIAL.md](docs/TUTORIAL.md)** | What the screens show and scenarios to try, with pictures |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | All functions, advice on results, terminal, common problems |
| [examples/](examples/README.md) | Sample experiments with real results |
| [docs/KAGGLE.md](docs/KAGGLE.md) | Experiments on a free GPU |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Modules, interfaces, data flow, directories |
| [TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md) | Decisions and the reasons behind them |
| [TESTING.md](TESTING.md) | How the code is tested and learning is measured |
| [SECURITY.md](SECURITY.md) | Threats and protections |
| [CHANGELOG.md](CHANGELOG.md) | History of changes |
| [docs/games/](docs/games/README.md) | Game rules and scoring |
| [docs/agents/](docs/agents/README.md) | Agents and learning |

## License

[MIT](LICENSE). Language models and libraries have their own licenses.
