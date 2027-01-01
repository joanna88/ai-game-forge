import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { HumanControls } from "../features/playground/HumanControls";
import { Board } from "../games/Board";
import { FLIGHT, LINE, SNAKE, TREASURE } from "./samples";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

test("every game has a described board", () => {
  const four = { ...LINE, game: "connect_four" as const, board: Array(6).fill(Array(7).fill(-1)) };
  for (const [state, text] of [
    [LINE, "Tic Tac Toe board after 1 moves. Player 2 to move."],
    [{ ...four, last_action: null }, "Connect Four board after 1 moves. Player 2 to move."],
    [SNAKE, "Snake board after 1 moves. Food 0 of 10."],
    [TREASURE, "Treasure Hunt board after 1 moves. Coins 1, moves left 71."],
    [FLIGHT, "Asteroid Run board after 5 moves. Row 5 of 30, shots 2 of 3."],
  ] as const) {
    render(<Board state={state} />);
    expect(screen.getByRole("img", { name: text })).toBeTruthy();
    cleanup();
  }
});

test("a person can only choose legal places", () => {
  const onMove = vi.fn();
  render(<Board state={LINE} legal={["4"]} onMove={onMove} />);
  fireEvent.click(screen.getByRole("button", { name: "Play row 1, column 1" }));
  expect(onMove).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Play row 2, column 2" }));
  expect(onMove).toHaveBeenCalledWith("4");
});

test("a viewer gets no buttons", () => {
  render(<Board state={LINE} />);
  expect(screen.queryByRole("button")).toBeNull();
});

const snake = { game: "snake" as const, legal: ["up", "left", "right"], idle: "up" };

test("the snake waits for the first key, then turns or goes straight", () => {
  vi.useFakeTimers();
  const onMove = vi.fn();
  const view = render(<HumanControls {...snake} moves={0} onMove={onMove} />);
  act(() => vi.advanceTimersByTime(5000));
  expect(onMove).not.toHaveBeenCalled();
  fireEvent.keyDown(document.body, { key: "ArrowLeft" });
  act(() => vi.advanceTimersByTime(350));
  expect(onMove.mock.calls).toEqual([["left"]]);
  act(() => vi.advanceTimersByTime(5000));
  expect(onMove).toHaveBeenCalledOnce(); // one move per turn
  view.rerender(<HumanControls {...snake} moves={1} idle="left" onMove={onMove} />);
  act(() => vi.advanceTimersByTime(350));
  expect(onMove.mock.lastCall).toEqual(["left"]);
});

test("turning back is ignored", () => {
  vi.useFakeTimers();
  const onMove = vi.fn();
  render(<HumanControls {...snake} moves={0} onMove={onMove} />);
  fireEvent.keyDown(document.body, { key: "ArrowDown" });
  act(() => vi.advanceTimersByTime(350));
  expect(onMove.mock.calls).toEqual([["up"]]);
});

test("the spaceship flies straight, steers and shoots", () => {
  vi.useFakeTimers();
  const onMove = vi.fn();
  const flight = { game: "asteroid_run" as const, legal: ["left", "straight", "right", "shoot"], idle: "straight" };
  const view = render(<HumanControls {...flight} moves={0} onMove={onMove} />);
  fireEvent.keyDown(document.body, { key: "ArrowUp" });
  act(() => vi.advanceTimersByTime(350));
  view.rerender(<HumanControls {...flight} moves={1} onMove={onMove} />);
  act(() => vi.advanceTimersByTime(350));
  view.rerender(<HumanControls {...flight} moves={2} legal={["straight", "right"]} onMove={onMove} />);
  fireEvent.click(screen.getByRole("button", { name: "Go left" })); // the edge of the board
  act(() => vi.advanceTimersByTime(350));
  expect(onMove.mock.calls).toEqual([["shoot"], ["straight"], ["straight"]]);
});

test("in Treasure Hunt a legal key moves at once", () => {
  const onMove = vi.fn();
  render(
    <HumanControls game="treasure_hunt" legal={["up"]} moves={0} idle="straight" onMove={onMove} />,
  );
  fireEvent.keyDown(document.body, { key: "ArrowDown" });
  fireEvent.keyDown(document.body, { key: "ArrowUp" });
  expect(onMove.mock.calls).toEqual([["up"]]);
});
