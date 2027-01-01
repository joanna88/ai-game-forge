"""Measure how a local model copes with the games: valid answers, speed, results.

Example: uv run python benchmarks/llm.py --model qwen3:1.7b --games 5
"""

import argparse
from statistics import mean, median

from aigameforge.agents.llm_agent import LLMAgent
from aigameforge.agents.random_agent import RandomAgent
from aigameforge.composition import build_model_services
from aigameforge.config import Settings
from aigameforge.core.cancel import CancelToken, RunCancelledError
from aigameforge.experiments.runner import MoveEvent, run_episode
from aigameforge.games.registry import create_game, list_games
from aigameforge.llm.base import LLMSettings


def main() -> None:
    """Play short series of games and print a table."""
    parser = argparse.ArgumentParser(description="Measure a local model in all games")
    parser.add_argument("--provider", default="ollama", choices=("ollama", "transformers"))
    parser.add_argument("--model", required=True)
    parser.add_argument("--games", type=int, default=5, help="games of each kind")
    parser.add_argument("--max-moves", type=int, default=40, help="moves after which a game stops")
    args = parser.parse_args()

    hub = build_model_services(Settings()).hub
    agent = LLMAgent(hub.get(args.provider), LLMSettings(model=args.model))
    print(
        f"{'game':<15}{'decisions':>10}{'1st try':>9}{'fallback':>10}"
        f"{'median s':>10}{'max s':>8}{'tokens in/out':>15}{'outcome':>9}{'finished':>10}"
    )
    for spec in list_games():
        moves: list[MoveEvent] = []
        outcomes = []
        for seed in range(args.games):
            cancel = CancelToken()
            seat = seed % spec.players
            played = 0

            def record(
                event: MoveEvent,
                seat: int = seat,
                cancel: CancelToken = cancel,
                moves: list[MoveEvent] = moves,
            ) -> None:
                """Keep the moves of the tested agent and stop a game that lasts too long.

                Args:
                    event: The move with the position before it.
                    seat: Seat of the tested agent.
                    cancel: Cancellation signal of the game.
                    moves: List to which moves are added.
                """
                nonlocal played
                if event.player == seat:
                    moves.append(event)
                played += 1
                if played >= args.max_moves:
                    cancel.cancel()

            players = [agent if p == seat else RandomAgent() for p in range(spec.players)]
            try:
                episode = run_episode(
                    create_game(spec.id), players, seed, cancel=cancel, on_move=record
                )
                outcomes.append(episode.result.outcomes[seat])
            except RunCancelledError:
                pass
        count = len(moves)
        first = sum(not move.decision.errors for move in moves) / count
        fallback = sum(move.decision.fallback for move in moves) / count
        seconds = [move.latency_ms / 1000 for move in moves]
        tokens = (
            f"{mean(move.decision.prompt_tokens or 0 for move in moves):.0f}/"
            f"{mean(move.decision.completion_tokens or 0 for move in moves):.0f}"
        )
        average = f"{mean(outcomes):.2f}" if outcomes else "-"
        print(
            f"{spec.id:<15}{count:>10}{first:>9.0%}{fallback:>10.0%}{median(seconds):>10.2f}"
            f"{max(seconds):>8.2f}{tokens:>15}{average:>9}{len(outcomes):>7}/{args.games}",
            flush=True,
        )
    print("The outcome (0-1) covers finished games only, so compare it with the last column.")


if __name__ == "__main__":
    main()
