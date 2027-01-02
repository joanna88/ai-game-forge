import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { App } from "../App";
import { live } from "../api/live";
import type { ExperimentDetails } from "../api/types";
import { done, failure, fakeBackend, FakeSocket, fakeSockets, ID } from "./helpers";
import {
  AGENTS,
  decision,
  EXPERIMENT,
  GAMES,
  LINE,
  MATCH,
  MODELS,
  SERIES,
} from "./samples";

beforeEach(fakeSockets);
afterEach(() => {
  cleanup();
  live.close();
});

const renderAt = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
const button = (name: string | RegExp) => screen.findByRole("button", { name });
const click = async (name: string | RegExp) => fireEvent.click(await button(name));
const base = { "GET /api/games": GAMES, "GET /api/agents": AGENTS, "GET /api/models": MODELS };
const view = { ...EXPERIMENT, config: MATCH, status: "running" };

test("a person plays in the Playground", async () => {
  const running = { id: ID, status: "running", error: "", seat: null, legal: [] };
  const calls = fakeBackend({
    ...base,
    "GET /api/experiments": [view],
    [`GET /api/experiments/${ID}/episodes`]: [],
    [`GET /api/matches/${ID}`]: {
      ...running,
      state: { ...LINE, moves: 0 },
      last: { game: 1, phase: "play", seat: 0 },
    },
    [`POST /api/matches/${ID}/actions`]: done,
  });
  renderAt("/playground");
  await screen.findByRole("img", { name: /board after 0 moves/ });
  expect(screen.queryByRole("group", { name: "Your move" })).toBeNull();
  // The connection can open a moment after the board is drawn.
  await waitFor(() => expect(FakeSocket.all).not.toHaveLength(0));

  const at = { experiment_id: ID };
  act(() =>
    FakeSocket.last.send([
      { number: 1, kind: "move", data: { ...decision(1), ...at, game: 1, state: LINE } },
      { number: 2, kind: "turn", data: { ...at, seat: 0, legal: ["4"] } },
    ]),
  );
  await click("Play row 2, column 2");
  await waitFor(() =>
    expect(calls.at(-1)).toMatchObject({ method: "POST", body: { seat: 0, action: "4" } }),
  );
  // Events of other games change nothing.
  act(() =>
    FakeSocket.last.send([
      { number: 3, kind: "move", data: { ...decision(2), experiment_id: "x", game: 1, state: { ...LINE, moves: 9 } } },
    ]),
  );
  expect(screen.getByRole("img", { name: /after 1 moves/ })).toBeTruthy();

  const asked = () => calls.filter(({ path }) => path === `/api/matches/${ID}`).length;
  const before = asked();
  act(() => FakeSocket.last.send([{ number: 9, kind: "progress", data: { ...at, done: 1, total: 1, phase: "play" } }]));
  await waitFor(() => expect(asked()).toBeGreaterThan(before)); // events 4 to 8 were lost
});

test("the Playground starts the chosen game", async () => {
  const calls = fakeBackend({
    ...base,
    "GET /api/experiments": [],
    "POST /api/matches": { id: ID },
  });
  renderAt("/playground");
  fireEvent.change(await screen.findByLabelText("Game"), { target: { value: "snake" } });
  fireEvent.change(screen.getByLabelText("Seed"), { target: { value: "7" } });
  await click("Start the game");
  await waitFor(() => expect(calls.some(({ method }) => method === "POST")).toBe(true));
  expect(calls.find(({ method }) => method === "POST")?.body).toMatchObject({
    kind: "match",
    game_id: "snake",
    seed: 7,
    players: [{ agent_id: "fixed_rules", model: null }],
  });
});

test("an LLM agent needs a model before it can start", async () => {
  fakeBackend({ ...base, "GET /api/experiments": [] });
  renderAt("/playground");
  fireEvent.change(await screen.findByLabelText(/^Player 1/), { target: { value: "llm" } });
  const start = (await button("Start the game")) as HTMLButtonElement;
  expect(start.disabled).toBe(true);
  fireEvent.change(await screen.findByLabelText("Model"), { target: { value: "ollama|qwen" } });
  expect(start.disabled).toBe(false);
});

