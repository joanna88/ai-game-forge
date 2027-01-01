import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";

import { getDecisions, getExperiment, getReplay } from "../../api/client";
import type { BoardState, DecisionView, ExperimentConfig, MatchConfig } from "../../api/types";
import { useLoad } from "../../api/useLoad";
import { Button, Card, Loading, PageTitle, Select } from "../../components/ui";
import { agentName, experimentTitle, GAME_NAMES } from "../../format";
import { Board, summary } from "../../games/Board";
import { DecisionPanel } from "./DecisionPanel";
import { MoveList } from "./MoveList";

/** Replay of a stored game, rebuilt by the backend from its moves. */
export function Replay() {
  const { experimentId = "", episodeId = "" } = useParams();
  const experiment = useLoad(getExperiment, experimentId);
  const boards = useLoad(getReplay, episodeId);
  const decisions = useLoad(getDecisions, episodeId);
  const config = experiment.data?.config as ExperimentConfig | MatchConfig | undefined;
  const match = config?.kind === "match";
  return (
    <>
      <PageTitle title="Replay">
        <Link className="link text-sm" to={match ? "/playground" : `/experiments/${experimentId}`}>
          ← {match ? "Playground" : "Back to the experiment"}
        </Link>
      </PageTitle>
      {config && (
        <p className="-mt-4 mb-6 text-muted">
          {config.kind === "match"
            ? `${GAME_NAMES[config.game_id]}: ${config.players.map((p) => agentName(p.agent_id)).join(" against ")}`
            : experimentTitle(config)}
        </p>
      )}
      {boards.data === null || decisions.data === null ? (
        <Loading error={boards.error ?? decisions.error} />
      ) : (
        <Player
          key={episodeId}
          boards={boards.data}
          decisions={decisions.data}
          learning={config?.kind === "learning"}
        />
      )}
    </>
  );
}

const SPEEDS = [
  { value: "1000", label: "Slow" },
  { value: "400", label: "Normal" },
  { value: "120", label: "Fast" },
];

interface PlayerProps {
  boards: BoardState[];
  decisions: DecisionView[];
  learning: boolean;
}

/** The board with buttons for going through the game move by move. */
function Player({ boards, decisions, learning }: PlayerProps) {
  const [position, setPosition] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [pause, setPause] = useState("400");
  const last = boards.length - 1;
  const running = playing && position < last;

  useEffect(() => {
    if (!running) return;
    const timer = setTimeout(() => setPosition((n) => n + 1), Number(pause));
    return () => clearTimeout(timer);
  }, [running, position, pause]);

  const go = (move: number) => {
    setPlaying(false);
    setPosition(Math.min(last, Math.max(0, move)));
  };
  const state = boards[position];
  if (state === undefined) return null;
  return (
    <div className="grid items-start gap-4 lg:grid-cols-2">
      <Card title={`Move ${position} of ${last}`} actions={<span className="text-sm text-muted">{summary(state)}</span>}>
        <Board state={state} speed={Math.min(0.25, Number(pause) / 1500)} />
        <input
          type="range"
          aria-label="Position in the game"
          className="mt-4 w-full accent-accent"
          min={0}
          max={last}
          value={position}
          onChange={(event) => go(event.target.valueAsNumber)}
        />
        <div className="mt-2 flex flex-wrap items-end gap-2">
          <Button onClick={() => go(position - 1)} disabled={position === 0}>
            ← Back
          </Button>
          <Button
            look="primary"
            onClick={() => {
              if (position === last) setPosition(0);
              setPlaying(!running);
            }}
          >
            {running ? "Pause" : position === last ? "Play again" : "Play"}
          </Button>
          <Button onClick={() => go(position + 1)} disabled={position === last}>
            Forward →
          </Button>
          <div className="ml-auto w-28">
            <Select label="Speed" value={pause} options={SPEEDS} onChange={setPause} />
          </div>
        </div>
      </Card>
      <div className="min-w-0 space-y-4">
        <Card title="Moves">
          <MoveList game={state.game} moves={decisions} selected={position} onSelect={go} />
        </Card>
        <DecisionPanel game={state.game} decision={decisions[position - 1]} training={learning} />
      </div>
    </div>
  );
}
