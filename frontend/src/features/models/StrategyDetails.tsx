import { Link, useParams } from "react-router";

import { getStrategy } from "../../api/client";
import type { StrategyDescription } from "../../api/types";
import { useLoad } from "../../api/useLoad";
import { Card, Empty, Loading, PageTitle, Stat, Stats } from "../../components/ui";
import { count, decimal, GAME_NAMES } from "../../format";
import { STRATEGY_STATUS } from "./StrategyTable";

/** Contents of a strategy and what changed since the version it was made from. */
export function StrategyDetails() {
  const { strategyId = "" } = useParams();
  const { data, error } = useLoad(getStrategy, strategyId);
  return (
    <>
      <PageTitle title={data ? `Strategy version ${data.version}` : "Strategy"}>
        {data && (
          <Link className="link text-sm" to={`/experiments/${data.experiment_id}`}>
            ← Experiment
          </Link>
        )}
      </PageTitle>
      {data === null ? (
        <Loading error={error} />
      ) : (
        <div className="space-y-4">
          <p className="text-muted">
            {GAME_NAMES[data.game_id]} · {STRATEGY_STATUS[data.status]} · {data.summary}
          </p>
          {data.parent_id !== null && (
            <p className="text-sm">
              <Link className="link" to={`/strategies/${data.parent_id}`}>
                Show the version it was made from
              </Link>
            </p>
          )}
          {data.kind === "value" ? (
            <Ratings description={data.description} />
          ) : (
            <Lessons description={data.description} />
          )}
          <p className="text-sm text-muted">
            A strategy is data the agent uses to choose moves. No language model was trained.
          </p>
        </div>
      )}
    </>
  );
}

/** What an agent learned from results: the best moves in known situations. */
function Ratings({ description }: { description: StrategyDescription }) {
  const { episodes, situations, new_situations, changed_choices, common, has_parent } = description;
  return (
    <>
      <Stats>
        <Stat label="Training games" value={count(episodes)} />
        <Stat label="Known situations" value={count(situations)} />
        {has_parent && <Stat label="New situations" value={count(new_situations)} />}
        {has_parent && (
          <Stat label="Changed choices" value={count(changed_choices)} note="Another move is best now" />
        )}
      </Stats>
      <Card title="Situations met most often">
        {common.length === 0 ? (
          <Empty>The agent knows nothing yet.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="table">
              <thead>
                <tr>
                  <th>Situation</th>
                  <th>Best move</th>
                  <th className="number">Rating</th>
                  <th className="number">Tries</th>
                  <th>Before</th>
                </tr>
              </thead>
              <tbody>
                {common.map((item) => (
                  <tr key={item.situation}>
                    <td>
                      <code className="text-xs wrap-anywhere">{item.situation}</code>
                    </td>
                    <td>{item.action}</td>
                    <td className="number">{decimal(item.value)}</td>
                    <td className="number">{count(item.visits)}</td>
                    <td className="text-muted">
                      {!has_parent
                        ? "–"
                        : item.previous === null
                          ? "Unknown"
                          : item.previous === item.action
                            ? "The same"
                            : item.previous}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}

/** What a language model wrote for itself: current, new and removed lessons. */
function Lessons({ description }: { description: StrategyDescription }) {
  const { lessons, added_lessons, removed_lessons } = description;
  return (
    <Card title="Lessons written by the model">
      {lessons.length === 0 && removed_lessons.length === 0 ? (
        <Empty>There are no lessons yet.</Empty>
      ) : (
        <ul className="space-y-2 text-sm">
          {lessons.map((lesson) => (
            <li key={lesson} className="wrap-anywhere">
              {added_lessons.includes(lesson) && <strong className="text-accent">New: </strong>}
              {lesson}
            </li>
          ))}
          {removed_lessons.map((lesson) => (
            <li key={lesson} className="wrap-anywhere text-muted">
              Removed: <s>{lesson}</s>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
