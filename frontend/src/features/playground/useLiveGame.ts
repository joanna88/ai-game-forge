import { useReducer } from "react";

import { useLive } from "../../api/live";
import type { BoardState, LiveEvent, LastEvent, LiveView, MoveMade } from "../../api/types";

/** Whether the latest event is a move, not the start or the end of a game. */
export const isMove = (event: LastEvent | null): event is MoveMade =>
  event !== null && "action" in event;

/** A person's turn: their seat and the moves they can make. */
export interface Turn {
  seat: number;
  legal: string[];
}

interface Watched {
  board: BoardState | null;
  last: LastEvent | null;
  moves: MoveMade[];
  turn: Turn | null;
}

const NOTHING: Watched = { board: null, last: null, moves: [], turn: null };

/** Applies an event about a watched game. */
export function follow(old: Watched, event: LiveEvent): Watched {
  switch (event.kind) {
    case "game_started":
      return { board: event.data.state, last: event.data, moves: [], turn: null };
    case "move": {
      const same = old.last?.game === event.data.game;
      return {
        board: event.data.state,
        last: event.data,
        moves: same ? [...old.moves, event.data] : [event.data],
        turn: null,
      };
    }
    case "game_finished":
      return { ...old, last: event.data, turn: null };
    case "turn":
      return { ...old, turn: event.data };
    default:
      return old;
  }
}

/** Whether a fetched picture of the game is newer than the one built from events. */
export function isNewer(fetched: LiveView, seen: Watched): boolean {
  if (seen.board === null || seen.last === null) return true;
  if (fetched.last.game !== seen.last.game) return fetched.last.game > seen.last.game;
  return fetched.state.moves > seen.board.moves;
}

interface Options {
  /** Latest state fetched from the backend. */
  fetched: LiveView | null;
  /** Fetches the state again: the game changed status or events were lost. */
  refresh: () => void;
  onEvent?: (event: LiveEvent) => void;
}

/**
 * Follows the watched game of an experiment or of the Playground. Events give the moves
 * at once; the fetched state fills in what happened before or while disconnected.
 */
export function useLiveGame(id: string, { fetched, refresh, onEvent }: Options): Watched {
  const [seen, apply] = useReducer(follow, NOTHING);
  useLive({
    event: (event) => {
      if (event.data.experiment_id !== id) return;
      apply(event);
      // Without the board it is not known which move this turn is for.
      if (event.kind === "status" || (event.kind === "turn" && seen.board === null)) refresh();
      onEvent?.(event);
    },
    sync: refresh,
  });
  if (fetched !== null && isNewer(fetched, seen)) {
    const same = fetched.last.game === seen.last?.game;
    return { board: fetched.state, last: fetched.last, moves: same ? seen.moves : [], turn: null };
  }
  return seen;
}
