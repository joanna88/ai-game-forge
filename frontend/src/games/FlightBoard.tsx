import { AnimatePresence, motion } from "motion/react";
import type { ReactNode } from "react";

import type { Cell, FlightState } from "../api/types";
import { boardLabel } from "./Board";

/** Centre of a row or column in the drawing, where a cell is 10 units wide. */
const middle = (index: number) => index * 10 + 5;
/** Fixed places of stars, so that they do not jump between moves. */
const STARS = Array.from({ length: 28 }, (_, i) => ({ x: (i * 37) % 80, y: (i * 53) % 80, r: 0.2 + (i % 3) * 0.12 }));

/** Asteroid Run: the ship stays at the bottom, everything else flies towards it. */
export function FlightBoard({ state }: { state: FlightState }) {
  const { size, ship, asteroids, wrecks, hit, row, target } = state;
  const [shipRow, shipColumn] = ship;
  const crashed = state.finished && [...asteroids, ...wrecks].some((cell) => cell.join() === ship.join());
  // The row where the target is reached, when it is already in sight.
  const finish = shipRow - (target - row);
  return (
    <svg
      viewBox={`0 0 ${size * 10} ${size * 10}`}
      role="img"
      aria-label={boardLabel(state)}
      className="block w-full rounded-lg bg-canvas"
    >
      {STARS.map(({ x, y, r }) => (
        <circle key={`${x}-${y}`} cx={x} cy={y} r={r} fill="var(--color-muted)" />
      ))}
      {finish >= 0 && (
        <Falling row={finish} column={0}>
          <path d={`M-5 -5H${size * 10}`} stroke="var(--color-accent)" strokeWidth={0.6} strokeDasharray="2 1.5" />
        </Falling>
      )}
      {/* The number of the row on the course tells one obstacle from another as they fall. */}
      {asteroids.map(([r, c]) => (
        <Falling key={`a${row - r}-${c}`} row={r} column={c}>
          <path
            d="M-3.6 -1.4L-1.6 -3.8L1.8 -3.4L3.9 -0.8L3.2 2.6L0.4 3.9L-2.9 3Z"
            fill="#7c6a58"
            stroke="#a08a72"
            strokeWidth={0.5}
            strokeLinejoin="round"
          />
          <circle cx={-0.9} cy={-0.8} r={0.9} fill="#5d4f42" />
          <circle cx={1.5} cy={1.2} r={0.6} fill="#5d4f42" />
        </Falling>
      ))}
      {wrecks.map(([r, c]) => (
        <Falling key={`w${row - r}-${c}`} row={r} column={c}>
          <rect x={-4} y={-4} width={8} height={8} rx={0.8} fill="#3b465c" stroke="var(--color-muted)" strokeWidth={0.5} />
          <path d="M-4 -4L4 4M4 -4L-4 4" stroke="var(--color-muted)" strokeWidth={0.5} />
        </Falling>
      ))}
      <AnimatePresence>
        {state.last_action === "shoot" && <Shot key={state.moves} state={state} />}
      </AnimatePresence>
      <motion.g
        initial={false}
        animate={{ x: middle(shipColumn), y: middle(shipRow) }}
        transition={{ ease: "linear" }}
      >
        <path d="M-1.2 3.2L0 4.9L1.2 3.2Z" fill="var(--color-warn)" />
        <path
          d="M0 -4.4L1.7 0.4L4 2.8L1.3 3.4H-1.3L-4 2.8L-1.7 0.4Z"
          fill={crashed ? "var(--color-danger)" : "var(--color-accent)"}
          stroke="var(--color-canvas)"
          strokeWidth={0.5}
        />
        <circle cy={-0.6} r={0.9} fill="var(--color-canvas)" />
        {crashed && <path d="M-4 -4L4 4M4 -4L-4 4" stroke="var(--color-danger)" strokeWidth={1} />}
      </motion.g>
      {hit && state.last_action === "shoot" && <Burst key={`b${state.moves}`} cell={hit} />}
    </svg>
  );
}

/** Something that comes from the row above. */
function Falling({ row, column, children }: { row: number; column: number; children: ReactNode }) {
  return (
    <motion.g
      initial={{ x: middle(column), y: middle(row - 1) }}
      animate={{ x: middle(column), y: middle(row) }}
      transition={{ ease: "linear" }}
    >
      {children}
    </motion.g>
  );
}

/** The trace of a shot: up to the asteroid, the wreck that stopped it, or the edge. */
function Shot({ state: { ship, hit, wrecks } }: { state: FlightState }) {
  const [shipRow, column] = ship;
  const wreck = Math.max(-1, ...wrecks.filter(([r, c]) => c === column && r < shipRow).map(([r]) => r));
  const end = hit ? middle(hit[0]) : wreck < 0 ? 0 : middle(wreck) + 4;
  return (
    <motion.path
      d={`M${middle(column)} ${middle(shipRow) - 4}V${end}`}
      stroke="var(--color-warn)"
      strokeWidth={0.8}
      strokeLinecap="round"
      initial={{ opacity: 1 }}
      animate={{ opacity: 0.25 }}
      exit={{ opacity: 0 }}
    />
  );
}

/** An explosion in place of a destroyed asteroid. */
function Burst({ cell: [row, column] }: { cell: Cell }) {
  return (
    <motion.circle
      cx={middle(column)}
      cy={middle(row)}
      r={4.5}
      fill="none"
      stroke="var(--color-warn)"
      strokeWidth={0.8}
      strokeDasharray="1.6 1.2"
      initial={{ scale: 0.2, opacity: 1 }}
      animate={{ scale: 1, opacity: 0.35 }}
    />
  );
}
