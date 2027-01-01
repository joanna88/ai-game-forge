import { vi } from "vitest";

import type { LiveEvent } from "../api/types";

export const ID = "11111111-1111-4111-8111-111111111111";

type Answer = unknown | ((body: unknown, path: string) => unknown);

/** A request the page has made. */
export interface Call {
  method: string;
  path: string;
  body: unknown;
}

/**
 * Replaces the backend. Keys look like "GET /api/games"; the query is left out.
 * An answer can be a value, a `Response` or a function; unknown addresses return 404.
 */
export function fakeBackend(answers: Record<string, Answer>): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const body: unknown = init?.body ? JSON.parse(init.body as string) : undefined;
    calls.push({ method, path, body });
    const answer = answers[`${method} ${path.split("?")[0]}`];
    const value =
      typeof answer === "function" ? (answer as (b: unknown, p: string) => unknown)(body, path) : answer;
    if (value instanceof Response) return value;
    if (value === undefined) {
      return Response.json({ error: { code: "not_found", message: "Not found." } }, { status: 404 });
    }
    return Response.json(value);
  });
  return calls;
}

export const failure = (status: number, message: string) =>
  Response.json({ error: { code: "x", message } }, { status });
export const done = () => new Response(null, { status: 204 });

/** Stands in for the browser's WebSocket; tests play the server. */
export class FakeSocket {
  static all: FakeSocket[] = [];
  static get last(): FakeSocket {
    const socket = FakeSocket.all.at(-1);
    if (socket === undefined) throw new Error("No connection was opened");
    return socket;
  }
  onmessage: ((message: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  constructor(readonly url: URL) {
    FakeSocket.all.push(this);
  }
  close() {
    this.onclose?.();
  }
  send(events: Partial<LiveEvent>[]) {
    this.onmessage?.({ data: JSON.stringify({ events }) });
  }
}

export function fakeSockets() {
  FakeSocket.all = [];
  vi.stubGlobal("WebSocket", FakeSocket);
}
