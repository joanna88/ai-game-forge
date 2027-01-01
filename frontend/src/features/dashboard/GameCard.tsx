import { Link } from "react-router";
import {
  Bar,
  BarChart,
  CartesianGrid,
  LabelList,
  Rectangle,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import type { AgentResult, GameSummary } from "../../api/types";
import { AXIS, GRID, TooltipBox } from "../../charts/parts";
import { Card } from "../../components/ui";
import { agentName, count, decimal, GAME_NAMES, moment, shortModel, TWO_PLAYERS } from "../../format";

/** With more columns than this, names and numbers would not fit. */
const LABELLED = 5;

/** Results in one game: the best agent and how successive experiments went. */
export function GameCard({ game }: { game: GameSummary }) {
  const { best, history, game_id } = game;
  const labelled = history.length <= LABELLED;
  const isBest = (result: AgentResult) =>
    result.experiment_id === best?.experiment_id && result.phase === best.phase;
  const rows = history.map((result, index) => ({ index, outcome: result.outcome, result }));
  return (
    <Card
      title={GAME_NAMES[game_id]}
      actions={
        <span className="text-sm text-muted">
          average {decimal(game.outcome)} in {count(game.games)} games
        </span>
      }
    >
      {best ? (
        <p className="text-sm">
          Best result: <strong>{decimal(best.outcome)}</strong> by{" "}
          <Link className="link" to={`/experiments/${best.experiment_id}`}>
            {describe(best)}
          </Link>
          <span className="block text-xs text-muted">{conditions(best)}</span>
        </p>
      ) : (
        <p className="text-sm text-muted">The best result needs at least 20 games.</p>
      )}
      <div
        className="mt-4 h-40"
        role="img"
        aria-label={`Outcomes of the latest ${history.length} experiments: ${history.map((r) => decimal(r.outcome)).join(", ")}`}
      >
        <ResponsiveContainer>
          <BarChart data={rows} margin={{ top: 20, right: 0, bottom: 0, left: 0 }}>
            <CartesianGrid {...GRID} />
            <XAxis
              dataKey="index"
              {...AXIS}
              hide={!labelled}
              interval={0}
              height={36}
              tick={({ x, y, payload }) => (
                <AgentTick x={Number(x)} y={Number(y)} agent={rows[payload.value]?.result.agent_id} />
              )}
            />
            <YAxis domain={[0, 1]} ticks={[0, 0.5, 1]} width={32} {...AXIS} />
            <Tooltip
              isAnimationActive={false}
              cursor={{ fill: "var(--color-raised)" }}
              content={({ active, payload }) => {
                const result = (payload[0]?.payload as { result?: AgentResult } | undefined)?.result;
                return active && result ? (
                  <TooltipBox
                    title={`${decimal(result.outcome)} by ${describe(result)}`}
                    lines={[conditions(result), moment(result.created_at)]}
                  />
                ) : null;
              }}
            />
            <Bar
              dataKey="outcome"
              maxBarSize={24}
              // Even a result of zero has to be visible.
              minPointSize={3}
              shape={(props) => (
                <Rectangle
                  {...props}
                  radius={[4, 4, 0, 0]}
                  fill="var(--color-series-1)"
                  fillOpacity={isBest(history[props.index] as AgentResult) ? 1 : 0.45}
                />
              )}
              isAnimationActive={false}
            >
              {labelled && (
                <LabelList
                  dataKey="outcome"
                  position="top"
                  formatter={(value) => decimal(Number(value))}
                  fill="var(--color-ink)"
                  fontSize={12}
                />
              )}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <p className="mt-3 text-xs text-muted">
        Average outcome. Each column is one experiment, the latest on the right. The bright one is
        the best.
      </p>
    </Card>
  );
}

/** Who achieved the result. */
const describe = (result: AgentResult) =>
  agentName(result.agent_id) + (result.model ? ` with ${shortModel(result.model)}` : "");

/** Under what conditions: number of games, difficulty and opponent. */
const conditions = (result: AgentResult) =>
  [
    `${count(result.games)} games`,
    result.difficulty,
    TWO_PLAYERS.has(result.game_id) && result.opponent_id && `against ${agentName(result.opponent_id)}`,
    result.phase === "test" && "after learning",
  ]
    .filter(Boolean)
    .join(", ");

/** Name of an agent under its column, in two lines when it has two parts. */
function AgentTick({ x, y, agent = "" }: { x: number; y: number; agent?: string }) {
  return (
    <text x={x} y={y} textAnchor="middle" fill="var(--color-muted)" fontSize={11}>
      {agentName(agent)
        .split(/ (?=\()/)
        .map((part) => (
          <tspan key={part} x={x} dy={13}>
            {part}
          </tspan>
        ))}
    </text>
  );
}
