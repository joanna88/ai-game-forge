import { useEffect, useEffectEvent, useState } from "react";

import type { GameId } from "../../api/types";
import { Button, Select } from "../../components/ui";

const LEFT = { key: "ArrowLeft", action: "left", label: "Go left", mark: "←", place: "col-start-1 row-start-2" };
const RIGHT = { key: "ArrowRight", action: "right", label: "Go right", mark: "→", place: "col-start-3 row-start-2" };
const ARROWS = [
  { key: "ArrowUp", action: "up", label: "Go up", mark: "↑", place: "col-start-2" },
  LEFT,
  { key: "ArrowDown", action: "down", label: "Go down", mark: "↓", place: "col-start-2 row-start-2" },
  RIGHT,
];
const FLIGHT = [
  { key: "ArrowUp", action: "shoot", label: "Shoot", mark: "✦", place: "col-start-2" },
  LEFT,
  RIGHT,
];
const PACES = [
  { value: "600", label: "Slow" },
  { value: "350", label: "Normal" },
  { value: "180", label: "Fast" },
];

interface Props {
  game: GameId;
  /** Moves allowed now; empty when it is not the person's turn. */
  legal: string[];
  /** Number of moves so far: tells one turn from the next. */
  moves: number;
  /** The move made when the clock is up and no key was pressed. */
  idle: string;
  onMove: (action: string) => void;
}

/**
 * Steering with arrow keys or buttons. In Snake and Asteroid Run a clock runs after the
 * first key: when it is up, the chosen move is made, or `idle`. Treasure Hunt waits.
 */
export function HumanControls({ game, legal, moves, idle, onMove }: Props) {
  const [wanted, setWanted] = useState<string | null>(null);
  const [started, setStarted] = useState(false);
  const [pace, setPace] = useState("350");
  const clock = game !== "treasure_hunt";
  const flight = game === "asteroid_run";
  const controls = flight ? FLIGHT : ARROWS;
  const myTurn = legal.length > 0;

  const choose = (action: string) => {
    if (clock) {
      setStarted(true);
      setWanted(action);
    } else if (legal.includes(action)) {
      onMove(action);
    }
  };
  const onKey = useEffectEvent((event: KeyboardEvent) => {
    const action = controls.find(({ key }) => key === event.key)?.action;
    // Arrows keep their usual meaning inside form fields.
    if (action === undefined || /^(INPUT|SELECT)$/.test((event.target as Element).tagName)) return;
    event.preventDefault();
    if (!event.repeat || !clock) choose(action);
  });
  useEffect(() => {
    const listener = (event: KeyboardEvent) => onKey(event);
    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, []);

  const tick = useEffectEvent(() => {
    const action = wanted !== null && legal.includes(wanted) ? wanted : idle;
    setWanted(null);
    onMove(action);
  });
  useEffect(() => {
    if (!clock || !started || !myTurn) return;
    const timer = setTimeout(() => tick(), Number(pace));
    return () => clearTimeout(timer);
  }, [clock, started, myTurn, moves, pace]);

  return (
    <div className="flex flex-wrap items-center justify-between gap-4">
      <p className="max-w-48 text-sm text-muted" role="status">
        {clock && !started
          ? "Press an arrow key to start."
          : clock
            ? flight
              ? "Steer with ← and →, shoot with ↑."
              : "Steer with the arrow keys."
            : "Move with the arrow keys or buttons."}
      </p>
      <div className="grid grid-cols-3 gap-1">
        {controls.map(({ action, label, mark, place }) => (
          <Button
            key={action}
            className={place}
            aria-label={label}
            disabled={!clock && !legal.includes(action)}
            onClick={() => choose(action)}
          >
            {mark}
          </Button>
        ))}
      </div>
      {clock && (
        <div className="w-28">
          <Select label="Pace" value={pace} options={PACES} onChange={setPace} />
        </div>
      )}
    </div>
  );
}
