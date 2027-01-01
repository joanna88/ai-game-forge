import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import {
  deleteExperiment,
  exportUrl,
  getExperiment,
  getStrategies,
  getTrend,
} from "../../api/client";
import type { ExperimentDetails, Progress } from "../../api/types";
import { useLoad } from "../../api/useLoad";
import { TrendChart } from "../../charts/TrendChart";
import { useAction } from "../../components/useAction";
import {
  Button,
  Card,
  Empty,
  ErrorNote,
  Loading,
  PageTitle,
  Stat,
  StatusBadge,
  Stats,
} from "../../components/ui";
import { useThrottled } from "../../components/useThrottled";
import {
  agentName,
  count,
  decimal,
  duration,
  experimentTitle,
  GAME_NAMES,
  isActive,
  percent,
  PHASE_NAMES,
  shortModel,
  TWO_PLAYERS,
} from "../../format";
import { StrategyTable } from "../models/StrategyTable";
import { useLiveGame } from "../playground/useLiveGame";
import { Controls } from "./Controls";
import { Games } from "./Games";
import { MetricsTable } from "./MetricsTable";
import { Verdict } from "./Verdict";
import { WatchedGame } from "./WatchedGame";

const REFRESH_MS = 1000;
/** Which phase best shows what the agent can do. */
const MAIN_PHASES = ["play", "test", "train", "validation", "baseline"];

/** Course and results of one experiment. While it runs, this is the Live Learning Monitor. */
export function Details() {
  const { experimentId = "" } = useParams();
  const { data, error, reload } = useLoad(getExperiment, experimentId);
  if (data === null) {
    return (
      <>
        <PageTitle title="Experiment" />
        <Loading error={error} />
      </>
    );
  }
  return <Experiment key={data.id} item={data} reload={reload} />;
}

/** The page of an experiment once its data has arrived. */
function Experiment({ item, reload }: { item: ExperimentDetails; reload: () => void }) {
  const { id, config, status, metrics, result } = item;
  const learning = config.kind === "learning";
  const trend = useLoad(getTrend, id);
  const strategies = useLoad(getStrategies, learning ? `experiment_id=${id}&limit=200` : null);
  const [progress, setProgress] = useState<Progress | null>(null);
  const refresh = useThrottled(() => {
    reload();
    trend.reload();
    if (learning) strategies.reload();
  }, REFRESH_MS);
  const live = useLiveGame(id, {
    fetched: item.live,
    refresh,
    onEvent: (event) => {
      if (event.kind === "progress") setProgress(event.data);
      if (event.kind === "progress" || event.kind === "game_finished") refresh();
    },
  });

  const active = isActive(status);
  const phase = MAIN_PHASES.find((name) => name in metrics);
  const main = phase === undefined ? undefined : metrics[phase];
  const shown = progress ?? item.progress;
  const tokens = Object.values(metrics).map((m) =>
    m.prompt_tokens === null ? null : m.prompt_tokens + (m.completion_tokens ?? 0),
  );

  return (
    <>
      <PageTitle title={experimentTitle(config)}>
        <StatusBadge status={status} />
      </PageTitle>
      <p className="-mt-4 mb-6 text-sm text-muted">
        {[
          GAME_NAMES[config.game_id],
          config.difficulty,
          agentName(config.agent_id),
          config.model && shortModel(config.model.settings.model),
          TWO_PLAYERS.has(config.game_id) && `against ${agentName(config.opponent_id)}`,
          `seed ${config.seed}`,
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>
      <div className="space-y-4">
        {item.error && <ErrorNote>{item.error}</ErrorNote>}
        {status === "queued" && <Empty>Waiting for earlier experiments to finish.</Empty>}
        {(active || status === "queued") && (
          <Controls id={id} item={item} progress={active ? shown : null} reload={reload} />
        )}
        {result && <Verdict result={result} />}
        {main && phase && (
          <Stats>
            <Stat
              label={`Average outcome (${PHASE_NAMES[phase]?.toLowerCase()})`}
              value={decimal(main.outcome)}
              note={`95% interval ${decimal(main.low)} to ${decimal(main.high)}`}
            />
            <Stat
              label="Win rate"
              value={percent(main.wins / main.games)}
              note={`${count(main.games)} games${main.draws > 0 ? `, ${count(main.draws)} draws` : ""}`}
            />
            <Stat
              label="Decision time"
              value={duration(main.decision_ms)}
              note={`${decimal(main.moves, 1)} moves per game`}
            />
            <Stat
              label="Tokens"
              value={
                tokens.every((value) => value === null)
                  ? "–"
                  : count(tokens.reduce<number>((sum, value) => sum + (value ?? 0), 0))
              }
              note={`${count(main.invalid_attempts)} rejected answers, ${percent(main.fallback_share)} random fallback moves`}
            />
          </Stats>
        )}
        {live.board !== null && active && (
          <WatchedGame config={config} board={live.board} last={live.last} />
        )}
        <Card title="Progress">
          {trend.data === null ? <Loading error={trend.error} /> : <TrendChart points={trend.data} />}
        </Card>
        {Object.keys(metrics).length > 0 && <MetricsTable item={item} />}
        {learning && (
          <Card title="Strategy versions">
            {strategies.data === null ? (
              <Loading error={strategies.error} />
            ) : (
              <StrategyTable strategies={strategies.data} />
            )}
          </Card>
        )}
        {item.games > 0 && <Games item={item} />}
        {!active && status !== "queued" && <Finish id={id} />}
      </div>
    </>
  );
}

/** What can be done with a finished experiment: repeat, export or delete it. */
function Finish({ id }: { id: string }) {
  const navigate = useNavigate();
  const [sure, setSure] = useState(false);
  const { busy, error, run } = useAction();
  const look = "rounded-md border border-line bg-raised px-3 py-2 text-sm hover:border-muted";
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Link className={look} to={`/experiments/new?from=${id}`}>
        Use these settings again
      </Link>
      <a className={look} href={exportUrl(id, "json")} download>
        Export JSON
      </a>
      <a className={look} href={exportUrl(id, "csv")} download>
        Export CSV
      </a>
      {sure ? (
        <>
          <span className="ml-auto text-sm">Delete with all games and strategies?</span>
          <Button
            look="danger"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                await deleteExperiment(id);
                await navigate("/experiments");
              })
            }
          >
            Yes, delete
          </Button>
          <Button onClick={() => setSure(false)}>Keep</Button>
        </>
      ) : (
        <Button look="danger" className="ml-auto" onClick={() => setSure(true)}>
          Delete
        </Button>
      )}
      {error !== null && <ErrorNote>{error}</ErrorNote>}
    </div>
  );
}
