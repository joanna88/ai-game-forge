# Changelog

## [Unreleased]

First version.

**Games and agents**
- Five games: Tic Tac Toe, Connect Four, Snake, Treasure Hunt and Asteroid Run. Every game can be replayed from its seed and moves.
- Random, rule-based, LLM and learning agents. A person can play too.
- Learning from results, or through short lessons written by a language model.

**Models**
- Ollama, Hugging Face Transformers, `llama-server` and, optionally, the paid Hugging Face cloud with a spending limit.
- Big models can be compressed to 4 bits and divided between several NVIDIA GPUs (Transformers).
- Downloading models only after showing their size and licence and getting consent.

**Experiments**
- Fast mode without drawing, live view of selected games, a queue, pause and stop.
- A test before and after learning on boards never used for learning, with a verdict based on a 95% confidence interval.
- Comparisons, charts, export and import, work from the terminal.
- Sample experiments with real results, a tutorial with pictures and a Kaggle notebook that explains its result with charts.

**Safety**
- Signing in with a token, access only from the local computer, protection from other web pages.
- A disk reserve, waiting for a model server that disappears, private result files.