test("an agent that does not know the next game is replaced", async () => {
  fakeBackend({ ...base, "GET /api/experiments": [] });
  renderAt("/playground");
  fireEvent.change(await screen.findByLabelText("Game"), { target: { value: "asteroid_run" } });
  fireEvent.change(screen.getByLabelText(/^Player/), { target: { value: "llm_rules" } });
  fireEvent.change(screen.getByLabelText("Game"), { target: { value: "snake" } });
  const player = screen.getByLabelText(/^Player/) as HTMLSelectElement;
  expect(player.value).toBe("fixed_rules");
  expect([...player.options].map(({ value }) => value)).not.toContain("llm_rules");
});

test("a learning agent offers its stored strategies", async () => {
  const strategy = {
    id: "abcdef12-0000", experiment_id: ID, parent_id: null, game_id: "tic_tac_toe", kind: "value",
    version: 3, status: "accepted", summary: "", created_at: EXPERIMENT.created_at, games: 1,
  };
  const other = { ...strategy, id: "other", kind: "reflective" };
  fakeBackend({ ...base, "GET /api/experiments": [], "GET /api/strategies": [strategy, other] });
  renderAt("/playground");
  fireEvent.change(await screen.findByLabelText(/^Player 1/), { target: { value: "score_table" } });
  expect(await screen.findByRole("option", { name: /^Version 3/ })).toBeTruthy();
  const choice = screen.getByLabelText("Strategy") as HTMLSelectElement;
  expect(choice.options).toHaveLength(2);
});

test("the builder shows an estimate and creates the experiment", async () => {
  const estimate = { games: 1000, seconds: 2, cost_usd: null, basis: "Trial.", warnings: ["Careful."] };
  const calls = fakeBackend({
    ...base,
    "POST /api/experiments/estimate": estimate,
    "POST /api/experiments": { id: ID },
    [`GET /api/experiments/${ID}`]: EXPERIMENT,
    [`GET /api/experiments/${ID}/trend`]: [],
    [`GET /api/experiments/${ID}/episodes`]: [],
  });
  renderAt("/experiments/new");
  expect(await screen.findByText("About 2.0 s", {}, { timeout: 3000 })).toBeTruthy();
  expect(screen.getByText(/Careful/)).toBeTruthy();
  await click("Start the experiment");
  expect(await screen.findByRole("heading", { name: "Fixed Rules in Tic Tac Toe" })).toBeTruthy();
  expect(calls.find(({ path, method }) => method === "POST" && path === "/api/experiments")?.body)
    .toEqual({ ...SERIES, games: 1000 });
});

test("a refused experiment explains why", async () => {
  fakeBackend({
    ...base,
    "POST /api/experiments/estimate": () => failure(422, "The strategy does not fit."),
    "POST /api/experiments": () => failure(429, "The queue is full."),
  });
  renderAt("/experiments/new");
  expect(await screen.findByText("The strategy does not fit.", {}, { timeout: 3000 })).toBeTruthy();
  await click("Start the experiment");
  expect(await screen.findByText("The queue is full.")).toBeTruthy();
});

const details = (item: Partial<ExperimentDetails>) => ({
  [`GET /api/experiments/${ID}`]: { ...EXPERIMENT, ...item },
  [`GET /api/experiments/${ID}/trend`]: [],
  [`GET /api/experiments/${ID}/episodes`]: [],
  "GET /api/strategies": [],
});

test("a running experiment can be steered and watched", async () => {
  const calls = fakeBackend({
    ...details({ status: "running", finished_at: null, progress: { done: 5, total: 100, phase: "play" } }),
    [`POST /api/experiments/${ID}/control`]: done,
  });
  renderAt(`/experiments/${ID}`);
  expect(await screen.findByText("5 of 100 games")).toBeTruthy();
  await click("Watch the next game");
  expect(await screen.findByText("The next game will be shown below.")).toBeTruthy();
  expect(calls.find(({ method }) => method === "POST")?.body).toEqual({ action: "watch_next", delay_ms: 0 });
  act(() =>
    FakeSocket.last.send([
      { number: 1, kind: "progress", data: { experiment_id: ID, done: 6, total: 100, phase: "play" } },
      {
        number: 2,
        kind: "move",
        data: { ...decision(1), game: 7, state: LINE, experiment_id: ID },
      },
    ]),
  );
  expect(screen.getByText("6 of 100 games")).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Watched game 7" })).toBeTruthy();
  expect(screen.getByText("Centre first")).toBeTruthy();
});

