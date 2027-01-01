import { useState } from "react";
import { Link } from "react-router";

import {
  controlMatch,
  episodesQuery,
  getEpisodes,
  getMatch,
  makeMove,
  type MatchAction,
} from "../../api/client";
import type { LastEvent, LiveView, MatchConfig, MatchView, MoveMade } from "../../api/types";
import { useLoad } from "../../api/useLoad";
import { useAction } from "../../components/useAction";
import { Button, Card, ErrorNote, Loading, Stat, StatusBadge, Stats } from "../../components/ui";
import {
  actionName,
  agentName,
  count,
  decimal,
  duration,
  endingName,
  isActive,
  signed,
  TWO_PLAYERS,
} from "../../format";
import { Board, playerMark, summary } from "../../games/Board";
import { DecisionPanel } from "../replay/DecisionPanel";
import { MoveList } from "../replay/MoveList";
import { HumanControls } from "./HumanControls";
import { animationTime, SpeedSlider } from "./SpeedSlider";
import { isMove, useLiveGame } from "./useLiveGame";

interface Props {
  id: string;
  config: MatchConfig;
  onFinished: () => void;
}

/** A Playground game: the board, controls and the Live Learning Monitor. */
export function MatchPanel({ id, config, onFinished }: Props) {
  const { data, error, reload } = useLoad(getMatch, id);
  if (data === null) return <Loading error={error} />;
  return (
    <Match id={id} config={config} match={data} refresh={reload} onFinished={onFinished} />
  );
}

interface MatchProps extends Props {
  match: MatchView;
  refresh: () => void;
}

/** The game once its data has arrived. */
function Match({ id, config, match, refresh, onFinished }: MatchProps) {
  const [delay, setDelay] = useState(config.live.delay_ms);
  const [selected, setSelected] = useState<number | null>(null);
  const { busy, error, run } = useAction();
  const fetched: LiveView | null =
    match.state && match.last ? { state: match.state, last: match.last } : null;
  const { board, last, moves, turn } = useLiveGame(id, {
    fetched,
    refresh,
    onEvent: (event) => {
      if (event.kind === "status" && !["running", "paused"].includes(event.data.status)) {
        onFinished();
      }
    },
  });
  const command = (action: MatchAction, value = 0) =>
    void run(() => controlMatch(id, action, value));

  const active = isActive(match.status);
  // The fetched turn counts only for the position it was fetched with.
  const waiting =
    turn ??
    (match.seat !== null && match.state?.moves === board?.moves
      ? { seat: match.seat, legal: match.legal }
      : null);
  const legal = active && !busy && waiting ? waiting.legal : [];
  const play = (action: string) => {
    if (waiting) void run(() => makeMove(id, waiting.seat, action));
  };
  const latest = moves.at(-1) ?? (isMove(last) ? last : undefined);
  const game = config.game_id;
  const human = config.players.some(({ agent_id }) => agent_id === "human");
  const steering = human && !TWO_PLAYERS.has(game);

  return (
    <div className="space-y-4">
      <Card
        title={config.players
          .map((player, seat) => `${agentName(player.agent_id)} ${playerMark(game, seat)}`)
          .join(" against ")}
        actions={<StatusBadge status={match.status} />}
      >
        {board === null ? (
          <p className="text-muted">Preparing the game…</p>
        ) : (
          <>
            <Board state={board} speed={animationTime(delay)} legal={legal} onMove={play} />
            <p className="mt-3 text-center text-sm" role="status">
              {last && "ending" in last ? (
                <Result last={last} config={config} />
              ) : waiting && active && !steering ? (
                <span className="text-accent">Your move. Click a free place on the board.</span>
              ) : (
                <span className="text-muted">{summary(board)}</span>
              )}
            </p>
          </>
        )}
        {steering && active && board !== null && (
          <div className="mt-3">
            <HumanControls
              game={game}
              legal={legal}
              moves={board.moves}
              idle={board.game === "snake" ? board.direction : "straight"}
              onMove={play}
            />
          </div>
        )}
        {active && (
          <div className="mt-4 flex flex-wrap items-end gap-2">
            {match.status === "paused" ? (
              <Button look="primary" onClick={() => command("resume")}>
                Resume
              </Button>
            ) : (
              <Button onClick={() => command("pause")}>Pause</Button>
            )}
            <Button look="danger" onClick={() => command("stop")}>
              Stop
            </Button>
            {!steering && (
              <div className="ml-auto w-56">
                <SpeedSlider
                  value={delay}
                  onChange={(value) => {
                    setDelay(value);
                    command("set_delay", value);
                  }}
                />
              </div>
            )}
          </div>
        )}
        {!active && <ReplayLink id={id} />}
        {(error ?? match.error) && (
          <div className="mt-3">
            <ErrorNote>{error ?? match.error}</ErrorNote>
          </div>
        )}
      </Card>
      {latest && (
        <Stats>
          <Stat
            label="Current move"
            value={actionName(game, latest.action)}
            note={`Player ${latest.player + 1} ${playerMark(game, latest.player)}`}
          />
          <Stat label="Its reward" value={signed(latest.rewards[latest.player] ?? 0)} />
          <Stat
            label="Decision time"
            value={duration(latest.latency_ms ?? 0)}
            note={`Move ${latest.move}`}
          />
          <Stat label="Tokens so far" value={tokensOf(moves)} note="Questions and answers" />
        </Stats>
      )}
      {moves.length > 0 && (
        <div className="grid items-start gap-4 lg:grid-cols-2">
          <Card title="Moves">
            <MoveList game={game} moves={moves} selected={selected} onSelect={setSelected} />
          </Card>
          <DecisionPanel game={game} decision={moves.find(({ move }) => move === selected)} />
        </div>
      )}
    </div>
  );
}

/** Tokens used in the whole game, as text. */
function tokensOf(moves: MoveMade[]): string {
  const known = moves.filter((move) => move.prompt_tokens !== null);
  if (known.length === 0) return "–";
  return count(
    known.reduce(
      (sum, move) => sum + (move.prompt_tokens ?? 0) + (move.completion_tokens ?? 0),
      0,
    ),
  );
}

interface ResultProps {
  last: Extract<LastEvent, { ending: string }>;
  config: MatchConfig;
}

/** How the game ended and for whom. */
function Result({ last, config }: ResultProps) {
  const winner = last.outcomes.findIndex((outcome) => outcome === 1);
  const who = config.players[winner];
  const text =
    config.players.length === 1
      ? `${endingName(last.ending)}. Score ${last.scores[0]}, outcome ${decimal(last.outcomes[0] ?? 0)}.`
      : who
        ? `${agentName(who.agent_id)} ${playerMark(config.game_id, winner)} wins.`
        : `${endingName(last.ending)}.`;
  return <strong>{text}</strong>;
}

/** Link to the replay of the finished game. */
function ReplayLink({ id }: { id: string }) {
  const { data } = useLoad(getEpisodes, episodesQuery(id, "", 0));
  const episode = data?.[0];
  return episode ? (
    <p className="mt-4 text-center">
      <Link className="link" to={`/experiments/${id}/games/${episode.id}`}>
        Watch the replay
      </Link>
    </p>
  ) : null;
}
