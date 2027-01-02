/*
 * Data exchanged with the backend. Interfaces have the names and fields of the Pydantic
 * models; the backend test `test_frontend_types.py` fails when they drift apart.
 */

export type GameId = "tic_tac_toe" | "connect_four" | "snake" | "treasure_hunt" | "asteroid_run";
export type Difficulty = "easy" | "medium" | "hard";
export type Verdict = "improved" | "no_evidence" | "worse";
export type Status =
  | "queued"
  | "running"
  | "paused"
  | "completed"
  | "failed"
  | "cancelled"
  | "interrupted";
export type Cell = [row: number, column: number];

interface CommonState {
  player: number;
  moves: number;
  finished: boolean;
  last_action: string | null;
}

export interface LineState extends CommonState {
  game: "tic_tac_toe" | "connect_four";
  /** -1 for a free cell, otherwise the player's number. */
  board: number[][];
  winning_line: Cell[];
}

export interface SnakeState extends CommonState {
  game: "snake";
  size: number;
  snake: Cell[];
  food: Cell;
  obstacles: Cell[];
  direction: string;
  score: number;
  target: number;
  moves_without_food: number;
}

export interface TreasureState extends CommonState {
  game: "treasure_hunt";
  size: number;
  position: Cell;
  path: Cell[];
  obstacles: Cell[];
  coins: Cell[];
  /** `null` when a person plays and has not seen it yet. */
  treasure: Cell | null;
  known: Cell[];
  collected: number;
  moves_left: number;
}

export interface FlightState extends CommonState {
  game: "asteroid_run";
  size: number;
  ship: Cell;
  asteroids: Cell[];
  wrecks: Cell[];
  /** Where the asteroid destroyed by the last move was. */
  hit: Cell | null;
  row: number;
  target: number;
  shots: number;
  max_shots: number;
  recharge_in: number;
}

export type BoardState = LineState | SnakeState | TreasureState | FlightState;

export interface SystemStatus {
  version: string;
  uptime_seconds: number;
  database: { status: "ok" | "error"; revision: string | null };
}

export type OldKind = "experiments" | "matches";

export interface StorageView {
  database_bytes: number;
  free_bytes: number;
}

export interface OldResults {
  experiments: number;
  games: number;
}

export interface GameView {
  id: GameId;
  name: string;
  players: number;
  rules: string;
}

export interface AgentView {
  id: string;
  name: string;
  description: string;
  needs_llm: boolean;
  learns: boolean;
  games: string[] | null;
  playground_only: boolean;
}

export interface LLMSettings {
  model: string;
  temperature: number;
  max_tokens: number;
  timeout_seconds: number;
}

export interface ModelChoice {
  provider: string;
  settings: LLMSettings;
}

export interface LiveSettings {
  every: number | null;
  numbers: number[];
  delay_ms: number;
}

export interface SeriesConfig {
  kind: "series";
  name: string;
  game_id: GameId;
  difficulty: Difficulty;
  seed: number;
  detail: "full" | "sampled" | "summary" | null;
  live: LiveSettings;
  agent_id: string;
  model: ModelChoice | null;
  strategy_id: string | null;
  opponent_id: "random" | "fixed_rules";
  games: number;
}

export interface LearningConfig extends Omit<SeriesConfig, "kind" | "games"> {
  kind: "learning";
  rounds: number;
  games_per_round: number;
  validation_games: number;
  test_games: number;
}

export interface PlayerConfig {
  agent_id: string;
  model: ModelChoice | null;
  strategy_id: string | null;
}

export interface MatchConfig
  extends Pick<SeriesConfig, "name" | "game_id" | "difficulty" | "seed" | "detail" | "live"> {
  kind: "match";
  players: PlayerConfig[];
}

export type ExperimentConfig = SeriesConfig | LearningConfig;

export interface Estimate {
  games: number;
  seconds: number | null;
  cost_usd: number | null;
  basis: string;
  warnings: string[];
}

export interface ExperimentView<C = ExperimentConfig> {
  id: string;
  created_at: string;
  finished_at: string | null;
  status: Status;
  error: string;
  config: C;
  games: number;
  verdict: Verdict | null;
}

export interface SeriesMetrics {
  games: number;
  outcome: number;
  low: number;
  high: number;
  wins: number;
  draws: number;
  score: number;
  reward: number;
  moves: number;
  total_moves: number;
  invalid_attempts: number;
  fallback_share: number;
  decision_ms: number;
  game_ms: number;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  endings: Record<string, number>;
}

export interface Comparison {
  games: number;
  before: number;
  after: number;
  difference: number;
  low: number;
  high: number;
  verdict: Verdict;
  explanation: string;
}

export interface RoundResult {
  round: number;
  training_outcome: number;
  version: number | null;
  accepted: boolean;
  validation_before: number;
  validation_after: number | null;
  summary: string;
}

export interface LearningResult {
  comparison: Comparison;
  random_outcome: number;
  fallback_before: number;
  fallback_after: number;
  final_version: number;
  rounds: RoundResult[];
  warnings: string[];
}

export interface Progress {
  done: number;
  total: number;
  phase: string;
}

export interface LiveView {
  state: BoardState;
  last: LastEvent;
}

