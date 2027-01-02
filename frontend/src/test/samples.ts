import type {
  AgentView,
  DecisionView,
  ExperimentDetails,
  GameView,
  LineState,
  MatchConfig,
  ModelsView,
  SeriesConfig,
  SeriesMetrics,
  SnakeState,
  FlightState,
  TreasureState,
} from "../api/types";
import { ID } from "./helpers";

export const GAMES: GameView[] = [
  { id: "tic_tac_toe", name: "Tic Tac Toe", players: 2, rules: "Three in a line." },
  { id: "snake", name: "Snake", players: 1, rules: "Eat and grow." },
  { id: "asteroid_run", name: "Asteroid Run", players: 1, rules: "Dodge and shoot." },
];

const agent = (id: string, name: string, rest: Partial<AgentView> = {}): AgentView => ({
  id,
  name,
  description: `${name} plays.`,
  needs_llm: false,
  learns: false,
  games: null,
  playground_only: false,
  ...rest,
});
export const AGENTS = [
  agent("random", "Random"),
  agent("fixed_rules", "Fixed Rules"),
  agent("llm", "LLM", { needs_llm: true }),
  agent("llm_rules", "LLM + Rules", { needs_llm: true, games: ["asteroid_run"] }),
  agent("score_table", "Score Table", { learns: true }),
  agent("human", "Human", { playground_only: true }),
];

export const MODELS: ModelsView = {
  providers: [
    {
      id: "ollama",
      name: "Ollama",
      is_cloud: false,
      available: true,
      message: "",
      models: [
        {
          id: "qwen",
          size_bytes: 1_400_000_000,
          parameters: "2B",
          quantization: "Q4",
          context_length: null,
          loaded: false,
          input_price: null,
          output_price: null,
          estimated_memory_bytes: 2_100_000_000,
          memory_warning: false,
        },
      ],
    },
    {
      id: "hf_cloud",
      name: "Hugging Face cloud",
      is_cloud: true,
      available: false,
      message: "Off.",
      models: [],
    },
  ],
  stored: [],
  active: null,
  total_memory_bytes: 8_600_000_000,
};

export const LINE: LineState = {
  game: "tic_tac_toe",
  player: 1,
  moves: 1,
  finished: false,
  last_action: "0",
  board: [
    [0, -1, -1],
    [-1, -1, -1],
    [-1, -1, -1],
  ],
  winning_line: [],
};
export const SNAKE: SnakeState = {
  game: "snake",
  player: 0,
  moves: 1,
  finished: false,
  last_action: "up",
  size: 8,
  snake: [
    [3, 4],
    [4, 4],
  ],
  food: [1, 7],
  obstacles: [[0, 0]],
  direction: "up",
  score: 0,
  target: 10,
  moves_without_food: 1,
};
export const TREASURE: TreasureState = {
  game: "treasure_hunt",
  player: 0,
  moves: 1,
  finished: false,
  last_action: "down",
  size: 6,
  position: [3, 2],
  path: [
    [2, 2],
    [3, 2],
  ],
  obstacles: [],
  coins: [[1, 4]],
  treasure: null,
  known: [[3, 2]],
  collected: 1,
  moves_left: 71,
};

export const FLIGHT: FlightState = {
  game: "asteroid_run",
  player: 0,
  moves: 5,
  finished: false,
  last_action: "shoot",
  size: 8,
  ship: [7, 4],
  asteroids: [[3, 1]],
  wrecks: [[2, 4]],
  hit: [5, 4],
  row: 5,
  target: 30,
  shots: 2,
  max_shots: 3,
  recharge_in: 1,
};

export const decision = (move: number, rest: Partial<DecisionView> = {}): DecisionView => ({
  move,
  player: 0,
  observation: `Board before move ${move}`,
  state_key: "m........",
  legal: ["0", "1"],
  action: String(move),
  rewards: [0.5, -0.5],
  reason: "Centre first",
  errors: [],
  fallback: false,
  response_excerpt: "",
  latency_ms: 20,
  prompt_tokens: 100,
  completion_tokens: 10,
  ...rest,
});

const live = { every: null, numbers: [], delay_ms: 500 };
export const MATCH: MatchConfig = {
  kind: "match",
  name: "",
  game_id: "tic_tac_toe",
  difficulty: "easy",
  seed: 1,
  detail: null,
  live,
  players: ["human", "random"].map((agent_id) => ({ agent_id, model: null, strategy_id: null })),
};
export const SERIES: SeriesConfig = {
  kind: "series",
  name: "",
  game_id: "tic_tac_toe",
  difficulty: "easy",
  seed: 0,
  detail: null,
  live,
  agent_id: "fixed_rules",
  model: null,
  strategy_id: null,
  opponent_id: "random",
  games: 100,
};

export const METRICS: SeriesMetrics = {
  games: 100,
  outcome: 0.75,
  low: 0.66,
  high: 0.82,
  wins: 70,
  draws: 10,
  score: 0.75,
  reward: 0.5,
  moves: 4,
  total_moves: 400,
  invalid_attempts: 2,
  fallback_share: 0.01,
  decision_ms: 900,
  game_ms: 4000,
  prompt_tokens: 1000,
  completion_tokens: 200,
  endings: { win: 90, draw: 10 },
};
export const EXPERIMENT: ExperimentDetails = {
  id: ID,
  created_at: "2026-12-30T10:00:00Z",
  finished_at: "2026-12-30T10:01:00Z",
  status: "completed",
  error: "",
  config: SERIES,
  games: 100,
  verdict: null,
  progress: null,
  live: null,
  result: null,
  metrics: { play: METRICS },
};
