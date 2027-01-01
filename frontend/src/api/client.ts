import type {
  AgentView,
  ComparedExperiment,
  DashboardData,
  DecisionView,
  BoardState,
  DownloadView,
  EpisodeView,
  Estimate,
  ExperimentConfig,
  ExperimentDetails,
  ExperimentView,
  GameView,
  MatchConfig,
  MatchView,
  ModelChoice,
  ModelTestResult,
  ModelsView,
  OldResults,
  PlanView,
  StorageView,
  StrategyDetails,
  StrategyView,
  SystemStatus,
  TrendPoint,
} from "./types";

/** Error returned by the API, or no connection (status 0). */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

/** Text to show for any error. */
export function messageOf(error: unknown): string {
  return error instanceof ApiError ? error.message : "Unknown error.";
}

/** Sends a request and turns every failure into an `ApiError`. */
async function request(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new ApiError(0, "offline", "Cannot reach the backend.");
  }
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as {
      error?: { code: string; message: string; details?: { field: string }[] };
    } | null;
    const fields = body?.error?.details?.map(({ field }) => field.split(".").pop()) ?? [];
    throw new ApiError(
      response.status,
      body?.error?.code ?? "unknown",
      (body?.error?.message ?? "The backend returned an unexpected response.") +
        (fields.length > 0 ? ` Check: ${fields.join(", ")}.` : ""),
    );
  }
  return response;
}

/** Reads data. */
async function get<T>(path: string): Promise<T> {
  return (await (await request(path)).json()) as T;
}

/** Sends a change, with its data as JSON. */
async function send(method: string, path: string, body?: unknown): Promise<Response> {
  return request(path, {
    method,
    ...(body !== undefined && {
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  });
}

/** Sends a change and reads the answer. */
async function post<T>(path: string, body: unknown): Promise<T> {
  return (await (await send("POST", path, body)).json()) as T;
}

// Identifiers can come from the address of the page, so they are always encoded.
export const getSystemStatus = () => get<SystemStatus>("/api/system");
export const getDashboard = () => get<DashboardData>("/api/dashboard");
export const getGames = () => get<GameView[]>("/api/games");
export const getAgents = () => get<AgentView[]>("/api/agents");

export const EXPERIMENTS_PAGE = 20;
export const getExperiments = (offset: number) =>
  get<ExperimentView[]>(`/api/experiments?limit=${EXPERIMENTS_PAGE}&offset=${offset}`);
export const getExperiment = (id: string) => get<ExperimentDetails>(`/api/experiments/${encodeURIComponent(id)}`);
export const getTrend = (id: string) => get<TrendPoint[]>(`/api/experiments/${encodeURIComponent(id)}/trend`);
export const createExperiment = (config: ExperimentConfig) =>
  post<{ id: string }>("/api/experiments", config);
export const estimateExperiment = (config: ExperimentConfig) =>
  post<Estimate>("/api/experiments/estimate", config);
export const deleteExperiment = (id: string) => send("DELETE", `/api/experiments/${encodeURIComponent(id)}`);
export const compareExperiments = (query: string) =>
  get<ComparedExperiment[]>(`/api/experiments/compare?${query}`);
export const exportUrl = (id: string, format: "json" | "csv") =>
  `/api/experiments/${encodeURIComponent(id)}/export?format=${format}`;

export const getStorage = () => get<StorageView>("/api/storage");
/** `query` holds the kind and age. */
export const countOld = (query: string) => get<OldResults>(`/api/storage/old?${query}`);
export const deleteOld = (query: string) => send("DELETE", `/api/storage/old?${query}`);

export type ExperimentAction = "pause" | "resume" | "stop" | "watch_next" | "set_delay";
export const controlExperiment = (id: string, action: ExperimentAction, delay_ms = 0) =>
  send("POST", `/api/experiments/${encodeURIComponent(id)}/control`, { action, delay_ms });

export const EPISODES_PAGE = 20;
/** `query` holds the experiment and paging, see `episodesQuery`. */
export const getEpisodes = (query: string) => get<EpisodeView[]>(`/api/experiments/${query}`);
export const episodesQuery = (id: string, phase: string, offset: number) =>
  `${encodeURIComponent(id)}/episodes?limit=${EPISODES_PAGE}&offset=${offset}` + (phase ? `&phase=${phase}` : "");
export const getReplay = (id: string) => get<BoardState[]>(`/api/episodes/${encodeURIComponent(id)}/replay`);
export const getDecisions = (id: string) => get<DecisionView[]>(`/api/episodes/${encodeURIComponent(id)}/decisions`);

export const getStrategies = (query: string) => get<StrategyView[]>(`/api/strategies?${query}`);
export const getStrategy = (id: string) => get<StrategyDetails>(`/api/strategies/${encodeURIComponent(id)}`);

export const getMatches = () =>
  get<ExperimentView<MatchConfig>[]>("/api/experiments?kind=matches&limit=8");
export const startMatch = (config: MatchConfig) => post<{ id: string }>("/api/matches", config);
export const getMatch = (id: string) => get<MatchView>(`/api/matches/${encodeURIComponent(id)}`);
export const makeMove = (id: string, seat: number, action: string) =>
  send("POST", `/api/matches/${encodeURIComponent(id)}/actions`, { seat, action });
export type MatchAction = "pause" | "resume" | "stop" | "set_delay";
export const controlMatch = (id: string, action: MatchAction, delay_ms = 0) =>
  send("POST", `/api/matches/${encodeURIComponent(id)}/control`, { action, delay_ms });

export const getModels = () => get<ModelsView>("/api/models");
export const setActiveModel = (choice: ModelChoice) => send("PUT", "/api/models/active", choice);
export const testModel = (choice: ModelChoice) => post<ModelTestResult>("/api/models/test", choice);
export const planDownload = (repo_id: string, gguf_file: string | null) =>
  post<PlanView>("/api/models/downloads/plan", { repo_id, gguf_file });
export const startDownload = (plan: PlanView, gguf_file: string | null) =>
  post<DownloadView>("/api/models/downloads", {
    repo_id: plan.repo_id,
    gguf_file,
    confirmed_revision: plan.revision,
    confirmed_bytes: plan.total_bytes,
  });
export const getDownload = () => get<DownloadView>("/api/models/downloads");
export const cancelDownload = () => send("DELETE", "/api/models/downloads");

/** Fails with status 401 when there is no valid session. */
export const checkSession = () => request("/api/session");

/**
 * Signs in with the token from the address (#token=...) or checks the existing session.
 * The token is removed from the address bar before it is sent.
 */
export async function startSession(): Promise<void> {
  const token = new URLSearchParams(window.location.hash.slice(1)).get("token");
  if (token === null) {
    await checkSession();
    return;
  }
  window.history.replaceState(null, "", window.location.pathname + window.location.search);
  await send("POST", "/api/session", { token });
}
