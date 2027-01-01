# Experiments on Kaggle

Kaggle offers free notebooks with a GPU. There you can use a bigger model than a laptop can hold and then study the results on your own computer.

> **Note:** the notebook was run on Kaggle from start to finish on 2027-01-01, with the program imported from GitHub, Qwen 3 1.7B attached from Kaggle and a T4 GPU. The experiment in Tic Tac Toe took about 40 minutes ([result](agents/README.md#the-reflective-variant)). Kaggle changes its environment from time to time, so start with the trial.

## Steps

1. On [kaggle.com](https://www.kaggle.com) create a dataset from the link `https://github.com/joanna88/ai-game-forge`. The list of files should contain `backend/pyproject.toml`.
2. To use your own changed copy instead, pack it in the project directory and create a **private** dataset from the file:

   ```bash
   make kaggle-package      # creates data/ai-game-forge-kaggle.zip
   ```

   The file contains only the program: no results, settings or tokens.
3. Create a notebook and import `kaggle/ai-game-forge.ipynb` (*File → Import Notebook*).
4. In the panel on the right:
   - *Add Input*: your dataset,
   - *Add Input*: a model in the Transformers format, **or** later agree to a download from Hugging Face,
   - accelerator **GPU T4 x2**, not P100, which current PyTorch does not support,
   - *Internet on*. Kaggle may ask you to confirm your phone number.
5. Run all cells. The first run is a short trial of a few games, because `QUICK_TRIAL` is on. When it works, set `QUICK_TRIAL = False` in the first code cell and run the notebook again for a real answer.
6. Download `results-….json` from *Output* and import it:

   ```bash
   uv run --project backend aigameforge import results-IDENTIFIER.json
   ```

The notebook explains every step and ends with charts, the verdict in plain words, the notes written by the model and the last moves of one game.

After the import the experiment also appears in the web page with its verdict, charts and replays.

## Good to know

- **A model is downloaded only when you allow it.** Step 3 prints the size and licence. To agree, set `AGREE_TO_DOWNLOAD = True`.
- **Limits.** Kaggle limits the length of a session and the GPU hours per week. The notebook stops the experiment after `MAX_HOURS` and saves the finished games. An interrupted experiment has no verdict and cannot be continued.
- **The trial has no value as a result.** Five test games are far too few for a verdict; use at least 100.
- A model that fits on one GPU uses only that one, because the application asks one question at a time. A bigger one is divided between both.
- Big models, from about 14B to 31B, need `FOUR_BIT = True` in the settings. They are compressed while loading and are slow, so plan fewer games. **This option has not been tried with a real big model yet.**
- The same model may play differently than in Ollama: the version there is compressed (quantized), the one on Kaggle usually is not.
- PyTorch comes from Kaggle and has to be version 2.11 or newer. The installation cell prints the version and whether the GPU is visible.
- The import checks the file: every game is replayed and has to give the recorded result.