export interface ExperimentDetails extends ExperimentView {
  progress: Progress | null;
  live: LiveView | null;
  result: LearningResult | null;
  metrics: Record<string, SeriesMetrics>;
}

export interface TrendPoint {
  phase: string;
  first: number;
  last: number;
  games: number;
  outcome: number;
  win_rate: number;
  score: number;
  moves: number;
  decision_ms: number;
  tokens: number | null;
}

export interface ComparedExperiment {
  id: string;
  name: string;
  game_id: GameId;
  agent_id: string;
  model: string | null;
  phase: string;
  metrics: SeriesMetrics | null;
  against_first: Comparison | null;
  problem: string;
}

export interface EpisodeView {
  id: number;
  sequence: number;
  phase: string;
  strategy_id: string | null;
  player: number;
  outcome: number;
  score: number;
  ending: string;
  moves: number;
  reward: number;
  invalid_attempts: number;
  fallback_moves: number;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  decision_ms: number;
  duration_ms: number;
  detailed: boolean;
}

export interface DecisionView {
  move: number;
  player: number;
  observation: string;
  state_key: string;
  legal: string[];
  action: string;
  rewards: number[];
  /** Fields below are `null` when the details of this decision were not stored. */
  reason: string | null;
  errors: string[] | null;
  fallback: boolean | null;
  response_excerpt: string | null;
  latency_ms: number | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
}

export interface StrategyView {
  id: string;
  experiment_id: string;
  parent_id: string | null;
  game_id: GameId;
  kind: string;
  version: number;
  status: "initial" | "accepted" | "rejected";
  summary: string;
  validation_outcome: number | null;
}

export interface RatedMove {
  situation: string;
  action: string;
  value: number;
  visits: number;
  previous: string | null;
}

export interface StrategyDescription {
  kind: string;
  episodes: number;
  lessons: string[];
  added_lessons: string[];
  removed_lessons: string[];
  situations: number;
  new_situations: number;
  changed_choices: number;
  common: RatedMove[];
  has_parent: boolean;
}

export interface StrategyDetails extends StrategyView {
  description: StrategyDescription;
}

export interface MatchView {
  id: string;
  status: Status;
  error: string;
  seat: number | null;
  legal: string[];
  state: BoardState | null;
  last: LastEvent | null;
}

export interface AgentResult {
  experiment_id: string;
  name: string;
  created_at: string;
  game_id: GameId;
  difficulty: Difficulty;
  opponent_id: string | null;
  agent_id: string;
  model: string | null;
  phase: string;
  games: number;
  outcome: number;
}

export interface GameSummary {
  game_id: GameId;
  games: number;
  outcome: number;
  best: AgentResult | null;
  history: AgentResult[];
}

export interface ActiveAgent {
  experiment_id: string;
  kind: "series" | "learning" | "match";
  status: Status;
  game_id: GameId;
  agents: string[];
}

export interface DashboardData {
  experiments: number;
  games: number;
  queued: number;
  active: ActiveAgent[];
  outcome: number | null;
  by_game: GameSummary[];
}

export interface ModelView {
  id: string;
  size_bytes: number | null;
  parameters: string;
  quantization: string;
  context_length: number | null;
  loaded: boolean;
  input_price: number | null;
  output_price: number | null;
  estimated_memory_bytes: number | null;
  memory_warning: boolean;
}

export interface ProviderView {
  id: string;
  name: string;
  is_cloud: boolean;
  available: boolean;
  message: string;
  models: ModelView[];
}

export interface StoredModelView {
  id: string;
  kind: string;
  size_bytes: number;
  source: string;
  revision: string;
}

export interface ModelsView {
  providers: ProviderView[];
  stored: StoredModelView[];
  active: ModelChoice | null;
  total_memory_bytes: number | null;
}

export interface ModelTestResult {
  valid: boolean;
  action: string | null;
  reason: string;
  error: string | null;
  response_excerpt: string;
  latency_ms: number;
  prompt_tokens: number | null;
  completion_tokens: number | null;
}

export interface FileView {
  name: string;
  size: number;
}

export interface PlanView {
  repo_id: string;
  revision: string;
  license: string;
  files: FileView[];
  gguf_files: FileView[];
  total_bytes: number;
  free_bytes: number;
  fits_on_disk: boolean;
}

export interface DownloadView {
  state: string;
  repo_id: string;
  done_bytes: number;
  total_bytes: number;
  message: string;
}

/* Live events */

export interface GameStarted {
  game: number;
  phase: string;
  seat: number;
}
export type MoveMade = DecisionView & { game: number };
export interface GameFinished {
  game: number;
  outcomes: number[];
  scores: number[];
  ending: string;
}
/** The latest event of a watched game, without the board. */
export type LastEvent = GameStarted | MoveMade | GameFinished;

type Of<K extends string, D> = { number: number; kind: K; data: D & { experiment_id: string } };
export type LiveEvent =
  | Of<"status", { status: Status; error?: string }>
  | Of<"progress", Progress>
  | Of<"turn", { seat: number; legal: string[] }>
  | Of<"game_started", GameStarted & { state: BoardState }>
  | Of<"move", MoveMade & { state: BoardState }>
  | Of<"game_finished", GameFinished>;
