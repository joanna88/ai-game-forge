import { type FormEvent, useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";

import { playerFor } from "../../agents";
import {
  createExperiment,
  estimateExperiment,
  getAgents,
  getExperiment,
  getGames,
  messageOf,
} from "../../api/client";
import type { AgentView, Estimate, ExperimentConfig, GameView } from "../../api/types";
import { useLoad } from "../../api/useLoad";
import { AgentPicker } from "../../components/AgentPicker";
import { useAction } from "../../components/useAction";
import {
  Button,
  Card,
  Choice,
  ErrorNote,
  Field,
  Loading,
  NumberInput,
  PageTitle,
  Select,
  WarningNote,
} from "../../components/ui";
import { count, DIFFICULTIES, duration } from "../../format";
import { SpeedSlider } from "../playground/SpeedSlider";
import { type Draft, NEW_DRAFT, toConfig, toDraft } from "./config";

/** Creates an experiment, optionally starting from the settings of another (`?from=`). */
export function Builder() {
  const [params] = useSearchParams();
  const games = useLoad(getGames, "");
  const agents = useLoad(getAgents, "");
  const source = useLoad(getExperiment, params.get("from"));
  const ready = games.data && agents.data && (params.get("from") === null || source.data);
  return (
    <>
      <PageTitle title="New experiment" />
      {ready && games.data && agents.data ? (
        <Form
          games={games.data}
          agents={agents.data}
          initial={source.data ? toDraft(source.data.config) : NEW_DRAFT}
        />
      ) : (
        <Loading error={games.error ?? agents.error ?? source.error} />
      )}
    </>
  );
}

interface FormProps {
  games: GameView[];
  agents: AgentView[];
  initial: Draft;
}

/** The form with all settings of a new experiment. */
function Form({ games, agents, initial }: FormProps) {
  const [draft, setDraft] = useState(initial);
  const navigate = useNavigate();
  const { busy, error, run } = useAction();
  const change = (values: Partial<Draft>) => setDraft({ ...draft, ...values });

  const learning = draft.kind === "learning";
  const twoPlayers = games.find(({ id }) => id === draft.game_id)?.players === 2;
  const usable = agents.filter((agent) => !agent.playground_only && (!learning || agent.learns));
  const needsModel = usable.find(({ id }) => id === draft.player.agent_id)?.needs_llm;
  const config = needsModel && draft.player.model === null ? null : toConfig(draft);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (config === null) return;
    void run(async () => {
      const { id } = await createExperiment(config);
      await navigate(`/experiments/${id}`);
    });
  };

  return (
    <form onSubmit={submit} className="grid items-start gap-4 lg:grid-cols-[1fr_20rem]">
      <div className="min-w-0 space-y-4">
        <Card
          title="What to check"
          actions={
            <Choice
              label="Kind of experiment"
              value={draft.kind}
              options={[
                { value: "series", label: "How well an agent plays" },
                { value: "learning", label: "Whether an agent learns" },
              ]}
              onChange={(kind) =>
                change({
                  kind,
                  player: {
                    agent_id: kind === "learning" ? "score_table" : "fixed_rules",
                    model: null,
                    strategy_id: null,
                  },
                })
              }
            />
          }
        >
          <div className="grid gap-4 sm:grid-cols-2">
            <Select
              label="Game"
              value={draft.game_id}
              options={games.map(({ id, name }) => ({ value: id, label: name }))}
              onChange={(game_id) =>
                change({ game_id, player: playerFor(game_id, draft.player, agents) })
              }
            />
            <Select
              label={twoPlayers ? "Strength of the Fixed Rules opponent" : "Board"}
              value={draft.difficulty}
              options={DIFFICULTIES.map((value) => ({ value, label: value }))}
              onChange={(difficulty) => change({ difficulty })}
            />
            <AgentPicker
              label="Agent"
              game={draft.game_id}
              agents={usable}
              value={draft.player}
              onChange={(player) => change({ player })}
            />
            {twoPlayers && (
              <Select
                label="Opponent"
                value={draft.opponent_id}
                options={[
                  { value: "random", label: "Random" },
                  { value: "fixed_rules", label: "Fixed Rules" },
                ]}
                onChange={(opponent_id) => change({ opponent_id })}
              />
            )}
          </div>
        </Card>
        <Card title="Number of games">
          {learning ? (
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
              <NumberInput
                label="Rounds"
                value={draft.rounds}
                onChange={(rounds) => change({ rounds })}
                min={1}
                max={100}
              />
              <NumberInput
                label="Training per round"
                value={draft.games_per_round}
                onChange={(games_per_round) => change({ games_per_round })}
                min={1}
                max={100_000}
              />
              <NumberInput
                label="Validation"
                value={draft.validation_games}
                onChange={(validation_games) => change({ validation_games })}
                min={1}
                max={10_000}
                hint="Decide whether to keep a new strategy."
              />
              <NumberInput
                label="Test"
                value={draft.test_games}
                onChange={(test_games) => change({ test_games })}
                min={1}
                max={10_000}
                hint="Played before and after. Use at least 100."
              />
            </div>
          ) : (
            <div className="max-w-48">
              <NumberInput
                label="Games"
                value={draft.games}
                onChange={(value) => change({ games: value })}
                min={1}
                max={100_000}
              />
            </div>
          )}
        </Card>
        <Card title="Watching live">
          <div className="grid gap-4 sm:grid-cols-3">
            <Select
              label="Which games"
              value={draft.watch}
              options={[
                { value: "none", label: "None for now" },
                { value: "every", label: "Every N-th game" },
                { value: "numbers", label: "Chosen games" },
              ]}
              onChange={(watch) => change({ watch })}
              hint="You can also ask for the next game during the experiment."
            />
            {draft.watch === "every" && (
              <NumberInput
                label="N"
                value={draft.every}
                onChange={(every) => change({ every })}
                min={1}
                max={1_000_000}
              />
            )}
            {draft.watch === "numbers" && (
              <Field label="Numbers of games" hint="For example 1, 500, 1000">
                {(id) => (
                  <input
                    id={id}
                    className="control"
                    value={draft.numbers}
                    onChange={(event) => change({ numbers: event.target.value })}
                  />
                )}
              </Field>
            )}
            {draft.watch !== "none" && (
              <SpeedSlider value={draft.delay_ms} onChange={(delay_ms) => change({ delay_ms })} />
            )}
          </div>
        </Card>
        <details>
          <summary className="text-sm text-muted">More settings</summary>
          <div className="mt-3 grid gap-4 sm:grid-cols-3">
            <Field label="Name" hint="Optional">
              {(id) => (
                <input
                  id={id}
                  className="control"
                  maxLength={100}
                  value={draft.name}
                  onChange={(event) => change({ name: event.target.value })}
                />
              )}
            </Field>
            <NumberInput
              label="Seed"
              value={draft.seed}
              onChange={(seed) => change({ seed })}
              min={0}
              max={Number.MAX_SAFE_INTEGER}
              hint="Experiments with the same seed can be compared."
            />
            <Select
              label="Stored details"
              value={draft.detail ?? "auto"}
              options={[
                { value: "auto", label: "Automatic" },
                { value: "full", label: "Every decision" },
                { value: "sampled", label: "Every 10th game and errors" },
                { value: "summary", label: "Results and moves only" },
              ]}
              onChange={(detail) => change({ detail: detail === "auto" ? null : detail })}
              hint="Every game can be replayed in any case."
            />
          </div>
        </details>
      </div>
      <Card title="Before you start" className="lg:sticky lg:top-4">
        <div className="space-y-4">
          <EstimateNote config={config} />
          {error !== null && <ErrorNote>{error}</ErrorNote>}
          <Button type="submit" look="primary" className="w-full" disabled={busy || config === null}>
            Start the experiment
          </Button>
        </div>
      </Card>
    </form>
  );
}

