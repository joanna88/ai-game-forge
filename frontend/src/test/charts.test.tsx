import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { AgentResult } from "../api/types";
import { OutcomeBars } from "../charts/OutcomeBars";
import { GameCard } from "../features/dashboard/GameCard";
import { ID } from "./helpers";

const result = (agent_id: string, outcome: number, index = 0): AgentResult => ({
  experiment_id: ID.slice(0, -1) + index,
  name: "",
  created_at: "2026-12-30T10:00:00Z",
  game_id: "snake",
  difficulty: "easy",
  opponent_id: "random",
  agent_id,
  model: null,
  phase: "test",
  games: 100,
  outcome,
});

const show = (history: AgentResult[]) =>
  render(
    <MemoryRouter>
      <GameCard
        game={{ game_id: "snake", games: 100, outcome: 0.5, best: history[0] ?? null, history }}
      />
    </MemoryRouter>,
  );

beforeEach(() => {
  // Charts are drawn only in a box with a size, and jsdom has no layout.
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(400);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(160);
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

test("a few columns are labelled with the agent and the outcome", async () => {
  show([result("score_table", 0.96), result("random", 0, 1)]);
  expect(await screen.findByText("Random")).toBeTruthy();
  expect(screen.getByText("Score Table", { selector: "tspan" })).toBeTruthy();
  expect(screen.getByText("0.00")).toBeTruthy();
});

test("many columns have no labels that would overlap", async () => {
  const { container } = show(Array.from({ length: 6 }, (_, index) => result("random", 0.1, index)));
  await vi.waitFor(() => expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(6));
  expect(screen.queryByText("0.10", { selector: "tspan" })).toBeNull();
});

test("a bar tells its outcome, games and interval", () => {
  render(<OutcomeBars bars={[{ id: "a", label: "Random", outcome: 0.47, low: 0.38, high: 0.57, games: 100 }]} />);
  expect(screen.getByTitle("Random: 0.47, 100 games, 95% interval 0.38 to 0.57")).toBeTruthy();
});
