# Architecture

## In short

The application is one Python process (backend) and a page in the browser (frontend). The backend runs games, asks agents for moves, checks them and stores results. The frontend only shows data and sends commands.

The main principles:

- **The agent chooses the move, the game decides whether it is legal.** A model never changes the board directly.
- **The engine knows nothing about the interface.** A game runs the same with and without a viewer.
- **Every game can be replayed** from its seed, configuration and list of moves.

## Components

```mermaid
flowchart TB
    subgraph FE["Browser: React"]
        D[Dashboard]
        P[Playground]
        X[Experiments]
        M["Models & Agents"]
    end
    subgraph BE["Backend: Python"]
        API["API Layer: REST + WebSocket"]
        EXP[Experiment Manager]
        LIVE["Visualization Engine: live events"]
        AG[Agent Engine]
        GE[Game Engine]
        LE[Learning Engine]
        LLM[LLM Provider]
        ME[Metrics Engine]
        DB[Persistence Layer]
    end
    SQL[(SQLite)]
    OLL["Ollama / llama-server"]
    HF["Transformers in process"]
    CLOUD["Hugging Face cloud (optional)"]
    FE <--> API
    API --> EXP
    API --> LIVE
    API --> LLM
    API --> DB
    EXP --> AG
    EXP --> GE
    EXP --> LE
    EXP --> ME
    EXP --> LIVE
    EXP --> DB
    AG --> LE
    AG --> LLM
    LE --> LLM
    DB --> SQL
    LLM --> OLL
    LLM --> HF
    LLM -.-> CLOUD
```

| Module | Package | Responsible for | May import |
|---|---|---|---|
| Shared types | `core` | Types, errors, seeds, cancellation | – |
| Game Engine | `games` | Rules, legality, scoring | `core` |
| LLM Provider | `llm` | Talking to models, model catalogue | `core` |
| Learning Engine | `learning` | Experience, strategies, reflection | `core`, `games`, `llm` |
| Agent Engine | `agents` | Choosing a move | `core`, `games`, `llm`, `learning` |
| Metrics Engine | `metrics` | Statistics and verdicts | `core` |
| Visualization Engine | `live` | Events for viewers | `core` |
| Persistence Layer | `persistence` | Database | `core` |
| Experiment Manager | `experiments` | Running games, queue, modes | all of the above |
| API Layer | `api` | REST, WebSocket, session | all of the above |

Dependencies go one way only, and a test enforces it.

## Course of a single move

```mermaid
sequenceDiagram
    participant R as Episode runner
    participant G as Game
    participant A as Agent
    participant M as Local model
    participant S as Storage and events
    R->>G: observe(player), legal_actions()
    R->>A: decide(observation, legal actions)
    opt the agent uses an LLM
        A->>M: prompt with time and token limits
        M-->>A: text response
        A->>A: validation, retry if needed
    end
    A-->>R: Decision
    R->>G: step(action)
    G->>G: legality check
    G-->>R: rewards, end of game?
    R->>A: feedback(reward)
    R->>S: MoveEvent
```

## Module interfaces

The most important classes in short. Full descriptions are in the code.

### Game

```python
class GameEnvironment(ABC):
    spec: GameSpec                       # id, name, players, rules version and text

    def reset(self, seed: int, config: GameConfig | None = None) -> None: ...
    def current_player(self) -> int: ...
    def legal_actions(self) -> tuple[Action, ...]: ...
    def observe(self, player: int) -> Observation: ...     # only what the player may see
    def step(self, action: Action) -> StepResult: ...      # illegal move -> IllegalActionError
    def render_state(self) -> RenderState: ...             # full state for a viewer
    def result(self) -> GameResult | None: ...             # None while the game is running
    def record(self) -> GameRecord: ...                    # everything needed for a replay
```

