import { Link } from "react-router";

import type { StrategyView } from "../../api/types";
import { Empty } from "../../components/ui";
import { decimal, GAME_NAMES } from "../../format";

export const STRATEGY_STATUS = {
  initial: "Starting point",
  accepted: "Accepted",
  rejected: "Rejected",
};

/** What a strategy of the given kind consists of. */
const CONTENTS: Record<string, string> = { value: "scores", reflective: "notes" };

interface Props {
  strategies: StrategyView[];
  /** Show the game and a link to the experiment, for lists from many experiments. */
  mixed?: boolean;
}

/** Strategy versions with links to their contents. */
export function StrategyTable({ strategies, mixed = false }: Props) {
  if (strategies.length === 0) return <Empty>No strategies yet. Learning experiments make them.</Empty>;
  return (
    <div className="max-h-96 overflow-auto">
      <table className="table">
        <thead>
          <tr>
            <th>Version</th>
            {mixed && <th>Game</th>}
            <th>State</th>
            <th className="number">Validation outcome</th>
            <th>What changed</th>
            {mixed && <th>Experiment</th>}
          </tr>
        </thead>
        <tbody>
          {strategies.map((item) => (
            <tr key={item.id}>
              <td className="whitespace-nowrap">
                <Link className="link" to={`/strategies/${item.id}`}>
                  {item.version} ({CONTENTS[item.kind] ?? item.kind})
                </Link>
              </td>
              {mixed && <td className="whitespace-nowrap">{GAME_NAMES[item.game_id]}</td>}
              <td className="whitespace-nowrap">{STRATEGY_STATUS[item.status]}</td>
              <td className="number">
                {item.validation_outcome === null ? "–" : decimal(item.validation_outcome)}
              </td>
              <td className="min-w-48 wrap-anywhere">{item.summary}</td>
              {mixed && (
                <td>
                  <Link className="link" to={`/experiments/${item.experiment_id}`}>
                    {item.experiment_id.slice(0, 8)}
                  </Link>
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
