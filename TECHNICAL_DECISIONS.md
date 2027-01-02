# Technical decisions

Why the project is built the way it is, and what each choice costs. Transformers and PyTorch are an optional installation.

## Development environment

All measurements in the documentation come from a Mac with Apple A18 Pro, 6 cores and **8 GB of memory**, with Python 3.13, Node.js 26 and Ollama 0.40.26.

## Chosen versions

| Backend | Version | Frontend | Version |
|---|---|---|---|
| FastAPI | 0.170.3 | React | 19.3.1 |
| Uvicorn | 0.58.0 | Vite | 8.4.6 |
| Pydantic | 2.14.4 | TypeScript | **6.0.3** |
| pydantic-settings | 2.16.4 | Tailwind CSS | 4.3.5 |
| SQLAlchemy | 2.1.10 | Recharts | 3.11.3 |
| Alembic | 1.20.1 | Motion | 15.0.3 |
| httpx2 | 2.18.4 | React Router | 8.5.5 |
| websockets | 17.4 | Vitest | 5.1.2 |
| Pytest | 9.2.0 | ESLint | 10.17.0 |
| Ruff | 0.17.8 | typescript-eslint | 8.79.0 |
| MyPy | 2.5.0 | | |
| *Optional:* Transformers | 5.27.1 | | |
| *Optional:* PyTorch | 2.16.0 | | |

Exact versions are recorded in `uv.lock` and `package-lock.json`.

## Decisions

### TD-01: Python 3.13, supported from 3.12
All dependencies have ready packages for it. Version 3.12 is supported because many computers and Kaggle still use it.

### TD-02: TypeScript 6.0 instead of 7
The latest is TypeScript 7.1.2, but `typescript-eslint` 8.79 supports versions below 6.1. Working linting was considered more important than the newest version.

### TD-03: Motion instead of the framer-motion package
Motion is the current name of the Framer Motion library. Both packages have the same version, so the newer name is used.

### TD-04: One process, no task queue or Redis
This is a local application for one person. Separate services would complicate installation without real benefit. **Cost:** restarting the program interrupts an experiment, which then gets the `interrupted` status.

### TD-05: Synchronous games in a separate thread
Game and agent code is simpler without `async`, and Transformers is synchronous anyway. **Cost:** games in pure Python will not use several cores. This has not been a problem: 1000 games take seconds, and a model is far slower than the games.

### TD-06: One engine for fast and live mode
Two implementations could give different results. Pace and events are therefore an addition to a shared game loop, and a test compares the modes.

### TD-07: Replays from the list of moves, not from frames
A seed and a list of moves take little space and are enough to rebuild a game. **Cost:** a rule change could break old replays. The rules version is therefore stored, and a mismatch shows a message instead of a wrong replay.

### TD-08: Ollama as the main provider
It supports quantised models, manages memory, can enforce JSON output and reports token counts. Transformers is optional, because it needs PyTorch and usually larger model files. `llama-server` is the third option, for the user's own GGUF files. The user starts it; the application does not launch programs.

### TD-09: Small models
The system and the browser need memory too, so a model gets only part of the 8 GB. Candidates (Apache 2.0 licence, no access restrictions):

| Model | GGUF file | Initial assessment |
|---|---|---|
| Qwen3 0.6B, Q8 | 0.64 GB | Quick technical trials |
| **Qwen3 1.7B, Q4_K_M** (`qwen3:1.7b` in Ollama) | 1.36 GB | Default |
| Qwen3 4B, Q4_K_M | 2.50 GB | Upper limit, with other programs closed |

