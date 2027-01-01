import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { LiveConnection } from "../api/live";
import { done, failure, fakeBackend, FakeSocket, fakeSockets } from "./helpers";

let connection: LiveConnection;
const event = vi.fn();
const sync = vi.fn();
const move = (number: number) => ({ number, kind: "progress" as const });

beforeEach(() => {
  vi.useFakeTimers();
  fakeSockets();
  fakeBackend({ "GET /api/session": done });
  event.mockReset();
  sync.mockReset();
  connection = new LiveConnection();
  connection.listen({ event, sync });
});
afterEach(() => {
  connection.close();
  vi.useRealTimers();
});

test("the state is fetched as soon as the connection works", () => {
  expect(FakeSocket.last.url.href).toMatch(/^ws:.*\/api\/live$/);
  expect(sync).not.toHaveBeenCalled();
  FakeSocket.last.send([]);
  expect(sync).toHaveBeenCalledOnce();
  expect(connection.status).toBe("live");
});

test("events arrive in order and a gap fetches the state again", () => {
  FakeSocket.last.send([]);
  FakeSocket.last.send([move(7), move(8)]);
  expect(sync).toHaveBeenCalledOnce();
  FakeSocket.last.send([move(11)]);
  expect(sync).toHaveBeenCalledTimes(2);
  expect(event.mock.calls.map(([item]) => item.number)).toEqual([7, 8, 11]);
});

test("a lost connection returns and restores the state", async () => {
  FakeSocket.last.send([]);
  FakeSocket.last.close();
  expect(connection.status).toBe("offline");
  await vi.advanceTimersByTimeAsync(500);
  expect(FakeSocket.all).toHaveLength(2);
  FakeSocket.last.send([]);
  // Numbers start again after a restart; that is not a gap.
  FakeSocket.last.send([move(1)]);
  expect(connection.status).toBe("live");
  expect(sync).toHaveBeenCalledTimes(2);
});

test("attempts become less frequent", async () => {
  for (const wait of [500, 1000, 2000]) {
    const before = FakeSocket.all.length;
    FakeSocket.last.close();
    await vi.advanceTimersByTimeAsync(wait - 1);
    expect(FakeSocket.all).toHaveLength(before);
    await vi.advanceTimersByTimeAsync(1);
    expect(FakeSocket.all).toHaveLength(before + 1);
  }
});

test("a restarted backend ends the attempts", async () => {
  fakeBackend({ "GET /api/session": () => failure(401, "No session") });
  FakeSocket.last.close();
  await vi.advanceTimersByTimeAsync(60_000);
  expect(connection.status).toBe("signed_out");
  expect(FakeSocket.all).toHaveLength(1);
});
