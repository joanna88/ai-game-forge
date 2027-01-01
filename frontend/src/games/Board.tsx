import { MotionConfig } from "motion/react";

import type { BoardState, GameId } from "../api/types";
import { GAME_NAMES } from "../format";
import { FlightBoard } from "./FlightBoard";
import { GridBoard } from "./GridBoard";
import { LineBoard } from "./LineBoard";

interface Props {
  state: BoardState;
  /** Time of one move's animation in seconds; keep it below the pause between moves. */
  speed?: number;
  /** Moves a person can make now. */
  legal?: string[];
  onMove?: (action: string) => void;
}

/** The board of any game. New games need a component here. */
export function Board({ state, speed = 0.25, legal = [], onMove }: Props) {
  return (
    <MotionConfig reducedMotion="user" transition={{ duration: speed, ease: "easeOut" }}>
      <div className="mx-auto w-full max-w-md">
        {state.game === "snake" || state.game === "treasure_hunt" ? (
          <GridBoard state={state} />
        ) : state.game === "asteroid_run" ? (
          <FlightBoard state={state} />
        ) : (
          <LineBoard state={state} legal={legal} onMove={onMove} />
        )}
      </div>
    </MotionConfig>
  );
}

/** One line about the state of the game, for everyone and for screen readers. */
export function summary(state: BoardState): string {
  switch (state.game) {
    case "snake":
      return `Food ${state.score} of ${state.target}`;
    case "treasure_hunt":
      return `Coins ${state.collected}, moves left ${state.moves_left}`;
    case "asteroid_run":
      return `Row ${state.row} of ${state.target}, shots ${state.shots} of ${state.max_shots}`;
    default:
      return state.finished ? "Finished" : `Player ${state.player + 1} to move`;
  }
}

/** Description of a board for screen readers. */
export const boardLabel = (state: BoardState) =>
  `${GAME_NAMES[state.game]} board after ${state.moves} moves. ${summary(state)}.`;

/** Marks of players in two-player games. */
export function playerMark(game: GameId, player: number): string {
  if (game === "tic_tac_toe") return player === 0 ? "✕" : "◯";
  if (game === "connect_four") return player === 0 ? "● blue" : "◎ orange";
  return "";
}
