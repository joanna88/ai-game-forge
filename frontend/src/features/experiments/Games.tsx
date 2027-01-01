import { useState } from "react";
import { Link } from "react-router";

import { EPISODES_PAGE, episodesQuery, getEpisodes } from "../../api/client";
import type { ExperimentDetails } from "../../api/types";
import { useLoad } from "../../api/useLoad";
import { Button, Card, Choice, Loading } from "../../components/ui";
import { count, decimal, duration, endingFor, PHASE_NAMES } from "../../format";
import { Pages } from "./Experiments";

/** Stored games of an experiment; each can be replayed. */
export function Games({ item }: { item: ExperimentDetails }) {
  const phases = Object.keys(PHASE_NAMES).filter((name) => name in item.metrics);
  const [phase, setPhase] = useState("");
  const [offset, setOffset] = useState(0);
  const { data, error, reload } = useLoad(getEpisodes, episodesQuery(item.id, phase, offset));
  return (
    <Card
      title="Games"
      actions={
        <div className="flex flex-wrap items-center gap-2">
          {phases.length > 1 && (
            <Choice
              label="Phase"
              value={phase}
              options={[
                { value: "", label: "All" },
                ...phases.map((value) => ({ value, label: PHASE_NAMES[value] ?? value })),
              ]}
              onChange={(value) => {
                setPhase(value);
                setOffset(0);
              }}
            />
          )}
          {item.finished_at === null && <Button onClick={reload}>Refresh</Button>}
        </div>
      }
    >
      {data === null ? (
        <Loading error={error} />
      ) : (
        <div className="overflow-x-auto">
          <table className="table">
            <thead>
              <tr>
                <th className="number">Game</th>
                <th>Phase</th>
                <th>End</th>
                <th className="number">Outcome</th>
                <th className="number">Score</th>
                <th className="number">Moves</th>
                <th className="number">Time</th>
                <th>Details</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {data.map((game) => (
                <tr key={game.id}>
                  <td className="number">{count(game.sequence)}</td>
                  <td className="whitespace-nowrap">{PHASE_NAMES[game.phase]}</td>
                  <td className="whitespace-nowrap">{endingFor(game.ending, game.outcome)}</td>
                  <td className="number">{decimal(game.outcome)}</td>
                  <td className="number">{decimal(game.score, 1)}</td>
                  <td className="number">{game.moves}</td>
                  <td className="number">{duration(game.duration_ms)}</td>
                  <td className="whitespace-nowrap text-muted">{game.detailed ? "Full" : "Moves only"}</td>
                  <td>
                    <Link
                      className="link"
                      aria-label={`Replay game ${game.sequence}`}
                      to={`/experiments/${item.id}/games/${game.id}`}
                    >
                      Replay
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data !== null && (
        <Pages offset={offset} size={EPISODES_PAGE} shown={data.length} onChange={setOffset} />
      )}
    </Card>
  );
}
