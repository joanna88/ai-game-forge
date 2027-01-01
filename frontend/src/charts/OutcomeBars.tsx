import { count, decimal } from "../format";

/** One bar: whose result it is and how good. */
export interface OutcomeBar {
  id: string;
  label: string;
  note?: string;
  outcome: number;
  /** Ends of the 95% interval, when known. */
  low?: number;
  high?: number;
  games: number;
  /** Shown in grey, as a background for the bar that matters. */
  quiet?: boolean;
}

/** Average outcomes side by side, with the 95% interval as a pale band. */
export function OutcomeBars({ bars }: { bars: OutcomeBar[] }) {
  return (
    <ul className="space-y-5">
      {bars.map(({ id, label, note, outcome, low, high, games, quiet }) => (
        <li
          key={id}
          title={
            `${label}: ${decimal(outcome)}, ${count(games)} games` +
            (low !== undefined && high !== undefined
              ? `, 95% interval ${decimal(low)} to ${decimal(high)}`
              : "")
          }
        >
          <div className="mb-1.5 flex items-baseline justify-between gap-3 text-sm">
            <span className="min-w-0 truncate">
              {label} <span className="text-muted">{note}</span>
            </span>
            <span className="text-lg leading-none font-semibold tabular-nums">{decimal(outcome)}</span>
          </div>
          <div className={`relative h-2.5 rounded-full ${quiet ? "bg-muted/15" : "bg-series-1/15"}`}>
            {low !== undefined && high !== undefined && (
              <div
                className="absolute -inset-y-1 rounded-full bg-ink/20"
                style={{ left: `${low * 100}%`, width: `${(high - low) * 100}%` }}
              />
            )}
            <div
              className={`relative h-full rounded-full ${
                quiet ? "bg-muted/60" : "bg-linear-to-r from-series-1/60 to-series-1"
              }`}
              // Even a result of zero leaves a round mark at the start.
              style={{ width: `max(0.625rem, ${outcome * 100}%)` }}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}