const TYPING_MS = 500;

/** Expected time and cost, refreshed when the settings stop changing. */
function EstimateNote({ config }: { config: ExperimentConfig | null }) {
  const key = config && JSON.stringify(config);
  const [answer, setAnswer] = useState<{ key: string; result: Estimate | string }>();
  useEffect(() => {
    if (key === null) return;
    let active = true;
    const timer = setTimeout(() => {
      estimateExperiment(JSON.parse(key) as ExperimentConfig).then(
        (result) => active && setAnswer({ key, result }),
        (cause: unknown) => active && setAnswer({ key, result: messageOf(cause) }),
      );
    }, TYPING_MS);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [key]);

  if (key === null) return <p className="text-sm text-muted">Fill in the missing settings.</p>;
  if (answer?.key !== key) return <p className="text-sm text-muted">Estimating…</p>;
  const { result } = answer;
  if (typeof result === "string") return <ErrorNote>{result}</ErrorNote>;
  return (
    <div className="space-y-3 text-sm">
      <p>
        <span className="block text-xl font-semibold">
          {result.seconds === null ? "Unknown time" : `About ${duration(result.seconds * 1000)}`}
        </span>
        <span className="text-muted">for up to {count(result.games)} games</span>
      </p>
      {result.cost_usd !== null && <p>About ${result.cost_usd.toFixed(3)}</p>}
      <p className="text-muted">{result.basis}</p>
      {result.warnings.map((warning) => (
        <WarningNote key={warning}>{warning}</WarningNote>
      ))}
    </div>
  );
}