test("the verdict is shown with its interval and warnings", async () => {
  const comparison = {
    games: 40, before: 0.5, after: 0.55, difference: 0.05, low: -0.1, high: 0.2,
    verdict: "no_evidence" as const, explanation: "It may be chance.",
  };
  const result = {
    comparison, random_outcome: 0.4, fallback_before: 0, fallback_after: 0, final_version: 0,
    rounds: [], warnings: ["Only 40 test games."],
  };
  fakeBackend(details({ result }));
  renderAt(`/experiments/${ID}`);
  expect(await screen.findByText("No evidence of improvement")).toBeTruthy();
  expect(screen.getByText("(95% interval −0.10 to +0.20)")).toBeTruthy();
  expect(screen.getByText(/Only 40 test games/)).toBeTruthy();
  expect(screen.getByText("Win: 70, Loss: 20, Draw: 10")).toBeTruthy();
});

test("deleting needs a second click", async () => {
  const calls = fakeBackend({
    ...details({}),
    [`DELETE /api/experiments/${ID}`]: done,
    "GET /api/experiments": [],
  });
  renderAt(`/experiments/${ID}`);
  await click("Delete");
  expect(calls.some(({ method }) => method === "DELETE")).toBe(false);
  await click("Yes, delete");
  expect(await screen.findByText(/No experiments yet/)).toBeTruthy();
});

const attack = '<img src=x onerror="alert(1)">';
const replayed = {
  [`GET /api/experiments/${ID}`]: EXPERIMENT,
  "GET /api/episodes/5/replay": [0, 1, 2].map((moves) => ({ ...LINE, moves })),
  "GET /api/episodes/5/decisions": [
    decision(1, { reason: attack, errors: ["Not a legal move"], fallback: true }),
    decision(2, { reason: null, errors: null, fallback: null, response_excerpt: null, latency_ms: null }),
  ],
};

test("a replay shows boards and what is known about each decision", async () => {
  fakeBackend(replayed);
  renderAt(`/experiments/${ID}/games/5`);
  expect(await screen.findByText("Move 0 of 2")).toBeTruthy();
  await click("Forward →");
  expect(screen.getByRole("img", { name: /after 1 moves/ })).toBeTruthy();
  expect(screen.getByText("Board before move 1")).toBeTruthy();
  expect(screen.getByText("Not a legal move")).toBeTruthy();
  expect(screen.getByText(/Drawn at random/)).toBeTruthy();
  expect(screen.getByText(/not a record of how the agent really/)).toBeTruthy();
  // Text from a model is only text.
  expect(screen.getByText(attack)).toBeTruthy();
  expect(document.querySelector("img[src]")).toBeNull();

  fireEvent.change(screen.getByLabelText("Position in the game"), { target: { value: "2" } });
  expect(screen.getByText(/Details of this decision were not stored/)).toBeTruthy();
  expect((screen.getByRole("button", { name: "Forward →" }) as HTMLButtonElement).disabled).toBe(true);
});

test("a replay plays by itself to the end", async () => {
  fakeBackend(replayed);
  renderAt(`/experiments/${ID}/games/5`);
  fireEvent.change(await screen.findByLabelText("Speed"), { target: { value: "120" } });
  await click("Play");
  expect(await screen.findByText("Move 2 of 2")).toBeTruthy();
  expect(await button("Play again")).toBeTruthy();
});

test("an unfair comparison is not shown as a difference", async () => {
  const item = {
    id: ID, name: "First", game_id: "snake", agent_id: "llm", model: "a/b", phase: "play",
    metrics: EXPERIMENT.metrics.play, against_first: null, problem: "",
  };
  const calls = fakeBackend({
    "GET /api/experiments/compare": [item, { ...item, id: "2", name: "Second", problem: "Different games." }],
  });
  renderAt("/experiments/compare?ids=1&ids=2");
  expect(await screen.findByText("Not comparable: Different games.")).toBeTruthy();
  expect(calls[0]?.path).toBe("/api/experiments/compare?ids=1&ids=2");
});

