import { motion } from "motion/react";

import type { LineState } from "../api/types";
import { actionName } from "../format";
import { boardLabel } from "./Board";

interface Props {
  state: LineState;
  legal: string[];
  onMove: ((action: string) => void) | undefined;
}

const COLORS = ["var(--color-series-1)", "var(--color-series-2)"];

/** Tic Tac Toe and Connect Four. A person plays with buttons laid over the drawing. */
export function LineBoard({ state, legal, onMove }: Props) {
  const rows = state.board.length;
  const columns = state.board[0]?.length ?? 0;
  const drops = state.game === "connect_four";
  const lastRow = drops
    ? state.board.findIndex((row) => (row[Number(state.last_action)] ?? -1) >= 0)
    : Math.floor(Number(state.last_action) / columns);
  const lastColumn = Number(state.last_action) % columns;
  const wins = (row: number, column: number) =>
    state.winning_line.some(([r, c]) => r === row && c === column);

  return (
    <div className="relative">
      <svg
        viewBox={`0 0 ${columns * 10} ${rows * 10}`}
        role="img"
        aria-label={boardLabel(state)}
        className="block w-full rounded-lg bg-raised"
      >
        {state.board.flatMap((row, r) =>
          row.map((player, c) => {
            const last = state.last_action !== null && r === lastRow && c === lastColumn;
            return (
              <g key={`${r}-${c}`} transform={`translate(${c * 10 + 5} ${r * 10 + 5})`}>
                {drops ? (
                  <circle r={4.1} fill="var(--color-canvas)" />
                ) : (
                  <rect x={-4.6} y={-4.6} width={9.2} height={9.2} rx={1} fill="var(--color-canvas)" />
                )}
                {/* A new key per player: a free cell and a taken one are different things. */}
                {player >= 0 &&
                  (drops ? (
                    <Disc key={player} player={player} row={r} />
                  ) : (
                    <Mark key={player} player={player} />
                  ))}
                {(last || wins(r, c)) && (
                  <circle
                    r={4.4}
                    fill="none"
                    stroke={wins(r, c) ? "var(--color-accent)" : "var(--color-muted)"}
                    strokeWidth={wins(r, c) ? 0.7 : 0.3}
                  />
                )}
              </g>
            );
          }),
        )}
      </svg>
      {legal.length > 0 && onMove !== undefined && (
        <div
          role="group"
          aria-label="Your move"
          className="absolute inset-0 grid"
          style={{ gridTemplateColumns: `repeat(${columns}, 1fr)` }}
        >
          {Array.from({ length: drops ? columns : rows * columns }, (_, index) => (
            <button
              key={index}
              type="button"
              disabled={!legal.includes(String(index))}
              aria-label={`Play ${actionName(state.game, String(index))}`}
              onClick={() => onMove(String(index))}
              className="rounded-md enabled:hover:bg-accent/15"
            />
          ))}
        </div>
      )}
    </div>
  );
}

/** A cross or a circle. */
function Mark({ player }: { player: number }) {
  const line = {
    fill: "none",
    stroke: COLORS[player],
    strokeWidth: 1.1,
    strokeLinecap: "round" as const,
    initial: { pathLength: 0 },
    animate: { pathLength: 1 },
  };
  return player === 0 ? (
    <>
      <motion.path d="M-2.4 -2.4 L2.4 2.4" {...line} />
      <motion.path d="M2.4 -2.4 L-2.4 2.4" {...line} />
    </>
  ) : (
    <motion.path d="M0 -2.6 A2.6 2.6 0 1 1 -0.01 -2.6" {...line} />
  );
}

/** A falling disc. The second player's has a ring, so colour is not the only difference. */
function Disc({ player, row }: { player: number; row: number }) {
  return (
    <motion.g initial={{ y: -(row + 1) * 10 }} animate={{ y: 0 }} transition={{ ease: "easeIn" }}>
      <circle r={4.1} fill={COLORS[player]} />
      {player === 1 && <circle r={2.3} fill="none" stroke="var(--color-canvas)" strokeWidth={0.8} />}
    </motion.g>
  );
}