Only Qwen3 1.7B was measured: it always answered in the right format, in about 1–1.5 s, but it plays weakly ([results](docs/agents/README.md#measurements-with-a-real-model)). It stays the default because it is fast and fits in memory. A larger model may play better; that is a question for an experiment.

### TD-10: Two kinds of learning
- Score Table (`score_table`) learns statistically which moves give good results. It works without an LLM and makes it possible to verify the whole system.
- LLM + Notes (`llm_notes`) asks an LLM for lessons after games and adds them to later prompts.

**Neither changes the model's weights.** With only the second variant, a bug in the system could not be told apart from the weakness of a small model.

### TD-11: Invalid model moves
The model gets up to two retries with information about the error. Then the game uses a random legal move marked as a fallback. The share of such moves is always shown with the result; otherwise the model would be credited with the successes of chance. Alternatively the agent can be set to forfeit the game.

### TD-12: Judging learning on new seeds
The strategy is compared before and after on the same seeds, never seen in training. An "improved" verdict requires the whole 95% confidence interval of the difference to be above zero. Details are in [TESTING.md](TESTING.md).

### TD-13: A local session even on a single computer
Any open web page can try to send requests to `localhost`. A token and an origin check prevent it. Details are in [SECURITY.md](SECURITY.md).

### TD-14: SQLite in WAL mode
It needs no installation and allows reading while writing. Results are stored in batches so that fast mode does not wait for the disk after every move.

### TD-15: Libraries left out on purpose
| Not added | Used instead |
|---|---|
| LangChain and similar | A small custom provider interface |
| Gymnasium | A custom interface with two players and hidden information |
| Celery, Redis | A worker thread and a queue in the database |
| Redux | React state |
| NumPy in the core | The standard library |
| huggingface-hub | A small custom downloader (TD-24) |

### TD-16: Hugging Face cloud as an option
A computer with 8 GB of memory cannot hold large models, so they are available only remotely. The cloud provider is off by default. It needs a token in `.env`, shows an estimated cost and stops an experiment when the spending limit is reached. The inference provider is fixed and stored with the result, because switching it automatically would distort comparisons. **Cost:** token fees, dependence on the internet and lower repeatability. According to the price list checked on 2026-12-29, a free account has no starting credits.

### TD-17: Kaggle as a place to run, not as a provider
Kaggle offers notebooks with a GPU, not a permanent model API. Instead of tunnelling from the application to a notebook, the whole experiment runs there and the results are moved. This is simpler and does not expose the application to the internet. GPU limits and session length change, so the notebook has its own time limit (`MAX_HOURS`) instead of relying on published values.

### TD-18: httpx2 instead of httpx
Starlette considers `httpx` deprecated for tests and recommends `httpx2`, maintained by the Pydantic team. It also talks to model providers, so two similar libraries are not needed.

### TD-19: Swagger documentation turned off
FastAPI's Swagger page loads scripts from the internet, which conflicts with the local nature of the application and the CSP policy. API addresses are described in [ARCHITECTURE.md](ARCHITECTURE.md#api).

### TD-20: The whole project in English
The interface, documentation, code comments and prompts share one language, so that anyone can read all of it. The documentation check reports Polish letters, which could slip in from the author's notes.

### TD-21: Rules fingerprint in tests
A test compares the course of 60 games of each kind with a stored digest. It detects an unintended rule change that would break replays. **Cost:** after an intended change the rules version must be raised and a new digest stored.

### TD-22: A model that is down stops the game
When the model gives a wrong answer, the agent plays a fallback move. When the model is not running at all, the game is interrupted. Otherwise 1000 games of random moves would look like the model's result.

### TD-23: The model does not see its own earlier justifications
The prompt contains only game data: the state, legal moves, and the agent's recent moves with rewards. Text written by the model does not return to it, so a wrong or hostile sentence cannot reinforce itself. Lessons of LLM + Notes are a controlled exception.

### TD-24: A custom downloader instead of huggingface-hub
Downloading models requires a size preview, consent bound to an exact version, an allow-list of files, cancellation and checksum verification. This takes only a few HTTP requests, which avoids another dependency and keeps every check in one tested place. **Cost:** an interrupted download starts again from the beginning, and models split into subdirectories are not supported.

### TD-25: A time limit that covers the whole request
The usual HTTP timeout measures the gap between pieces of data, so a slow server could hold a game forever. The total time is limited instead, and cancellation is checked while waiting.

### TD-26: Ollama and `llama-server` only on the local computer
The addresses of Ollama and `llama-server` must point to the local computer. Otherwise prompts could leave it without the user noticing. **Cost:** Ollama on another computer at home will not work.

### TD-27: Model "thinking" is turned off
Qwen3 can write a long reasoning before the answer. This is turned off, because it multiplies the time of every move. **Limitation:** some cloud models always reason first. With the default limit of 200 tokens they may give no answer; the limit then has to be raised, which costs more.

### TD-28: One container, with Ollama outside it
The backend serves the web page, so a second container would add configuration without any benefit. Ollama stays on the computer: containers on a Mac have no access to the Apple GPU, and Docker gets only a part of the memory. **Cost:** Ollama has to be installed separately. A separate Ollama container makes sense on Linux with an NVIDIA card, but it was not built, because it could not be tested here.

### TD-29: Experience is rebuilt from stored games
Every game is stored with its seed and moves. Decisions and rewards are read back by replaying it, and a test confirms that learning from them gives exactly the same strategy. This avoids a large second copy of the same data. **Cost:** after a change of game rules old experience cannot be read; stored strategies for the old rules are refused as well.

### TD-30: What happens after a rejected strategy
A strategy is accepted when its average on validation seeds is not lower than that of the current one. When a rejection also discarded the training behind it, the `value` agent kept starting over in Connect Four and never learned. Ratings of moves are collected facts, so `value` now trains on, while games are still played with the best accepted version. Lessons written by a model are only proposals, so rejected ones are dropped.

### TD-31: A custom bootstrap
The confidence interval is a few lines on top of the standard library, so NumPy and SciPy are not needed. The randomness is fixed, so the same data always gives the same verdict.

### TD-32: One code path for fast and live games
`Arena` plays every game. A watched game differs only by waiting after moves and sending events, so a test can confirm that both modes give identical games. A separate fast engine could drift away from the one people watch.

### TD-33: Decisions store only what cannot be computed again
The observation, legal moves and rewards come from replaying the game. The database keeps the justification, errors, response excerpt, time and tokens. This makes 1000 games small and fast to store. **Cost:** decisions of games played under older rules cannot be shown.

### TD-34: A series uses the test seeds
A series with the same seed is played on the same boards as the final test of a learning experiment, so a stored strategy, a model and a simple agent can be compared fairly. A comparison is refused when the game, difficulty, opponent or seed differ. **Cost:** repeating the seed repeats the boards; use another seed for an independent check.

### TD-35: A queue in the database and one worker thread
Experiments share one model and one computer, so running them in parallel would not help. A table and a thread are enough; Celery or Redis would add a server to maintain. Every experiment remembers its process number, so after a crash only abandoned ones are marked as interrupted. **Limitation:** interrupted experiments are not continued.

### TD-36: The estimate never asks the model
Asking would cost time, and money in the cloud, before the user agreed to anything. The estimate uses stored games or recent answers, and leaves out answers that included loading the model. For agents without a model it plays up to 20 trial games. It is a rough value: games of a model may be longer or shorter than random ones.

### TD-37: Keeping the computer awake with caffeinate
A measurement stops when the computer falls asleep. During an experiment the application runs the system program `caffeinate`, which needs no library and ends together with the application. **Limitation:** it works on macOS outside Docker only, and not with a closed lid.

### TD-38: Events are signals, the backend holds the state
The page can always rebuild itself from REST. Events only make it faster. This is why a slow browser may lose events, and why reconnecting needs no memory of what was sent. **Cost:** a few extra requests.

### TD-39: Boards as SVG drawn by custom components
SVG scales to every screen, works with keyboard buttons and needs no game engine such as Phaser. Motion animates single elements. **Cost:** a new game needs its own drawing.

### TD-40: No state library in the frontend
Data comes from the backend, so two small hooks are enough: one loads data, the other listens to events. Redux or TanStack Query would repeat what the backend already does. Recharts uses Redux inside, which does not affect the rest of the code.

### TD-41: Types of the page are checked by a backend test
TypeScript types are written by hand and compared with the Pydantic models by `test_frontend_types.py`: names of fields and whether they can be empty. A generator would add a tool and a generated file. **Limitation:** the test does not compare exact types such as number and text.

### TD-42: Charts average neighbouring games
One game has an outcome such as 0 or 1, so a chart of single games shows only noise. Each point covers at least 10 games when there are that many, and never mixes phases or rounds. The caption says so, and the same numbers are available as a table.

### TD-43: A clock in Snake only for people
For agents the game waits for a decision, so a slow model is not punished. For a person the page runs a clock: without a key the snake goes straight. The rules in the backend stay the same, and such games can be replayed like others.

### TD-44: Old results are deleted only by the user
The application shows how much space the results take and deletes those older than a chosen number of days, after showing how many there are. Deleting by itself could destroy the only copy of an experiment. The database file is then shrunk, unless something is running.

### TD-45: A disk reserve instead of handling errors everywhere
SQLite needs free space even to delete data, so a completely full disk would leave no way out. Games are no longer stored when less than 200 MB is left. Space freed inside the database file counts as free. **Limitation:** another program can still fill the disk completely; the end of the experiment is then recorded when space appears again, or at the next start.

### TD-46: Waiting for a model server, but not for ever
A restart of Ollama should not waste an experiment that has run for hours, so the application asks again after 2, 8 and 20 seconds. Errors that will not pass, such as a missing model, end it at once. **Cost:** the time of such a decision includes the waiting.

### TD-47: Export piece by piece, import as a whole
An export is written while it is read from the database, so it needs little memory. An import has to be checked before anything is stored, so the whole file is in memory: about eight times its size. This is why the limit is 250 MB. A new file format could remove the limit, but would not help typical experiments.

### TD-48: PyTorch from Kaggle, the rest from the lock file
PyTorch must match the GPU driver, which only Kaggle knows. The notebook therefore keeps Kaggle's PyTorch and installs the other libraries in the versions locked in this project. **Limitation:** the version of PyTorch may differ from the tested one. The notebook prints it.

### TD-49: The notebook downloads the program from GitHub
The notebook needs the code of this project. A dataset has to be updated by hand, and an old one once failed with a new notebook. The newest code is therefore downloaded from the repository, and its version is printed. Alternatively, `make kaggle-package` packs only the program, without results and settings. It also works for a private copy with your own changes.

### TD-53: Big models in 4 bits, divided between GPUs
A 31B model needs about 62 GB with 16-bit weights, while Kaggle offers two GPUs with 16 GB each. With `AIGAMEFORGE_TRANSFORMERS_4BIT` the weights are compressed by bitsandbytes while loading, and accelerate divides the model between the GPUs. Both libraries work only with NVIDIA cards here, so only the notebook installs them. A model is never moved partly to ordinary memory: this would be too slow to play, so an error is reported instead. **Limitation:** compression may lower the quality of answers.

### TD-50: Samples are ordinary exported experiments
The files in `examples/` are real results that go through the same import as any other file, with every game replayed. A ready database would be faster to add, but could not be checked and would mix with the user's own results. **Cost:** a change of game rules requires making the samples again; a test reports it.

### TD-51: Columns instead of a line on the Dashboard
Successive experiments often use different agents. A line between them looked like one player getting better or worse, so each experiment is a separate column.

### TD-52: Courses of Asteroid Run can always be finished
A course drawn completely at random could be impossible, and a loss would then say nothing about the player. The generator therefore first draws a hidden way and puts obstacles around it. The way needs a shot only at barriers, which are far enough apart for the gun to recharge. A test follows 600 courses to the end. The whole course is drawn at the start, so it does not depend on what the player does.

### TD-54: Names of agents say where a move comes from
The earlier names, such as `learning_value` and `learning_reflective`, described the algorithm and were hard to tell apart. Now the name says what decides: Fixed Rules, LLM, LLM + Notes, Score Table. The database is updated at the next start, and files with the earlier identifiers can still be imported. **Cost:** a small table of old identifiers stays in the code.
