import { useEffect, useEffectEvent } from "react";

import { plays, STRATEGY_KINDS } from "../agents";
import { getModels, getStrategies } from "../api/client";
import type { AgentView, GameId, PlayerConfig } from "../api/types";
import { useLoad } from "../api/useLoad";
import { ModelPicker } from "./ModelPicker";
import { Select } from "./ui";

interface Props {
  label: string;
  game: GameId;
  agents: AgentView[];
  value: PlayerConfig;
  onChange: (player: PlayerConfig) => void;
}

/** Chooses an agent with everything it needs: a model and a starting strategy. */
export function AgentPicker({ label, game, agents, value, onChange }: Props) {
  const agent = agents.find(({ id }) => id === value.agent_id);
  return (
    <div className="space-y-3">
      <Select
        label={label}
        value={value.agent_id}
        options={agents
          .filter((item) => plays(item, game))
          .map(({ id, name }) => ({ value: id, label: name }))}
        onChange={(agent_id) => onChange({ agent_id, model: null, strategy_id: null })}
        hint={agent?.description}
      />
      {agent?.needs_llm && (
        <>
          {value.model === null && (
            <ActiveModel onFound={(model) => onChange({ ...value, model })} />
          )}
          <ModelPicker value={value.model} onChange={(model) => onChange({ ...value, model })} />
        </>
      )}
      {agent?.learns && (
        <StrategyPicker
          game={game}
          kind={STRATEGY_KINDS[value.agent_id]}
          value={value.strategy_id}
          onChange={(strategy_id) => onChange({ ...value, strategy_id })}
        />
      )}
    </div>
  );
}

/** Suggests the model marked as active in the Model Manager. */
function ActiveModel({ onFound }: { onFound: (model: NonNullable<PlayerConfig["model"]>) => void }) {
  const { data } = useLoad(getModels, "");
  const suggest = useEffectEvent(onFound);
  useEffect(() => {
    if (data?.active) suggest(data.active);
  }, [data]);
  return null;
}

interface StrategyProps {
  game: GameId;
  kind: string | undefined;
  value: string | null;
  onChange: (id: string | null) => void;
}

/** Chooses what a learning agent starts from: nothing, or a stored strategy. */
function StrategyPicker({ game, kind, value, onChange }: StrategyProps) {
  const { data } = useLoad(getStrategies, `game_id=${game}&limit=200`);
  const usable = (data ?? []).filter((item) => item.kind === kind && item.status === "accepted");
  return (
    <Select
      label="Strategy"
      value={value ?? ""}
      options={[
        { value: "", label: "None: knows nothing yet" },
        ...usable.map((item) => ({
          value: item.id,
          label: `Version ${item.version} from experiment ${item.experiment_id.slice(0, 8)}`,
        })),
        ...(value !== null && !usable.some(({ id }) => id === value)
          ? [{ value, label: `Strategy ${value.slice(0, 8)}` }]
          : []),
      ]}
      onChange={(next) => onChange(next || null)}
    />
  );
}
