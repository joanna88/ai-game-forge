import { useEffect, useRef } from "react";

import type { DecisionView, GameId } from "../../api/types";
import { actionName, signed } from "../../format";
import { playerMark } from "../../games/Board";

interface Props {
  game: GameId;
  moves: DecisionView[];
  selected: number | null;
  onSelect: (move: number) => void;
}

/** Moves of a game; choosing one opens it in the Agent Inspector. */
export function MoveList({ game, moves, selected, onSelect }: Props) {
  const list = useRef<HTMLOListElement>(null);
  const shown = selected ?? moves.at(-1)?.move;
  useEffect(() => {
    // Scrolls only the list, never the whole page.
    const item = list.current?.querySelector<HTMLElement>(`[data-move="${shown}"]`);
    if (item && list.current) list.current.scrollTop = item.offsetTop - 80;
  }, [shown]);
  return (
    <ol ref={list} aria-label="Moves" className="relative max-h-72 overflow-auto text-sm">
      {moves.map((item) => (
        <li key={item.move} data-move={item.move}>
          <button
            type="button"
            aria-pressed={item.move === selected}
            onClick={() => onSelect(item.move)}
            className={`flex w-full items-baseline gap-3 rounded-md px-2 py-1 text-left hover:bg-raised ${
              item.move === selected ? "bg-raised text-accent" : ""
            }`}
          >
            <span className="w-8 shrink-0 text-right text-muted tabular-nums">{item.move}</span>
            <span className="min-w-0 flex-1 truncate">
              {playerMark(game, item.player)} {actionName(game, item.action)}
              {item.fallback && <span className="text-warn"> (random fallback)</span>}
            </span>
            <span className="text-muted tabular-nums">{signed(item.rewards[item.player] ?? 0)}</span>
          </button>
        </li>
      ))}
    </ol>
  );
}
