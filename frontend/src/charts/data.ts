import type { TrendPoint } from "../api/types";
import { count, decimal, duration, percent } from "../format";

/** Values that a chart can show. */
export const METRICS = {
  outcome: { label: "Outcome", format: (v: number) => decimal(v), unit: true },
  win_rate: { label: "Win rate", format: percent, unit: true },
  score: { label: "Score", format: (v: number) => decimal(v, 1), unit: false },
  moves: { label: "Moves", format: (v: number) => decimal(v, 1), unit: false },
  decision_ms: { label: "Decision time", format: duration, unit: false },
  tokens: { label: "Tokens", format: count, unit: false },
} as const;
export type Metric = keyof typeof METRICS;

/** Fewer games per point than this would only show noise. */
export const SMOOTH_GAMES = 10;

/**
 * Averages neighbouring points of the same phase until each covers at least
 * `SMOOTH_GAMES` games, if there are that many. Weighted by the number of games.
 * Never reaches into an earlier round, because the strategy was different then.
 */
export function smooth(points: TrendPoint[]): TrendPoint[] {
  let window: TrendPoint[] = [];
  return points.map((point) => {
    window = window.at(-1)?.phase === point.phase ? [...window, point] : [point];
    while (total(window.slice(1)) >= SMOOTH_GAMES) window = window.slice(1);
    const mean = (metric: Metric) =>
      window.reduce((sum, item) => sum + (item[metric] ?? 0) * item.games, 0) / total(window);
    return {
      ...point,
      outcome: mean("outcome"),
      win_rate: mean("win_rate"),
      score: mean("score"),
      moves: mean("moves"),
      decision_ms: mean("decision_ms"),
      tokens: window.some((item) => item.tokens === null) ? null : mean("tokens"),
    };
  });
}

/** Number of games covered by the points. */
const total = (points: TrendPoint[]) => points.reduce((sum, { games }) => sum + games, 0);
