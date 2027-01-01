import type { ExperimentDetails } from "../../api/types";
import { Card } from "../../components/ui";
import { count, decimal, duration, endingsText, percent, PHASE_NAMES } from "../../format";

/** Results of every phase that has games. */
export function MetricsTable({ item: { metrics } }: { item: ExperimentDetails }) {
  const phases = Object.keys(PHASE_NAMES).filter((name) => name in metrics);
  return (
    <Card title="Results">
      <div className="overflow-x-auto">
        <table className="table">
          <thead>
            <tr>
              <th>Phase</th>
              <th className="number">Games</th>
              <th className="number">Outcome</th>
              <th className="number">Win rate</th>
              <th className="number">Score</th>
              <th className="number">Reward</th>
              <th className="number">Moves</th>
              <th className="number">Time of a game</th>
              <th>How games ended</th>
            </tr>
          </thead>
          <tbody>
            {phases.map((name) => {
              const m = metrics[name];
              return (
                m && (
                  <tr key={name}>
                    <td className="whitespace-nowrap">{PHASE_NAMES[name]}</td>
                    <td className="number">{count(m.games)}</td>
                    <td className="number">{decimal(m.outcome)}</td>
                    <td className="number">{percent(m.wins / m.games)}</td>
                    <td className="number">{decimal(m.score, 1)}</td>
                    <td className="number">{decimal(m.reward)}</td>
                    <td className="number">{decimal(m.moves, 1)}</td>
                    <td className="number">{duration(m.game_ms)}</td>
                    <td className="min-w-48">
                      {endingsText(m)}
                    </td>
                  </tr>
                )
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-xs text-muted">
        The outcome is always between 0 and 1, so games can be compared with each other.
        {"train" in metrics && " In training the agent tries random moves on purpose."}
      </p>
    </Card>
  );
}
