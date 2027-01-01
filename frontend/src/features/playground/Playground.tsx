import { useState } from "react";
import { Link } from "react-router";

import { episodesQuery, getAgents, getEpisodes, getGames, getMatches, startMatch } from "../../api/client";
import type { ExperimentView, MatchConfig } from "../../api/types";
import { useLoad } from "../../api/useLoad";
import { useAction } from "../../components/useAction";
import { Card, Empty, ErrorNote, Loading, PageTitle, StatusBadge } from "../../components/ui";
import { agentName, GAME_NAMES, isActive, moment } from "../../format";
import { MatchPanel } from "./MatchPanel";
import { MatchSetup } from "./MatchSetup";

/** Single games: a new one, the current one and the latest ones. */
export function Playground() {
  const games = useLoad(getGames, "");
  const agents = useLoad(getAgents, "");
  const matches = useLoad(getMatches, "");
  const { busy, error, run } = useAction();
  const [started, setStarted] = useState<{ id: string; config: MatchConfig } | null>(null);

  // After reloading the page the game that is still running comes back.
  const running = matches.data?.find(({ status }) => isActive(status));
  const current = started ?? running;
  const start = (settings: MatchConfig) =>
    void run(async () => {
      const random = Number.isNaN(settings.seed);
      const config = { ...settings, seed: random ? randomSeed() : settings.seed };
      const { id } = await startMatch(config);
      setStarted({ id, config });
      matches.reload();
    });

  return (
    <>
      <PageTitle title="Playground" />
      <div className="grid items-start gap-4 lg:grid-cols-[20rem_1fr]">
        <div className="space-y-4">
          {games.data && agents.data ? (
            <MatchSetup
              games={games.data}
              agents={agents.data}
              disabled={busy || running !== undefined}
              onStart={start}
            />
          ) : (
            <Loading error={games.error ?? agents.error} />
          )}
          {error !== null && <ErrorNote>{error}</ErrorNote>}
        </div>
        <div className="min-w-0 space-y-4">
          {current ? (
            <MatchPanel
              key={current.id}
              id={current.id}
              config={current.config}
              onFinished={matches.reload}
            />
          ) : (
            <Empty>Choose a game and players, then start. You can also play yourself.</Empty>
          )}
          <Card title="Recent games">
            {matches.data === null ? (
              <Loading error={matches.error} />
            ) : matches.data.length === 0 ? (
              <Empty>No games yet.</Empty>
            ) : (
              <ul className="divide-y divide-line text-sm">
                {matches.data.map((match) => (
                  <RecentMatch key={match.id} match={match} />
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}

/** A new seed, so that the next game has another board. */
const randomSeed = () => Math.floor(Math.random() * 1e9);

/** One of the latest games, with a link to its replay. */
function RecentMatch({ match }: { match: ExperimentView<MatchConfig> }) {
  // A stopped game has nothing to replay.
  const { data } = useLoad(getEpisodes, match.games > 0 ? episodesQuery(match.id, "", 0) : null);
  const episode = data?.[0];
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-1 py-2">
      <span className="min-w-0 flex-1">
        {GAME_NAMES[match.config.game_id]}:{" "}
        {match.config.players.map(({ agent_id }) => agentName(agent_id)).join(" against ")}
      </span>
      <span className="text-muted">{moment(match.created_at)}</span>
      <StatusBadge status={match.status} />
      <span className="w-14 text-right">
        {episode && (
          <Link className="link" to={`/experiments/${match.id}/games/${episode.id}`}>
            Replay
          </Link>
        )}
      </span>
    </li>
  );
}
