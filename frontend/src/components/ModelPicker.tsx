import { getModels } from "../api/client";
import type { ModelChoice } from "../api/types";
import { useLoad } from "../api/useLoad";
import { shortModel } from "../format";
import { Loading, NumberInput, Select, WarningNote } from "./ui";

/** Parameters of a model that was not used before. */
export const DEFAULT_SETTINGS = { temperature: 0.2, max_tokens: 200, timeout_seconds: 30 };

interface Props {
  value: ModelChoice | null;
  onChange: (choice: ModelChoice) => void;
}

/** Chooses a model from those that are ready to use. */
export function ModelPicker({ value, onChange }: Props) {
  const { data, error } = useLoad(getModels, "");
  if (data === null) return <Loading error={error} />;
  const ready = data.providers
    .filter((provider) => provider.available)
    .flatMap((provider) => provider.models.map((model) => ({ provider, model })));
  if (ready.length === 0) {
    return <WarningNote>No model is available. See Models &amp; Agents.</WarningNote>;
  }
  const key = (provider: string, model: string) => `${provider}|${model}`;
  const chosen = value && key(value.provider, value.settings.model);
  const found = ready.find(({ provider, model }) => key(provider.id, model.id) === chosen);
  return (
    <div className="space-y-3">
      <Select
        label="Model"
        value={chosen ?? ""}
        options={[
          ...(found ? [] : [{ value: chosen ?? "", label: "Choose a model…" }]),
          ...ready.map(({ provider, model }) => ({
            value: key(provider.id, model.id),
            label: `${shortModel(model.id)} · ${provider.name}`,
          })),
        ]}
        onChange={(next) => {
          const item = ready.find(({ provider, model }) => key(provider.id, model.id) === next);
          if (item === undefined) return;
          const settings = value?.settings ?? data.active?.settings ?? DEFAULT_SETTINGS;
          onChange({ provider: item.provider.id, settings: { ...settings, model: item.model.id } });
        }}
      />
      {found?.provider.is_cloud && (
        <WarningNote>Paid cloud model: the game state leaves your computer.</WarningNote>
      )}
      {found?.model.memory_warning && (
        <WarningNote>This model may need more than half of the memory.</WarningNote>
      )}
      {value !== null && (
        <details>
          <summary className="text-sm text-muted">Model settings</summary>
          <div className="mt-2">
            <ModelSettings value={value} onChange={onChange} />
          </div>
        </details>
      )}
    </div>
  );
}

/** Fields for the parameters of a model. */
export function ModelSettings({ value, onChange }: { value: ModelChoice } & Pick<Props, "onChange">) {
  const change = (settings: Partial<ModelChoice["settings"]>) =>
    onChange({ ...value, settings: { ...value.settings, ...settings } });
  const { temperature, max_tokens, timeout_seconds } = value.settings;
  return (
    <div className="grid grid-cols-3 gap-2">
      <NumberInput
        label="Temperature"
        value={temperature}
        min={0}
        max={2}
        step={0.1}
        onChange={(next) => change({ temperature: next })}
      />
      <NumberInput
        label="Max tokens"
        value={max_tokens}
        min={1}
        max={4096}
        onChange={(next) => change({ max_tokens: next })}
      />
      <NumberInput
        label="Limit (s)"
        value={timeout_seconds}
        min={1}
        max={600}
        onChange={(next) => change({ timeout_seconds: next })}
      />
    </div>
  );
}
