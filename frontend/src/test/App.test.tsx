import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, test } from "vitest";

import { App } from "../App";
import { ApiError, startSession } from "../api/client";
import { live } from "../api/live";
import type { AgentResult, DashboardData } from "../api/types";
import { SessionGate } from "../components/SessionGate";
import { done, failure, fakeBackend, FakeSocket, fakeSockets, ID } from "./helpers";
import { EXPERIMENT } from "./samples";

const SYSTEM = {
  version: "0.1.0",
  uptime_seconds: 3700,
  database: { status: "ok", revision: "0004" },
};
const BEST: AgentResult = {
  experiment_id: ID,
  name: "",
  created_at: "2026-12-30T10:00:00Z",
  game_id: "snake",
  difficulty: "easy",
  opponent_id: "random",
  agent_id: "learning_value",
  model: null,
  phase: "test",
  games: 100,
  outcome: 0.96,
};
const LAB: DashboardData = {
  experiments: 2,
  games: 12_345,
  queued: 1,
  active: [
    { experiment_id: ID, kind: "match", status: "running", game_id: "snake", agents: ["human"] },
  ],
  outcome: 0.61,
  by_game: [{ game_id: "snake", games: 200, outcome: 0.5, best: BEST, history: [BEST] }],
};
const answers = {
  "GET /api/system": SYSTEM,
  "GET /api/dashboard": LAB,
  "GET /api/experiments": (_: unknown, path: string) =>
    path.includes("kind=matches") ? [] : [EXPERIMENT],
};

beforeEach(() => {
  fakeSockets();
  fakeBackend(answers);
});
afterEach(() => {
  cleanup();
  live.close();
  window.history.replaceState(null, "", "/");
});

const renderAt = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );

test("navigation leads to the four areas", async () => {
  renderAt("/");
  for (const name of ["Playground", "Experiments", "Models & Agents", "Dashboard"]) {
    fireEvent.click(await screen.findByRole("link", { name }));
    expect(await screen.findByRole("heading", { level: 1, name })).toBeTruthy();
  }
});

test("dashboard shows the state of the application", async () => {
  renderAt("/");
  expect(await screen.findByText("12.3K")).toBeTruthy();
  expect(screen.getByText("0.61")).toBeTruthy();
  expect(screen.getByText("1 in the queue")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Human" }).getAttribute("href")).toBe("/playground");
  expect(screen.getByText("0.96")).toBeTruthy();
  expect(screen.getByText("100 games, easy, after learning")).toBeTruthy();
  expect(await screen.findByRole("link", { name: "Rule-Based in Tic Tac Toe" })).toBeTruthy();
  expect(await screen.findByText(/database schema 0004/)).toBeTruthy();
});

test("dashboard of an empty application invites to start", async () => {
  const empty = { ...LAB, experiments: 0, games: 0, outcome: null, active: [], by_game: [] };
  fakeBackend({ ...answers, "GET /api/dashboard": empty, "GET /api/experiments": [] });
  renderAt("/");
  expect(await screen.findByRole("link", { name: "Create the first one" })).toBeTruthy();
  expect(screen.getByText("Nobody")).toBeTruthy();
});

test("dashboard does not hide a database failure", async () => {
  const database = { status: "error", revision: null };
  fakeBackend({ "GET /api/system": { ...SYSTEM, database }, "GET /api/dashboard": () => failure(500, "Broken.") });
  renderAt("/");
  expect(await screen.findByText(/The database does not respond/)).toBeTruthy();
  expect(screen.getByText("Broken.")).toBeTruthy();
});

test("a lost connection is announced", async () => {
  renderAt("/");
  await screen.findByRole("heading", { level: 1 });
  FakeSocket.last.close();
  expect(await screen.findByText(/Connection lost/)).toBeTruthy();
});

test("unknown address has a clear message", async () => {
  renderAt("/missing");
  expect(await screen.findByRole("heading", { level: 1, name: "Page not found" })).toBeTruthy();
});

test("token is sent and removed from the address", async () => {
  window.history.replaceState(null, "", "/experiments/compare?ids=1#token=abc");
  const calls = fakeBackend({
    "POST /api/session": () => {
      expect(window.location.hash).toBe("");
      return done();
    },
  });
  await startSession();
  expect(calls[0]?.body).toEqual({ token: "abc" });
  expect(window.location.pathname + window.location.search).toBe("/experiments/compare?ids=1");
});

test("without a session instructions are shown instead of the app", async () => {
  const session = Promise.reject(new ApiError(401, "unauthorized", "No session"));
  render(<SessionGate session={session}>content</SessionGate>);
  expect(await screen.findByText("Open the link from the terminal")).toBeTruthy();
  expect(screen.queryByText("content")).toBeNull();
});

test("valid session reveals the app", async () => {
  render(<SessionGate session={Promise.resolve()}>content</SessionGate>);
  expect(await screen.findByText("content")).toBeTruthy();
});
