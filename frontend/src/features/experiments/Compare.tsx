import { Link, useSearchParams } from "react-router";

import { compareExperiments } from "../../api/client";
import type { ComparedExperiment } from "../../api/types";
import { useLoad } from "../../api/useLoad";
import { OutcomeBars } from "../../charts/OutcomeBars";
import { Card, Loading, PageTitle } from "../../components/ui";
import {
  agentName,
  count,
  decimal,
  duration,
  GAME_NAMES,
  percent,
  PHASE_NAMES,
  shortModel,
  signed,
} from "../../format";

/** Name of an experiment, or of its agent when it has none. */
const titleOf = (item: ComparedExperiment) => item.name || agentName(item.agent_id);
/** What was played: the game, the model and the phase. */
const noteOf = (item: ComparedExperiment) =>
  [GAME_NAMES[item.game_id], item.model && shortModel(item.model), item.phase !== "play" && PHASE_NAMES[item.phase]?.toLowerCase()]
    .filter(Boolean)
    .join(", ");

/** Experiments side by side. Differences are shown only when the comparison is fair. */
export function Compare() {
  const [params] = useSearchParams();
  const query = params.getAll("ids").map((id) => `ids=${encodeURIComponent(id)}`).join("&");
  const { data, error } = useLoad(compareExperiments, query);
  return (
    <>
      <PageTitle title="Comparison">
        <Link className="link text-sm" to="/experiments">
          ← Experiments
        </Link>
      </PageTitle>
      {data === null ? (
        <Loading error={error} />
      ) : (
        <div className="space-y-4">
          <Card title="Average outcome">
            <OutcomeBars
              bars={data.flatMap((item) =>
                item.metrics
                  ? [{ ...item.metrics, id: item.id, label: titleOf(item), note: noteOf(item) }]
                  : [],
              )}
            />
            <p className="mt-4 text-xs text-muted">
              The pale band is the 95% interval. Outcomes of different games or opponents should not
              be compared with each other.
            </p>
          </Card>
          <Card title="Difference to the first experiment">
            <div className="overflow-x-auto">
              <table className="table">
                <thead>
                  <tr>
                    <th>Experiment</th>
                    <th className="number">Games</th>
                    <th className="number">Outcome</th>
                    <th className="number">Win rate</th>
                    <th className="number">Moves</th>
                    <th className="number">Decision time</th>
                    <th>Difference (95% interval)</th>
                  </tr>
                </thead>
                <tbody>
                  {data.map((item, index) => (
                    <tr key={item.id}>
                      <td>
                        <Link className="link" to={`/experiments/${item.id}`}>
                          {titleOf(item)}
                        </Link>
                        <span className="block text-xs text-muted">{noteOf(item)}</span>
                      </td>
                      <td className="number">{item.metrics ? count(item.metrics.games) : "–"}</td>
                      <td className="number">{item.metrics ? decimal(item.metrics.outcome) : "–"}</td>
                      <td className="number">
                        {item.metrics ? percent(item.metrics.wins / item.metrics.games) : "–"}
                      </td>
                      <td className="number">{item.metrics ? decimal(item.metrics.moves, 1) : "–"}</td>
                      <td className="number">
                        {item.metrics ? duration(item.metrics.decision_ms) : "–"}
                      </td>
                      <td>
                        <Difference item={item} first={index === 0} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}
    </>
  );
}

/** Whether an experiment is better than the first one, or why this cannot be said. */
function Difference({ item, first }: { item: ComparedExperiment; first: boolean }) {
  if (first) return <span className="text-muted">Reference</span>;
  if (item.against_first === null) {
    return <span className="text-muted">Not comparable: {item.problem}</span>;
  }
  const { difference, low, high, games, verdict } = item.against_first;
  const meaning = { improved: "Better", worse: "Worse", no_evidence: "No clear difference" }[verdict];
  return (
    <>
      {meaning}: {signed(difference)} ({signed(low)} to {signed(high)})
      <span className="block text-xs text-muted">{count(games)} games on the same boards</span>
    </>
  );
}