- `Action` is a short text from the list of legal moves, e.g. `"4"` or `"up"`.
- `Observation` holds data, a text description for an LLM and a state key for learning.
- `observe` and `render_state` are separate because in Treasure Hunt the viewer sees the treasure and the agent does not.
- `StepResult.rewards`, `GameResult.outcomes` and `GameResult.scores` have one value per player.
- `outcomes` are always between 0 and 1, so the same statistics work for every game. Natural game points are kept separately in `scores`.
- `replay(record)` returns consecutive boards of a recorded game. If the rules have changed since, it raises an error.

### Agent

```python
class Agent(ABC):
    def start_episode(self, context: EpisodeContext) -> None: ...
    def decide(self, observation: Observation, legal: tuple[Action, ...]) -> Decision: ...
    def feedback(self, reward: float) -> None: ...         # after every move in the game
    def end_episode(self, result: GameResult) -> None: ...
```

- `Decision` holds the action, a short reason, codes of failed attempts, whether the move was a fallback, token usage and a response excerpt.
- `feedback` is also called after the opponent's move, because that is when a player may lose.
- A human is an agent too: `decide` waits for a move sent through the API.

### Running a game

```python
def run_episode(game, agents, seed, config=None, *, training=False, cancel=None, on_move=None) -> EpisodeResult
```

One function plays every game. `on_move` receives a full description of each move. `Arena` uses it to store decisions, send events, pause and slow down watched games. All games of experiments and the Playground go through `Arena`. `EpisodeResult` holds the result, the replay record and each player's statistics.

### Model provider

```python
class LLMProvider(ABC):
    id: str                                                # e.g. "ollama"
    is_cloud: bool                                         # whether prompts leave the computer

    def status(self) -> ProviderStatus: ...                # never raises
    def list_models(self) -> list[ModelInfo]: ...
    def generate(self, question: LLMRequest, cancel: CancelToken) -> LLMResponse: ...
    def unload(self, model: str) -> None: ...              # optional
```

The agent does not know which provider works underneath. A request carries the expected JSON shape, but that is only a hint: every response goes through the same validation.

| Provider | Works through | Models come from |
|---|---|---|
| `ollama` | HTTP to Ollama | `ollama pull` |
| `transformers` | Libraries inside the application | Downloads made in the application (safetensors) |
| `llama_server` | HTTP to a server started by the user | The GGUF file given to that server |
| `hf_cloud` | HTTPS to Hugging Face, paid | The online list |

`ModelHub` stands in front of all providers. It lets one question through at a time and unloads the previous local model before another one is used. `composition.py` builds the hub from the settings, so the API and the terminal use the same setup.

### Learning

```python
class TrainableAgent(Agent):
    def strategy(self) -> Strategy: ...                    # an independent copy, stored as JSON
    def revise(self, seed: int, cancel: CancelToken) -> Revision: ...   # after training games
```

```mermaid
flowchart LR
    B["Baseline: test seeds"] --> T["Train: training seeds"]
    T --> R["New strategy"]
    R --> V{"No worse on validation seeds?"}
    V -- yes --> A[Accepted]
    V -- no --> N[Rejected]
    A --> T
    N --> T
    A --> E["Final test: same seeds as baseline"]
    E --> W[Verdict]
```

`LearningRun` runs this protocol for every agent that learns. Every evaluation uses a new agent created from a stored strategy, so nothing can be learned from validation or test games. After a rejection the `value` agent keeps its ratings and trains on, while rejected lessons are dropped.

### Events

```python
class EventBus:
    def publish(self, kind: str, data: Mapping[str, object]) -> None: ...   # never blocks the game
    def subscribe(self) -> Subscription: ...               # a queue of at most 200 events
```

| Event | When |
|---|---|
| `status` | An experiment or game starts, pauses, resumes or ends |
| `progress` | At most 4 times per second, and before every watched game |
| `turn` | A game waits for a person; lists the legal moves |
| `game_started`, `move`, `game_finished` | Only in watched games |

`move` has the same fields as a stored decision plus the board, so the Agent Inspector shows live and stored moves in the same way.

## Fast mode and live mode

Both modes use **the same game code**. They differ only in delay and number of events.

