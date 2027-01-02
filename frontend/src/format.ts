import type { Difficulty, ExperimentConfig, GameId, SeriesMetrics, Status, Verdict } from "./api/types";

export const GAME_NAMES: Record<GameId, string> = {
  tic_tac_toe: "Tic Tac Toe",
  connect_four: "Connect Four",
  snake: "Snake",
  treasure_hunt: "Treasure Hunt",
  asteroid_run: "Asteroid Run",
};

const AGENT_NAMES: Record<string, string> = {
  random: "Random",
  fixed_rules: "Fixed Rules",
  llm: "LLM",
  llm_rules: "LLM + Rules",
  score_table: "Score Table",
  llm_notes: "LLM + Notes",
  human: "Human",
};
/** Name of an agent for people. */
export const agentName = (id: string) => AGENT_NAMES[id] ?? id;

export const DIFFICULTIES: Difficulty[] = ["easy", "medium", "hard"];
/** Games for two players. */
export const TWO_PLAYERS: ReadonlySet<GameId> = new Set(["tic_tac_toe", "connect_four"]);

export const PHASE_NAMES: Record<string, string> = {
  play: "Games",
  baseline: "Before learning",
  train: "Training",
  validation: "Validation",
  test: "After learning",
};

export const STATUS_NAMES: Record<Status, string> = {
  queued: "Queued",
  running: "Running",
  paused: "Paused",
  completed: "Completed",
  failed: "Failed",
  cancelled: "Stopped",
  interrupted: "Interrupted",
};
/** Whether an experiment is running or paused. */
export const isActive = (status: Status) => status === "running" || status === "paused";

export const VERDICT_NAMES: Record<Verdict, string> = {
  improved: "Improved",
  no_evidence: "No evidence of improvement",
  worse: "Worse",
};

const ENDINGS: Record<string, string> = {
  win: "Win",
  draw: "Draw",
  forfeit: "Forfeit",
  collision: "Collision",
  stalled: "Too long without food",
  target: "Target reached",
  treasure: "Treasure found",
  move_limit: "Out of moves",
};
/** Reason why a game ended, in words. */
export const endingName = (id: string) => ENDINGS[id] ?? id.replaceAll("_", " ");

/** How a game ended for the tested agent. */
export const endingFor = (ending: string, outcome: number) =>
  ending === "win" && outcome < 1 ? "Loss" : endingName(ending);

/** How many games ended in which way for the tested agent. */
export function endingsText({ endings, wins }: SeriesMetrics): string {
  return Object.entries(endings)
    .flatMap(([ending, games]) =>
      ending === "win"
        ? [
            ["Win", wins] as const,
            ["Loss", games - wins] as const,
          ]
        : [[endingName(ending), games] as const],
    )
    .filter(([, games]) => games > 0)
    .map(([name, games]) => `${name}: ${count(games)}`)
    .join(", ");
}

const whole = new Intl.NumberFormat("en-US");
const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });
/** A whole number, shortened when it is large. */
export const count = (value: number) => (value < 10_000 ? whole : compact).format(value);
/** A number with the given number of decimal places. */
export const decimal = (value: number, digits = 2) => value.toFixed(digits).replace("-", "−");
/** A share between 0 and 1 as a percentage. */
export const percent = (value: number) => `${Math.round(value * 100)}%`;
/** A number that always shows its sign. */
export const signed = (value: number) => `${value < 0 ? "−" : "+"}${Math.abs(value).toFixed(2)}`;

/** A time in milliseconds in the most readable unit. */
export function duration(ms: number): string {
  if (ms < 1) return "<1 ms";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  const seconds = ms / 1000;
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  return hours < 48 ? `${hours} h ${minutes % 60} min` : `${Math.round(hours / 24)} days`;
}

/** A size in the most readable unit. */
export function bytes(value: number | null): string {
  if (value === null) return "unknown";
  return value < 1e9 ? `${Math.max(1, Math.round(value / 1e6))} MB` : `${(value / 1e9).toFixed(1)} GB`;
}

/** A date and time for people. */
export const moment = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });

const ACTIONS: Record<string, string> = {
  up: "↑ up",
  down: "↓ down",
  left: "← left",
  right: "→ right",
  straight: "· straight",
  shoot: "✦ shoot",
};

/** A move in words, e.g. "row 1, column 3". */
export function actionName(game: GameId, action: string): string {
  if (game === "tic_tac_toe") {
    const cell = Number(action);
    return `row ${Math.floor(cell / 3) + 1}, column ${(cell % 3) + 1}`;
  }
  if (game === "connect_four") return `column ${Number(action) + 1}`;
  return ACTIONS[action] ?? action;
}

/** The name given by the user, or one made from the settings. */
export function experimentTitle(config: Pick<ExperimentConfig, "name" | "game_id" | "agent_id">) {
  return config.name || `${agentName(config.agent_id)} in ${GAME_NAMES[config.game_id]}`;
}

/** The name of a model without its author. */
export function shortModel(model: string): string {
  return model.split("/").pop() ?? model;
}
