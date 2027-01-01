import { useState } from "react";

import { getModels, setActiveModel, testModel } from "../../api/client";
import type { ModelChoice, ModelsView, ModelTestResult, ProviderView } from "../../api/types";
import { useLoad } from "../../api/useLoad";
import { DEFAULT_SETTINGS, ModelSettings } from "../../components/ModelPicker";
import { useAction } from "../../components/useAction";
import { Button, Card, Empty, ErrorNote, Loading, WarningNote } from "../../components/ui";
import { actionName, bytes, count, duration } from "../../format";

/** Models of all providers, the active one and its settings. */
export function ModelManager() {
  const { data, error, reload } = useLoad(getModels, "");
  return (
    <Card title="Models" actions={<Button onClick={reload}>Check again</Button>}>
      {data === null ? (
        <Loading error={error} />
      ) : (
        // A new key takes over the active model again after it was changed.
        <Manager key={JSON.stringify(data.active)} data={data} reload={reload} />
      )}
    </Card>
  );
}

/** The Model Manager once its data has arrived. */
function Manager({ data, reload }: { data: ModelsView; reload: () => void }) {
  const { active, total_memory_bytes } = data;
  const [choice, setChoice] = useState<ModelChoice | null>(active);
  const [result, setResult] = useState<ModelTestResult | null>(null);
  const { busy, error, run } = useAction();
  const choose = (next: ModelChoice) => {
    setChoice(next);
    setResult(null);
  };
  const saved = JSON.stringify(choice) === JSON.stringify(active);
  const cloud = data.providers.find(({ id }) => id === choice?.provider)?.is_cloud ?? false;

  return (
    <div className="space-y-6">
      {data.providers.map((provider) => (
        <Provider key={provider.id} provider={provider} active={active} choice={choice} onChoose={choose} />
      ))}
      {choice === null ? (
        <Empty>
          Choose a model to test it or to make it the default. Everything except LLM agents works
          without one.
        </Empty>
      ) : (
        <div className="max-w-xl space-y-3">
          <h3 className="font-medium wrap-anywhere">
            {choice.settings.model}
            {saved && <span className="text-sm font-normal text-accent"> (active)</span>}
          </h3>
          <ModelSettings value={choice} onChange={choose} />
          <div className="flex flex-wrap gap-2">
            <Button
              look="primary"
              disabled={busy || saved}
              onClick={async () => {
                if (await run(() => setActiveModel(choice))) reload();
              }}
            >
              Use as default
            </Button>
            <Button
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  setResult(null);
                  setResult(await testModel(choice));
                })
              }
            >
              {busy ? "Waiting for the model…" : cloud ? "Test (paid)" : "Test"}
            </Button>
          </div>
          {error !== null && <ErrorNote>{error}</ErrorNote>}
          {result !== null && <TestResult result={result} />}
        </div>
      )}
      <p className="text-xs text-muted">
        {total_memory_bytes === null
          ? "Memory of your computer is unknown inside Docker."
          : `Your computer has ${bytes(total_memory_bytes)} of memory.`}{" "}
        Memory needed by a model is a rough estimate.
      </p>
    </div>
  );
}

interface ProviderProps {
  provider: ProviderView;
  active: ModelChoice | null;
  choice: ModelChoice | null;
  onChoose: (choice: ModelChoice) => void;
}

/** One source of models: whether it works and what it offers. */
function Provider({ provider, active, choice, onChoose }: ProviderProps) {
  const { id, name, is_cloud, available, message, models } = provider;
  return (
    <div>
      <h3 className="flex flex-wrap items-baseline gap-x-3 font-medium">
        {name}
        <span className={`text-sm font-normal ${available ? "text-accent" : "text-muted"}`}>
          {available ? "✓ Ready" : "○ Not available"}
        </span>
        {is_cloud && <span className="text-sm font-normal text-warn">Paid cloud</span>}
      </h3>
      {message && <p className="mt-1 text-sm text-muted">{message}</p>}
      {is_cloud && available && (
        <div className="mt-2">
          <WarningNote>Questions with the game state are sent to an external company.</WarningNote>
        </div>
      )}
      {models.length > 0 && (
        <div className="mt-2 max-h-72 overflow-auto">
          <table className="table">
            <thead>
              <tr>
                <th>Model</th>
                <th className="number">Size</th>
                <th className="number">Memory needed</th>
                <th>State</th>
                {is_cloud && <th className="number">Price per million tokens</th>}
                <th />
              </tr>
            </thead>
            <tbody>
              {models.map((model) => {
                const chosen = choice?.provider === id && choice.settings.model === model.id;
                const isDefault = active?.provider === id && active.settings.model === model.id;
                return (
                  <tr key={model.id}>
                    <td className="wrap-anywhere">
                      {model.id}
                      <span className="block text-xs text-muted">
                        {[model.parameters, model.quantization].filter(Boolean).join(" · ")}
                      </span>
                    </td>
                    <td className="number">{bytes(model.size_bytes)}</td>
                    <td className="number">
                      {bytes(model.estimated_memory_bytes)}
                      {model.memory_warning && (
                        <span className="block text-xs text-warn">⚠ Over half of the memory</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap">
                      {[isDefault && "Active", model.loaded && "In memory"].filter(Boolean).join(", ") ||
                        "–"}
                    </td>
                    {is_cloud && (
                      <td className="number">
                        {model.input_price === null || model.output_price === null
                          ? "unknown"
                          : `$${model.input_price} in, $${model.output_price} out`}
                      </td>
                    )}
                    <td>
                      <Button
                        aria-pressed={chosen}
                        aria-label={`Choose ${model.id}`}
                        disabled={chosen}
                        onClick={() =>
                          onChoose({
                            provider: id,
                            settings: { ...(choice?.settings ?? DEFAULT_SETTINGS), model: model.id },
                          })
                        }
                      >
                        {chosen ? "Chosen" : "Choose"}
                      </Button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

/** How a model answered the test question. */
function TestResult({ result }: { result: ModelTestResult }) {
  const tokens = (result.prompt_tokens ?? 0) + (result.completion_tokens ?? 0);
  return (
    <div role="status" className="rounded-md border border-line bg-canvas p-3 text-sm">
      <p className={result.valid ? "text-accent" : "text-warn"}>
        {result.valid
          ? `✓ Valid move: ${actionName("tic_tac_toe", result.action ?? "")}`
          : `⚠ The answer was not a valid move: ${result.error ?? "unknown reason"}`}
      </p>
      {result.reason && <p className="mt-1 wrap-anywhere">“{result.reason}”</p>}
      <p className="mt-1 text-muted">
        {duration(result.latency_ms)}
        {tokens > 0 && `, ${count(tokens)} tokens`}. The first answer also includes loading the model.
      </p>
      {!result.valid && result.response_excerpt && (
        <pre className="mt-2 text-xs whitespace-pre-wrap wrap-anywhere">{result.response_excerpt}</pre>
      )}
    </div>
  );
}
