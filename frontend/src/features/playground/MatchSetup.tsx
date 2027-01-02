import { type FormEvent, useState } from "react";

import type {
  AgentView,
  Difficulty,
  GameId,
  GameView,
  MatchConfig,
  PlayerConfig,
} from "../../api/types";
import { AgentPicker } from "../../components/AgentPicker";
import { Button, Card, NumberInput, Select } from "../../components/ui";
import { DIFFICULTIES } from "../../format";
import { playerMark } from "../../games/Board";
import { SpeedSlider } from "./SpeedSlider";

interface Props {
  games: GameView[];
  agents: AgentView[];
  disabled: boolean;
  /** `seed` is `NaN` when it should be random. */
  onStart: (config: MatchConfig) => void;
}

/** A seat taken by an agent with its usual settings. */
const agent = (agent_id: string): PlayerConfig => ({ agent_id, model: null, strategy_id: null });

/** Choosing a game and who plays it. */
export function MatchSetup({ games, agents, disabled, onStart }: Props) {
  const [gameId, setGameId] = useState<GameId>("tic_tac_toe");
  const [players, setPlayers] = useState([agent("fixed_rules"), agent("random")]);
  const [difficulty, setDifficulty] = useState<Difficulty>("easy");
  const [seed, setSeed] = useState(Number.NaN);
  const [delay, setDelay] = useState(500);
  const game = games.find(({ id }) => id === gameId);
  if (game === undefined) return null;
  const seats = players.slice(0, game.players);
  const missingModel = seats.some(
    (player) => player.model === null && agents.find((a) => a.id === player.agent_id)?.needs_llm,
  );

  const start = (event: FormEvent) => {
    event.preventDefault();
    onStart({
      kind: "match",
      name: "",
      game_id: gameId,
      difficulty,
      seed,
      detail: null,
      live: { every: null, numbers: [], delay_ms: delay },
      players: seats,
    });
  };

  return (
    <Card title="New game">
      <form onSubmit={start} className="space-y-4">
        <Select
          label="Game"
          value={gameId}
          options={games.map(({ id, name }) => ({ value: id, label: name }))}
          onChange={(next) => {
            setGameId(next);
            // Strategies belong to one game.
            setPlayers(players.map((player) => ({ ...player, strategy_id: null })));
          }}
        />
        <details>
          <summary className="text-sm text-muted">Rules</summary>
          <p className="mt-2 text-sm text-muted">{game.rules}</p>
        </details>
        {seats.map((player, seat) => (
          <AgentPicker
            key={seat}
            label={seats.length > 1 ? `Player ${seat + 1} ${playerMark(gameId, seat)}` : "Player"}
            game={gameId}
            agents={agents}
            value={player}
            onChange={(next) => setPlayers(players.map((old, i) => (i === seat ? next : old)))}
          />
        ))}
        {game.players === 1 && (
          <Select
            label="Board"
            value={difficulty}
            options={DIFFICULTIES.map((value) => ({ value, label: value }))}
            onChange={setDifficulty}
          />
        )}
        <SpeedSlider value={delay} onChange={setDelay} />
        <NumberInput
          label="Seed"
          value={seed}
          onChange={setSeed}
          min={0}
          max={Number.MAX_SAFE_INTEGER}
          required={false}
          placeholder="Random"
          hint="The same seed gives the same board."
        />
        <Button type="submit" look="primary" className="w-full" disabled={disabled || missingModel}>
          Start the game
        </Button>
      </form>
    </Card>
  );
}
