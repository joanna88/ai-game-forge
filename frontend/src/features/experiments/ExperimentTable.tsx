import { Link } from "react-router";

import type { ExperimentView } from "../../api/types";
import { StatusBadge, VerdictBadge } from "../../components/ui";
import { count, experimentTitle, GAME_NAMES, moment, shortModel } from "../../format";

interface Props {
  experiments: ExperimentView[];
  /** Identifiers chosen for comparison; without it there are no checkboxes. */
  chosen?: string[];
  onChoose?: (id: string) => void;
}

/** List of experiments with links to their details. */
export function ExperimentTable({ experiments, chosen, onChoose }: Props) {
  return (
    <div className="overflow-x-auto">
      <table className="table">
        <thead>
          <tr>
            {chosen && <th aria-label="Compare" />}
            <th>Experiment</th>
            <th>Game</th>
            <th>Started</th>
            <th className="number">Games</th>
            <th>State</th>
          </tr>
        </thead>
        <tbody>
          {experiments.map(({ id, config, created_at, games, status, verdict }) => (
            <tr key={id}>
              {chosen && (
                <td>
                  <input
                    type="checkbox"
                    className="accent-accent"
                    aria-label={`Compare ${experimentTitle(config)}`}
                    checked={chosen.includes(id)}
                    onChange={() => onChoose?.(id)}
                  />
                </td>
              )}
              <td>
                <Link className="link" to={`/experiments/${id}`}>
                  {experimentTitle(config)}
                </Link>
                {config.model && (
                  <span className="block text-xs text-muted">
                    {shortModel(config.model.settings.model)}
                  </span>
                )}
              </td>
              <td className="whitespace-nowrap">
                {GAME_NAMES[config.game_id]}
                <span className="block text-xs text-muted">{config.difficulty}</span>
              </td>
              <td className="whitespace-nowrap">{moment(created_at)}</td>
              <td className="number">{count(games)}</td>
              <td>
                {verdict !== null ? <VerdictBadge verdict={verdict} /> : <StatusBadge status={status} />}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
