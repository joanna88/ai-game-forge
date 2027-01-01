import { getAgents, getStrategies } from "../../api/client";
import type { AgentView } from "../../api/types";
import { useLoad } from "../../api/useLoad";
import { Card, Loading, PageTitle } from "../../components/ui";
import { GAME_NAMES } from "../../format";
import { Downloads } from "./Downloads";
import { ModelManager } from "./ModelManager";
import { StrategyTable } from "./StrategyTable";

/** Models, agents and strategy versions. */
export function ModelsAgents() {
  const agents = useLoad(getAgents, "");
  const strategies = useLoad(getStrategies, "limit=50");
  return (
    <>
      <PageTitle title="Models & Agents" />
      <div className="space-y-4">
        <ModelManager />
        <Downloads />
        <Card title="Agents">
          {agents.data === null ? (
            <Loading error={agents.error} />
          ) : (
            <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {agents.data.map((agent) => (
                <Agent key={agent.id} agent={agent} />
              ))}
            </ul>
          )}
        </Card>
        <Card title="Latest strategies">
          {strategies.data === null ? (
            <Loading error={strategies.error} />
          ) : (
            <StrategyTable strategies={strategies.data} mixed />
          )}
        </Card>
      </div>
    </>
  );
}

/** An agent with its description. */
function Agent({ agent }: { agent: AgentView }) {
  const facts = [
    agent.needs_llm ? "Needs a model" : "No model needed",
    agent.learns && "Learns",
    agent.playground_only && "Playground only",
    agent.games !== null &&
      agent.games.length < Object.keys(GAME_NAMES).length &&
      `Plays: ${agent.games.map((id) => GAME_NAMES[id as keyof typeof GAME_NAMES]).join(", ")}`,
  ].filter(Boolean);
  return (
    <li className="rounded-lg border border-line bg-raised p-4">
      <h3 className="font-medium">{agent.name}</h3>
      <p className="mt-1 text-sm text-muted">{agent.description}</p>
      <p className="mt-3 text-xs">{facts.join(" · ")}</p>
    </li>
  );
}
