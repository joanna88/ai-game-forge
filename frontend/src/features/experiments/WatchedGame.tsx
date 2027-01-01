import type { BoardState, ExperimentConfig, LastEvent } from "../../api/types";
import { Card } from "../../components/ui";
import { actionName, duration, endingName, signed } from "../../format";
import { Board, summary } from "../../games/Board";
import { animationTime } from "../playground/SpeedSlider";
import { isMove } from "../playground/useLiveGame";

interface Props {
  config: ExperimentConfig;
  board: BoardState;
  last: LastEvent | null;
}

/** The game of a running experiment that is shown live, with its latest move. */
export function WatchedGame({ config, board, last }: Props) {
  return (
    <Card
      title={`Watched game ${last?.game ?? ""}`}
      actions={<span className="text-sm text-muted">{summary(board)}</span>}
    >
      <div className="grid items-start gap-6 md:grid-cols-[minmax(0,24rem)_1fr]">
        <Board state={board} speed={animationTime(config.live.delay_ms)} />
        <div className="text-sm" role="status">
          {isMove(last) ? (
            <dl className="space-y-3">
              <Line name="Move" value={String(last.move)} />
              <Line name="Action" value={actionName(config.game_id, last.action)} />
              <Line name="Reward" value={signed(last.rewards[last.player] ?? 0)} />
              <Line name="Decision time" value={duration(last.latency_ms ?? 0)} />
              <Line name="Justification" value={last.reason || "None"} />
            </dl>
          ) : last && "ending" in last ? (
            <p>{endingName(last.ending)}. Waiting for the next watched game.</p>
          ) : (
            <p className="text-muted">The game has just started.</p>
          )}
        </div>
      </div>
    </Card>
  );
}

/** One fact about the latest move. */
function Line({ name, value }: { name: string; value: string }) {
  return (
    <div>
      <dt className="text-muted">{name}</dt>
      <dd className="wrap-anywhere">{value}</dd>
    </div>
  );
}
