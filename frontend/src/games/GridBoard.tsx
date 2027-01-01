import { motion } from "motion/react";
import type { ReactNode } from "react";

import type { Cell, SnakeState, TreasureState } from "../api/types";
import { boardLabel } from "./Board";

/** Snake and Treasure Hunt: things on a square grid. */
export function GridBoard({ state }: { state: SnakeState | TreasureState }) {
  const { size } = state;
  return (
    <svg
      viewBox={`0 0 ${size * 10} ${size * 10}`}
      role="img"
      aria-label={boardLabel(state)}
      className="block w-full rounded-lg bg-canvas"
    >
      {Array.from({ length: size - 1 }, (_, index) => (
        <path
          key={index}
          d={`M${index * 10 + 10} 0V${size * 10}M0 ${index * 10 + 10}H${size * 10}`}
          stroke="var(--color-raised)"
          strokeWidth={0.3}
        />
      ))}
      {state.obstacles.map((cell) => (
        <At key={cell.join()} cell={cell}>
          <rect x={-4.4} y={-4.4} width={8.8} height={8.8} rx={1.2} fill="#3b465c" />
          <path d="M-4.4 0H4.4M0 -4.4V0" stroke="var(--color-canvas)" strokeWidth={0.5} />
        </At>
      ))}
      {state.game === "snake" ? <Snake state={state} /> : <Treasure state={state} />}
    </svg>
  );
}

/** Places a drawing in the given cell. */
function At({ cell: [row, column], children }: { cell: Cell; children: ReactNode }) {
  return <g transform={`translate(${column * 10 + 5} ${row * 10 + 5})`}>{children}</g>;
}

/** Something that slides to its new cell. */
function Moving({ cell: [row, column], children }: { cell: Cell; children: ReactNode }) {
  const place = { x: column * 10 + 5, y: row * 10 + 5 };
  return (
    <motion.g initial={false} animate={place} transition={{ ease: "linear" }}>
      {children}
    </motion.g>
  );
}

const TURNS: Record<string, number> = { right: 0, down: 90, left: 180, up: -90 };

/** The snake, its food and obstacles. */
function Snake({ state }: { state: SnakeState }) {
  return (
    <>
      <At cell={state.food}>
        <motion.circle
          key={state.food.join()}
          initial={{ scale: 0 }}
          animate={{ scale: 1 }}
          r={3}
          fill="var(--color-series-2)"
        />
        <path d="M0 -3 Q1 -5 2.6 -4.6" stroke="var(--color-series-3)" strokeWidth={0.9} fill="none" />
      </At>
      {state.snake
        .map((cell, index) => (
          <Moving key={index} cell={cell}>
            {index === 0 ? (
              <g transform={`rotate(${TURNS[state.direction] ?? 0})`}>
                <rect x={-4.6} y={-4.6} width={9.2} height={9.2} rx={3} fill="var(--color-accent)" />
                <circle cx={1.6} cy={-1.9} r={0.9} fill="var(--color-canvas)" />
                <circle cx={1.6} cy={1.9} r={0.9} fill="var(--color-canvas)" />
              </g>
            ) : (
              <rect x={-4} y={-4} width={8} height={8} rx={2} fill="var(--color-series-3)" />
            )}
          </Moving>
        ))
        .reverse()}
    </>
  );
}

/** The map with its hidden part, the way walked, coins and the treasure. */
function Treasure({ state }: { state: TreasureState }) {
  const known = new Set(state.known.map((cell) => cell.join()));
  const unknown = Array.from({ length: state.size ** 2 }, (_, index): Cell => [
    Math.floor(index / state.size),
    index % state.size,
  ]).filter((cell) => !known.has(cell.join()));
  return (
    <>
      <path
        d={state.path.map(([r, c], i) => `${i ? "L" : "M"}${c * 10 + 5} ${r * 10 + 5}`).join("")}
        fill="none"
        stroke="var(--color-series-1)"
        strokeOpacity={0.5}
        strokeWidth={1}
        strokeLinejoin="round"
      />
      {state.coins.map((cell) => (
        <At key={cell.join()} cell={cell}>
          <circle r={2.4} fill="var(--color-warn)" />
          <circle r={1.5} fill="none" stroke="var(--color-canvas)" strokeWidth={0.4} />
        </At>
      ))}
      {state.treasure !== null && (
        <At cell={state.treasure}>
          <rect x={-3.6} y={-2.6} width={7.2} height={6} rx={0.8} fill="var(--color-series-2)" />
          <path d="M-3.6 -0.2H3.6" stroke="var(--color-canvas)" strokeWidth={0.6} />
          <rect x={-0.8} y={-0.9} width={1.6} height={1.8} rx={0.3} fill="var(--color-warn)" />
        </At>
      )}
      {/* Unexplored cells: the viewer sees through the fog, the player does not. */}
      {unknown.map((cell) => (
        <At key={cell.join()} cell={cell}>
          <rect x={-5} y={-5} width={10} height={10} fill="var(--color-line)" fillOpacity={0.65} />
        </At>
      ))}
      <Moving cell={state.position}>
        <circle r={3.4} fill="var(--color-accent)" stroke="var(--color-canvas)" strokeWidth={0.6} />
        <circle cx={-1.1} cy={-0.6} r={0.6} fill="var(--color-canvas)" />
        <circle cx={1.1} cy={-0.6} r={0.6} fill="var(--color-canvas)" />
      </Moving>
    </>
  );
}
