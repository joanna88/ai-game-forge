import { expect, test } from "vitest";

import type { LiveEvent, MoveMade, TrendPoint } from "../api/types";
import { smooth } from "../charts/data";
import { NEW_DRAFT, parseNumbers, toConfig, toDraft } from "../features/experiments/config";
import { follow, isNewer } from "../features/playground/useLiveGame";
import { actionName, duration, endingFor, endingsText, signed } from "../format";
import { ID } from "./helpers";
import { decision, LINE, METRICS } from "./samples";

const point = (phase: string, outcome: number, games = 1): TrendPoint => ({
  phase,
  first: 1,
  last: 1,
  games,
  outcome,
  win_rate: outcome,
  score: 0,
  moves: 1,
  decision_ms: 1,
  tokens: null,
});

test("single games are averaged, large groups stay as they are", () => {
  const ones = smooth(Array.from({ length: 30 }, (_, i) => point("play", i < 15 ? 0 : 1)));
  expect(ones[19]?.outcome).toBe(0.5); // games 11 to 20
  expect(ones[29]?.outcome).toBe(1);
  expect(smooth([point("play", 0, 50), point("play", 1, 50)]).map((p) => p.outcome)).toEqual([0, 1]);
});

test("averages do not mix phases or rounds", () => {
  const points = [point("validation", 0), point("train", 1), point("validation", 1)];
  expect(smooth(points).map((p) => p.outcome)).toEqual([0, 1, 1]);
});

test("numbers of games are read from text", () => {
  expect(parseNumbers("1, 500 1000")).toEqual([1, 500, 1000]);
  for (const wrong of ["", "1, x", "0", "1.5", "-3"]) expect(parseNumbers(wrong)).toBeNull();
});

test("the form becomes settings and back", () => {
  const draft = { ...NEW_DRAFT, watch: "numbers" as const, numbers: "1, 5" };
  const config = toConfig(draft);
  expect(config).toMatchObject({ kind: "series", games: 1000, live: { numbers: [1, 5], every: null } });
  expect(config).not.toHaveProperty("rounds");
  expect(config && toDraft(config)).toEqual(draft);
  const learning = toConfig({ ...NEW_DRAFT, kind: "learning" });
  expect(learning).toMatchObject({ kind: "learning", rounds: 3 });
  expect(learning).not.toHaveProperty("games");
  expect(toConfig({ ...NEW_DRAFT, games: Number.NaN })).toBeNull();
});

const board = (moves: number) => ({ ...LINE, moves });
const made = (move: number, game = 1): LiveEvent => ({
  number: move,
  kind: "move",
  data: { ...decision(move), game, state: board(move), experiment_id: ID },
});

test("moves build up a game and a new game starts afresh", () => {
  let game = follow({ board: null, last: null, moves: [], turn: null }, made(1));
  game = follow(game, made(2));
  expect(game.moves.map(({ move }) => move)).toEqual([1, 2]);
  game = follow(game, {
    number: 3,
    kind: "turn",
    data: { seat: 0, legal: ["1"], experiment_id: ID },
  });
  expect(game.turn?.legal).toEqual(["1"]);
  game = follow(game, made(1, 2));
  expect([game.moves.length, game.turn]).toEqual([1, null]);
});

test("an older picture never replaces a newer one", () => {
  const seen = follow({ board: null, last: null, moves: [], turn: null }, made(3));
  const fetched = (moves: number, game: number) => ({
    state: board(moves),
    last: { game, move: moves } as MoveMade,
  });
  expect(isNewer(fetched(2, 1), seen)).toBe(false);
  expect(isNewer(fetched(4, 1), seen)).toBe(true);
  expect(isNewer(fetched(1, 2), seen)).toBe(true);
});

test("texts", () => {
  expect(actionName("tic_tac_toe", "5")).toBe("row 2, column 3");
  expect(actionName("connect_four", "0")).toBe("column 1");
  expect(endingFor("win", 0)).toBe("Loss");
  expect(endingsText(METRICS)).toBe("Win: 70, Loss: 20, Draw: 10");
  expect([0.2, 1500, 90_000, 7_260_000].map(duration)).toEqual(["<1 ms", "1.5 s", "2 min", "2 h 1 min"]);
  expect([signed(-0.01), signed(0.5)]).toEqual(["−0.01", "+0.50"]);
});
