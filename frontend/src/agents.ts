import type { AgentView, GameId, PlayerConfig } from "./api/types";

/** The kind of strategy that an agent learns. */
export const STRATEGY_KINDS: Record<string, string> = {
  score_table: "value",
  llm_notes: "reflective",
};

/** Whether the agent can play the game. */
export const plays = (agent: AgentView, game: GameId) =>
  agent.games === null || agent.games.includes(game);

/** The player after a change of the game: strategies, and some agents, belong to one game. */
export function playerFor(game: GameId, player: PlayerConfig, agents: AgentView[]): PlayerConfig {
  const agent = agents.find(({ id }) => id === player.agent_id);
  return agent && !plays(agent, game)
    ? { agent_id: "fixed_rules", model: null, strategy_id: null }
    : { ...player, strategy_id: null };
}