| | Fast mode | Live mode |
|---|---|---|
| Use | E.g. 1000 games for statistics | Watching selected games |
| Delay between moves | None | Chosen by the user, can be changed during the game |
| Events | Aggregated progress, at most 4 per second | Every move |
| Animations | No | Yes |
| Storage | In batches, every 50 games or 2 seconds | The same |

Selected games can be watched in two ways:

1. **Live during an experiment.** Before the start you pick game numbers or "every N-th". During the experiment you can ask to watch the next game. The watched game slows down, the others run fast.
2. **Replay.** Every stored game has its seed, configuration, rules version and list of moves. The backend rebuilds the board from them, so no frames are stored. The model is not asked again.

Every game has its own seed computed from its number, so watching does not change the result. The one exception is the LLM itself: the same model may sometimes answer differently despite the same seed. A replay is always faithful.

The user chooses the **level of detail** to store:

| Level | What is stored |
|---|---|
| `full` (default up to 100 games) | Every decision with details |
| `sampled` (default above 100 games) | Details of live games, every 10th game and all faulty decisions |
| `summary` | Game results and lists of moves only |

The list of moves and the counters (errors, tokens, time) are always stored, so replays and statistics work at every level. Details are the justification, errors, response excerpt, time and tokens. What the agent saw, the legal moves and the rewards are rebuilt by replaying, so they are available for every game.

**Limitation:** fast mode removes drawing and waiting, but it does not speed up the model. For example, assuming 1 second per response:

| Experiment | Questions to the model | Time |
|---|---|---|
| 1000 × Tic Tac Toe, about 4 decisions per game | 4,000 | about 67 minutes |
| 1000 × Snake, about 200 decisions per game | 200,000 | about 56 hours |

That is why the application can estimate the time before the start. It uses earlier experiments with the same model or its recent answers. Without any measurement it says so instead of guessing.

## Concurrency

- FastAPI is asynchronous, and games run in a separate worker thread. A long game does not block the page.
- One experiment and one Playground game run at a time. Up to 50 further experiments wait in a queue kept in the database, so it survives a restart.
- An experiment started from the terminal runs in its own process. The web application sees it but cannot control it.
- When the server of a model disappears, the application waits and asks again, for about half a minute in total. Then the experiment ends with an explanation.
- When a model stays silent in 5 decisions in a row, the experiment ends. Otherwise its result would describe random moves.
- When less than 200 MB of disk space is left, the experiment ends. The reserve lets it record how it ended and lets the user delete old results.
- After a crash the next start marks the unfinished experiment as interrupted. Its finished games stay, but it is not continued.
- Access to the model is locked: one model in memory, answering one question at a time.
- Pause works between moves. Stop also interrupts waiting for a model response.
- Events go to queues of limited length. A slow browser loses events and fetches the current state, but does not slow the game down.

## Docker

```mermaid
flowchart LR
    B[Browser] -->|"127.0.0.1:8000"| A
    subgraph D[Docker]
        A["App container: backend and web page"] --> V[("Volume: aigameforge_data")]
    end
    A -->|host.docker.internal| O["Ollama on the computer, uses the GPU"]
```

There is one container, because the backend serves the built web page itself. The same `.env` works with and without Docker: inside the container the application replaces `127.0.0.1` in the addresses of model servers with the name Docker gives it.

## Running on another computer

An experiment can be started from the terminal, without the web page (`aigameforge run`), and moved to another computer (`aigameforge export`, `aigameforge import`). The notebook `kaggle/ai-game-forge.ipynb` uses this to run the same code on Kaggle (steps: [KAGGLE](docs/KAGGLE.md)):

```mermaid
flowchart LR
    A[Experiment configuration] --> B["Kaggle: GPU and model in a notebook"]
    B --> C[Results package]
    C --> D["Import on your computer"]
    D --> E["Charts, comparisons, replays"]
```

On Kaggle the model runs through the Transformers provider with the PyTorch that Kaggle installed for its GPU. The model comes from the notebook's inputs or, with consent, from Hugging Face. There is no live view there, but every game can be replayed after the import. Imported files are untrusted: every game is replayed and has to give the recorded result.

