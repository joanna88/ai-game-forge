import { useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import type { TrendPoint } from "../api/types";
import { Choice, Empty } from "../components/ui";
import { count, PHASE_NAMES } from "../format";
import { AXIS, GRID, Legend, TooltipBox } from "./parts";
import { METRICS, type Metric, smooth } from "./data";

/** A phase keeps its colour in every chart. */
const PHASES = [
  { id: "play", color: "var(--color-series-1)" },
  { id: "baseline", color: "var(--color-series-1)" },
  { id: "train", color: "var(--color-series-2)" },
  { id: "validation", color: "var(--color-series-3)" },
  { id: "test", color: "var(--color-series-4)" },
];

/** A point without a neighbour of the same phase has no line, so it needs a dot. */
const isLonely = (points: TrendPoint[], index: number) =>
  points[index]?.phase !== points[index - 1]?.phase &&
  points[index]?.phase !== points[index + 1]?.phase;

/** The course of an experiment: averages of consecutive games, one line per phase. */
export function TrendChart({ points }: { points: TrendPoint[] }) {
  const [metric, setMetric] = useState<Metric>("outcome");
  if (points.length === 0) return <Empty>The chart appears after the first games.</Empty>;
  const phases = PHASES.filter(({ id }) => points.some(({ phase }) => phase === id));
  const { format, unit, label } = METRICS[metric];
  const smoothed = smooth(points);
  const rows = smoothed.map((point) => ({ last: point.last, [point.phase]: point[metric], point }));
  const options = (Object.keys(METRICS) as Metric[])
    .filter((id) => id !== "tokens" || points.some(({ tokens }) => tokens !== null))
    .map((value) => ({ value, label: METRICS[value].label }));
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <Choice label="Metric" value={metric} options={options} onChange={setMetric} />
        {phases.length > 1 && (
          <Legend items={phases.map(({ id, color }) => ({ label: PHASE_NAMES[id] ?? id, color }))} />
        )}
      </div>
      <div className="h-72" role="img" aria-label={`${label} in consecutive games`}>
        <ResponsiveContainer>
          <AreaChart data={rows} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
            <defs>
              {phases.map(({ id, color }) => (
                <linearGradient key={id} id={`fill-${id}`} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={color} stopOpacity={0.28} />
                  <stop offset="100%" stopColor={color} stopOpacity={0} />
                </linearGradient>
              ))}
            </defs>
            <CartesianGrid {...GRID} />
            <XAxis dataKey="last" type="number" domain={[0, "dataMax"]} tickFormatter={count} {...AXIS} />
            <YAxis domain={unit ? [0, 1] : [0, "auto"]} tickFormatter={format} tickCount={5} width={56} {...AXIS} />
            <Tooltip
              isAnimationActive={false}
              cursor={{ stroke: "var(--color-muted)" }}
              content={({ active, payload }) => {
                const point = (payload[0]?.payload as { point?: TrendPoint } | undefined)?.point;
                return active && point ? (
                  <TooltipBox
                    title={`${PHASE_NAMES[point.phase]}, up to game ${count(point.last)}`}
                    lines={[`${label}: ${point[metric] === null ? "unknown" : format(point[metric])}`]}
                  />
                ) : null;
              }}
            />
            {phases.map(({ id, color }) => (
              <Area
                key={id}
                // Smooth, but never above or below the real points.
                type="monotone"
                dataKey={id}
                stroke={color}
                strokeWidth={2.5}
                strokeLinecap="round"
                fill={`url(#fill-${id})`}
                dot={({ cx, cy, index }: { cx?: number; cy?: number; index?: number }) =>
                  isLonely(smoothed, index ?? 0) ? (
                    <circle key={index} cx={cx} cy={cy} r={4} fill={color} />
                  ) : (
                    <g key={index} />
                  )
                }
                activeDot={{ r: 5, stroke: "var(--color-panel)", strokeWidth: 2 }}
                isAnimationActive={false}
              />
            ))}
          </AreaChart>
        </ResponsiveContainer>
      </div>
      <p className="mt-2 text-xs text-muted">
        Number of the game on the horizontal axis. Every point is an average of neighbouring games
        of the same phase.
      </p>
      <details className="mt-2">
        <summary className="text-sm text-muted">Show as a table</summary>
        <div className="mt-2 max-h-64 overflow-auto">
          <table className="table">
            <thead>
              <tr>
                <th>Phase</th>
                <th className="number">Up to game</th>
                <th className="number">{label}</th>
              </tr>
            </thead>
            <tbody>
              {smoothed.map((point) => (
                <tr key={`${point.phase}-${point.first}`}>
                  <td>{PHASE_NAMES[point.phase]}</td>
                  <td className="number">{count(point.last)}</td>
                  <td className="number">{point[metric] === null ? "–" : format(point[metric])}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
