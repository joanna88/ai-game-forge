import { Link } from "react-router";

import { getDashboard, getExperiments, getSystemStatus } from "../../api/client";
import { useLive } from "../../api/live";
import type { ActiveAgent, DashboardData, SystemStatus } from "../../api/types";
import { useLoad } from "../../api/useLoad";
import { Card, Empty, ErrorNote, Loading, PageTitle, Stat, Stats, StatusBadge } from "../../components/ui";
import { useThrottled } from "../../components/useThrottled";
import { agentName, count, decimal, duration, GAME_NAMES } from "../../format";
import { ExperimentTable } from "../experiments/ExperimentTable";
import { GameCard } from "./GameCard";

const REFRESH_MS = 2000;
const SHOWN_EXPERIMENTS = 5;

/** Overall state of the application. */
export function Dashboard() {
  const overview = useLoad(getDashboard, "");
  const recent = useLoad(getExperiments, 0);
  const system = useLoad(getSystemStatus, "");
  const reload = () => {
    overview.reload();
    recent.reload();
    system.reload();
  };
  const refresh = useThrottled(reload, REFRESH_MS);
  useLive({
    event: ({ kind }) => {
      if (kind === "status" || kind === "progress") refresh();
    },
    sync: reload,
  });
  const error = overview.error ?? recent.error;
  return (
    <>
      <PageTitle title="Dashboard" />
      <div className="space-y-4">
        {error !== null && <ErrorNote>{error}</ErrorNote>}
        {overview.data === null ? error === null && <Loading error={null} /> : <Overview data={overview.data} />}
        {recent.data !== null && (
          <Card
            title="Recent experiments"
            actions={
              <Link className="link text-sm" to="/experiments">
                All experiments
              </Link>
            }
          >
            {recent.data.length === 0 ? (
              <Empty>
                No experiments yet.{" "}
                <Link className="link" to="/experiments/new">
                  Create the first one
                </Link>
                .
              </Empty>
            ) : (
              <ExperimentTable experiments={recent.data.slice(0, SHOWN_EXPERIMENTS)} />
            )}
          </Card>
        )}
        {system.data !== null && <System status={system.data} />}
      </div>
    </>
  );
}

/** The most important numbers and a card for each game. */
function Overview({ data }: { data: DashboardData }) {
  return (
    <>
      <Stats>
        <Stat
          label="Experiments"
          value={count(data.experiments)}
          note={data.queued > 0 ? `${data.queued} in the queue` : "Queue is empty"}
        />
        <Stat label="Games played" value={count(data.games)} note="With training and Playground" />
        <Stat
          label="Average outcome"
          value={data.outcome === null ? "–" : decimal(data.outcome)}
          note="From 0 to 1, all agents, without training"
        />
        <Stat
          label="Playing now"
          value={data.active.length === 0 ? "Nobody" : data.active.flatMap(({ agents }) => agents).length}
          note={data.active.length === 0 ? "Start a game or an experiment" : "Agents, listed below"}
        />
      </Stats>
      {data.active.length > 0 && (
        <Card title="Playing now">
          <ul className="space-y-2 text-sm">
            {data.active.map((item) => (
              <Active key={item.experiment_id} item={item} />
            ))}
          </ul>
        </Card>
      )}
      {data.by_game.length > 0 && (
        <div className="grid gap-4 md:grid-cols-2">
          {data.by_game.map((game) => (
            <GameCard key={game.game_id} game={game} />
          ))}
        </div>
      )}
    </>
  );
}

/** An agent that is playing now, with a link to its game. */
function Active({ item }: { item: ActiveAgent }) {
  const target = item.kind === "match" ? "/playground" : `/experiments/${item.experiment_id}`;
  return (
    <li className="flex flex-wrap items-center gap-x-4">
      <Link className="link" to={target}>
        {item.agents.map(agentName).join(" against ")}
      </Link>
      <span className="text-muted">{GAME_NAMES[item.game_id]}</span>
      <StatusBadge status={item.status} />
    </li>
  );
}

/** Version, uptime and state of the database, at the bottom of the page. */
function System({ status }: { status: SystemStatus }) {
  const { database, version, uptime_seconds } = status;
  return (
    <div className="text-xs text-muted">
      {database.status === "ok" ? (
        <p>
          Version {version} · running for {duration(Math.max(1, uptime_seconds) * 1000)} · database
          schema {database.revision}
        </p>
      ) : (
        <ErrorNote>The database does not respond. See the logs for details.</ErrorNote>
      )}
    </div>
  );
}
