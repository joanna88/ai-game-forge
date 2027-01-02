import type {
  Difficulty,
  ExperimentConfig,
  GameId,
  LiveSettings,
  PlayerConfig,
  SeriesConfig,
} from "../../api/types";

/** Everything that can be set in the builder, for both kinds of experiments. */
export interface Draft {
  kind: "series" | "learning";
  name: string;
  game_id: GameId;
  difficulty: Difficulty;
  seed: number;
  detail: SeriesConfig["detail"];
  player: PlayerConfig;
  opponent_id: SeriesConfig["opponent_id"];
  games: number;
  rounds: number;
  games_per_round: number;
  validation_games: number;
  test_games: number;
  watch: "none" | "every" | "numbers";
  every: number;
  numbers: string;
  delay_ms: number;
}

/** Settings shown in an empty form. */
export const NEW_DRAFT: Draft = {
  kind: "series",
  name: "",
  game_id: "tic_tac_toe",
  difficulty: "easy",
  seed: 0,
  detail: null,
  player: { agent_id: "fixed_rules", model: null, strategy_id: null },
  opponent_id: "random",
  games: 1000,
  rounds: 3,
  games_per_round: 100,
  validation_games: 50,
  test_games: 100,
  watch: "none",
  every: 100,
  numbers: "1",
  delay_ms: 500,
};

/** Numbers of games separated by commas or spaces, or `null` when something else is there. */
export function parseNumbers(text: string): number[] | null {
  const parts = text.split(/[\s,]+/).filter(Boolean);
  const numbers = parts.map(Number);
  return parts.length > 0 && numbers.every((n) => Number.isInteger(n) && n > 0) ? numbers : null;
}

/** Turns the form into settings, or `null` while something is missing. */
export function toConfig(draft: Draft): ExperimentConfig | null {
  const { kind, name, game_id, difficulty, seed, detail, player, opponent_id, delay_ms } = draft;
  const live: LiveSettings = { every: null, numbers: [], delay_ms };
  if (draft.watch === "every") live.every = draft.every;
  if (draft.watch === "numbers") {
    const numbers = parseNumbers(draft.numbers);
    if (numbers === null) return null;
    live.numbers = numbers;
  }
  const common = { name, game_id, difficulty, seed, detail, live, opponent_id, ...player };
  const { games, rounds, games_per_round, validation_games, test_games } = draft;
  const config: ExperimentConfig =
    kind === "series"
      ? { kind, ...common, games }
      : { kind, ...common, rounds, games_per_round, validation_games, test_games };
  const complete = [...Object.values(config), live.every].every(
    (value) => !(typeof value === "number" && Number.isNaN(value)),
  );
  return complete ? config : null;
}

/** Fills the form with settings of an earlier experiment. */
export function toDraft(config: ExperimentConfig): Draft {
  const { live, agent_id, model, strategy_id, ...rest } = config;
  return {
    ...NEW_DRAFT,
    ...rest,
    player: { agent_id, model, strategy_id },
    watch: live.every !== null ? "every" : live.numbers.length > 0 ? "numbers" : "none",
    every: live.every ?? NEW_DRAFT.every,
    numbers: live.numbers.join(", ") || NEW_DRAFT.numbers,
    delay_ms: live.delay_ms,
  };
}