test("changed lessons are marked", async () => {
  const description = {
    kind: "reflective", episodes: 10, lessons: ["Block", "Centre"], added_lessons: ["Centre"],
    removed_lessons: ["Hurry"], situations: 0, new_situations: 0, changed_choices: 0, common: [],
    has_parent: true,
  };
  fakeBackend({
    [`GET /api/strategies/${ID}`]: {
      id: ID, experiment_id: ID, parent_id: null, game_id: "snake", kind: "reflective", version: 2,
      status: "accepted", summary: "One new.", validation_outcome: 0.5, description,
    },
  });
  renderAt(`/strategies/${ID}`);
  expect((await screen.findByText("New:")).parentElement?.textContent).toBe("New: Centre");
  expect(screen.getByText("Hurry")).toBeTruthy();
});

const manager = {
  ...base,
  "GET /api/strategies": [],
  "GET /api/models/downloads": { state: "idle", repo_id: "", done_bytes: 0, total_bytes: 0, message: "" },
};

test("a model can be tested and chosen", async () => {
  const calls = fakeBackend({
    ...manager,
    "POST /api/models/test": {
      valid: false, action: null, reason: "", error: "Not JSON", response_excerpt: "hello",
      latency_ms: 800, prompt_tokens: 10, completion_tokens: 2,
    },
    "PUT /api/models/active": done,
  });
  renderAt("/models-agents");
  await click("Choose qwen");
  fireEvent.change(screen.getByLabelText("Temperature"), { target: { value: "1" } });
  await click("Test");
  expect(await screen.findByText(/not a valid move: Not JSON/)).toBeTruthy();
  await click("Use as default");
  await waitFor(() => expect(calls.find(({ method }) => method === "PUT")?.body).toEqual({
    provider: "ollama",
    settings: { model: "qwen", temperature: 1, max_tokens: 200, timeout_seconds: 30 },
  }));
});

test("nothing is downloaded before consent to exactly what was shown", async () => {
  const plan = {
    repo_id: "a/b", revision: "abc", license: "mit", files: [{ name: "m.safetensors", size: 5e8 }],
    gguf_files: [], total_bytes: 5e8, free_bytes: 9e9, fits_on_disk: true,
  };
  const calls = fakeBackend({
    ...manager,
    "POST /api/models/downloads/plan": plan,
    "POST /api/models/downloads": { state: "running", repo_id: "a/b", done_bytes: 0, total_bytes: 5e8, message: "" },
  });
  renderAt("/models-agents");
  fireEvent.change(await screen.findByLabelText("Repository"), { target: { value: "a/b" } });
  await click("Check size");
  const agree = await button("Download 500 MB");
  const started = () => calls.find(({ method, path }) => method === "POST" && path.endsWith("/downloads"));
  expect(started()).toBeUndefined();
  fireEvent.click(agree);
  await waitFor(() => expect(started()?.body).toEqual({
    repo_id: "a/b", gguf_file: null, confirmed_revision: "abc", confirmed_bytes: 5e8,
  }));
});

test("a broken view does not take the navigation away", async () => {
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  fakeBackend(details({ metrics: null as never }));
  renderAt(`/experiments/${ID}`);
  expect(await screen.findByText(/This view has stopped working/)).toBeTruthy();
  fireEvent.click(within(screen.getByRole("navigation")).getByRole("link", { name: "Playground" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Playground" })).toBeTruthy();
});

test("old results are deleted only after a second confirmation", async () => {
  let left = 2;
  const calls = fakeBackend({
    ...base,
    "GET /api/experiments": [],
    "GET /api/storage": { database_bytes: 5e8, free_bytes: 2e10 },
    "GET /api/storage/old": () => ({ experiments: left, games: 400 }),
    "DELETE /api/storage/old": () => {
      left = 0;
      return { experiments: 2, games: 400 };
    },
  });
  const deleted = () => calls.filter(({ method }) => method === "DELETE").map(({ path }) => path);
  renderAt("/experiments");
  await screen.findByText(/Results take 500 MB. Free on the disk: 20.0 GB/);
  await click("Delete");
  await click("Keep");
  await click("Delete");
  // Another age needs a new confirmation.
  fireEvent.change(screen.getByLabelText(/Older than/), { target: { value: "7" } });
  await screen.findByRole("button", { name: "Delete" });
  expect(screen.queryByRole("button", { name: "Yes, delete" })).toBeNull();
  await click("Delete");
  expect(deleted()).toEqual([]);
  await click("Yes, delete");
  await screen.findByText("Nothing that old.");
  expect(deleted()).toEqual(["/api/storage/old?kind=experiments&older_than_days=7"]);
});