## Experiment states

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> running
    queued --> cancelled
    running --> paused
    paused --> running
    running --> completed
    running --> failed
    running --> cancelled
    paused --> cancelled
    running --> interrupted: program crash
    paused --> interrupted: program crash
    completed --> [*]
    failed --> [*]
    cancelled --> [*]
    interrupted --> [*]
```

## Data

```mermaid
erDiagram
    EXPERIMENT ||--o{ EPISODE : contains
    EPISODE ||--o{ DECISION : contains
    EXPERIMENT ||--o{ STRATEGY_VERSION : creates
    STRATEGY_VERSION ||--o{ EPISODE : used_in
    EXPERIMENT {
        uuid id
        json config
        string kind
        string name
        string status
        int pid
        string error
        json result
        datetime created_at
        datetime finished_at
    }
    EPISODE {
        int sequence
        string phase
        int number
        int player
        json record
        float outcome
        float score
        string ending
        int moves
        int invalid_attempts
        int fallback_moves
        int prompt_tokens
        int completion_tokens
        float reward
        float decision_ms
        float duration_ms
    }
    DECISION {
        int move
        string reason
        json errors
        bool fallback
        string response_excerpt
        float latency_ms
        int prompt_tokens
        int completion_tokens
    }
    STRATEGY_VERSION {
        uuid id
        uuid parent_id
        int version
        string kind
        string status
        string summary
        float validation_outcome
        json payload
    }
    ACTIVE_MODEL {
        int id
        string provider
        json settings
    }
```

`ACTIVE_MODEL` has a single row: the model chosen as the default. An experiment copies the model name and settings into `EXPERIMENT.config`, so changing the default later does not alter old results.

`EPISODE.record` holds the seed, settings and moves. `DECISION` keeps only what cannot be computed again. There is no separate table with experience: the moves and rewards of training games are rebuilt from these records, so the two can never disagree.

`EXPERIMENT.kind` is `series` (many games without learning), `learning` or `match` (one Playground game). `EXPERIMENT.pid` is the process that runs it.

`EPISODE.phase` is `play`, or in learning experiments `baseline`, `train`, `validation` or `test`. An experiment works on its own copy of a strategy, so it cannot spoil another one. It may start from a strategy of an earlier experiment; `parent_id` then shows where it came from.

## API

| Method and path | Action |
|---|---|
| `GET /api/health` | Whether the application runs (no session needed) |
| `POST /api/session` | Exchange the token for a session (no session needed) |
| `GET /api/session` | Whether the session is valid |
| `GET /api/system` | Version, database status, uptime |
| `GET /api/games`, `GET /api/agents` | Available games and agents |
| `POST /api/matches` | Start a Playground game |
| `GET /api/matches/{id}` | Board, whose turn it is, legal moves |
| `POST /api/matches/{id}/actions` | A human move |
| `POST /api/matches/{id}/control` | Pause, resume, stop, speed |
| `GET, POST /api/experiments` | List and create |
| `POST /api/experiments/estimate` | Time estimate |
| `GET, DELETE /api/experiments/{id}` | Details with metrics; deleting |
| `POST /api/experiments/{id}/control` | Pause, resume, stop, "watch next" |
| `GET /api/experiments/compare` | Comparison |
| `GET /api/experiments/{id}/episodes` | Stored games |
| `GET /api/experiments/{id}/trend` | Averages of consecutive games for charts, about 100 points |
| `GET /api/experiments/{id}/export` | Results as JSON or CSV |
| `GET /api/storage` | Size of the results and free disk space |
| `GET, DELETE /api/storage/old` | Counting and deleting old experiments |
| `GET /api/episodes/{id}/replay` | Replay |
| `GET /api/episodes/{id}/decisions` | Data for Agent Inspector |
| `GET /api/strategies`, `GET /api/strategies/{id}` | Strategy versions; contents and changes since the parent |
| `GET /api/models` | Providers, models, files on disk, active model |
| `PUT /api/models/active` | Choose the default model |
| `POST /api/models/test` | Ask a model for one move and check the answer |
| `POST /api/models/downloads/plan` | Files, size and licence, without downloading |
| `POST /api/models/downloads` | Download exactly what was shown in the plan |
| `GET, DELETE /api/models/downloads` | Progress and cancellation |
| `GET /api/dashboard` | Summary |
| `WS /api/live` | Live events |

The browser only listens on the WebSocket. Commands go through REST, so validation happens in one place.

```mermaid
sequenceDiagram
    participant P as Page
    participant B as Backend
    P->>B: connect to /api/live
    B-->>P: empty message
    P->>B: GET current state
    loop while the page is open
        B-->>P: numbered events, in groups
        opt a number is missing
            P->>B: GET current state
        end
    end
    Note over P,B: After a lost connection the page tries again and starts from the top
```

- Every move carries the whole board, so a page that missed something catches up with the next event.
- A fetched state never replaces a newer one built from events.
- When the backend was restarted, the old session is invalid. The page says so and stops trying.

## User interface

| Area | Contains |
|---|---|
| **Dashboard** | Number of experiments and games, active agents, best result for each game separately, average success, progress chart, recent experiments |
| **Playground** | Choice of game, players and model, live board, human play, replays |
| **Experiments** | Builder with a time estimate, list, progress, charts, comparison, learning verdict |
| **Models & Agents** | Model Manager, agent descriptions, strategy versions and their changes |

Agent Inspector is not a separate screen. It is a panel opened by clicking a move in Playground or Experiments.

Style: dark background, one accent colour, calm gradients, readable typography and short animations. Colour is never the only carrier of information. The application respects the system's reduced motion setting.

## Directory structure

```text
ai-game-forge/
├── backend/
│   ├── pyproject.toml
│   ├── benchmarks/             # measurements of games and models
│   ├── src/aigameforge/
│   │   ├── main.py             # starting the application
│   │   ├── config.py           # settings from .env
│   │   ├── composition.py      # building services from the settings
│   │   ├── cli.py              # experiments from the terminal
│   │   ├── core/
│   │   ├── games/              # base, registry, replay, five games
│   │   ├── agents/             # base, registry, random, rules/, llm, learning, human, mistakes
│   │   ├── llm/                # providers, hub, model files and downloads
│   │   ├── learning/           # value, reflective
│   │   ├── experiments/        # arena, learning protocol, manager, matches, store, transfer
│   │   ├── metrics/            # summary, comparison with a verdict
│   │   ├── live/               # events for viewers
│   │   ├── persistence/        # database, tables, migrations
│   │   └── api/
│   └── tests/                  # unit, contract, integration, security
├── frontend/
│   ├── package.json
│   └── src/
│       ├── api/                # REST and WebSocket client
│       ├── components/         # shared elements
│       ├── games/              # drawing the games
│       ├── charts/             # charts and averaging of points
│       └── features/           # dashboard, playground, experiments, replay, models
├── data/                       # database, models, logs (outside git)
├── docs/                       # user guide, games, agents, Kaggle
├── examples/                   # sample experiments with real results
├── kaggle/                     # notebook for Kaggle
├── scripts/                    # check of the documentation
├── Dockerfile, compose.yaml    # running in Docker
├── .github/workflows/          # automatic checks on GitHub
├── .env.example
└── Makefile
```

## How to add something new

| What | Steps |
|---|---|
| Game | A `GameEnvironment` class, a registry entry, a board component, optionally rules for Fixed Rules |
| Agent | An `Agent` class and a registry entry |
| Provider | An `LLMProvider` class and an entry in `composition.py` |

Random, LLM, LLM + Notes and Score Table play a new game without code changes. Fixed Rules needs rules for the specific game; without them it is not available there. The same applies to LLM + Rules, which needs a function describing what every move leads to (`EFFECTS` in `agents/registry.py`).
