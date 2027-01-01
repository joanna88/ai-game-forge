import { useEffect, useEffectEvent, useSyncExternalStore } from "react";

import { ApiError, checkSession } from "./client";
import type { LiveEvent } from "./types";

export type LiveStatus = "connecting" | "live" | "offline" | "signed_out";

export interface LiveListener {
  event?: (event: LiveEvent) => void;
  /** Called when events may have been missed, so the current state has to be fetched. */
  sync?: () => void;
}

const FIRST_RETRY_MS = 500;
const MAX_RETRY_MS = 10_000;

/** One connection shared by the whole page. It opens with the first listener. */
export class LiveConnection {
  status: LiveStatus = "connecting";
  private listeners = new Set<LiveListener>();
  private watchers = new Set<() => void>();
  private socket: WebSocket | null = null;
  private last: number | null = null;
  private retry = FIRST_RETRY_MS;
  private timer: ReturnType<typeof setTimeout> | undefined;

  listen(listener: LiveListener): () => void {
    this.listeners.add(listener);
    if (this.socket === null && this.timer === undefined) this.open();
    return () => {
      this.listeners.delete(listener);
    };
  }

  watchStatus = (changed: () => void): (() => void) => {
    this.watchers.add(changed);
    return () => this.watchers.delete(changed);
  };

  close(): void {
    clearTimeout(this.timer);
    this.timer = undefined;
    const socket = this.socket;
    this.socket = null;
    socket?.close();
  }

  private open(): void {
    const address = new URL("/api/live", window.location.href);
    address.protocol = address.protocol.replace("http", "ws");
    const socket = new WebSocket(address);
    this.socket = socket;
    this.last = null;
    socket.onmessage = ({ data }: MessageEvent<string>) => {
      if (this.socket === socket) this.receive((JSON.parse(data) as { events: LiveEvent[] }).events);
    };
    socket.onclose = () => {
      if (this.socket !== socket) return;
      this.socket = null;
      void this.reconnect();
    };
  }

  private receive(events: LiveEvent[]): void {
    if (this.status !== "live") {
      // The first message only says that the connection works.
      this.retry = FIRST_RETRY_MS;
      this.setStatus("live");
      this.sync();
    }
    for (const event of events) {
      if (this.last !== null && event.number !== this.last + 1) this.sync();
      this.last = event.number;
      for (const listener of [...this.listeners]) listener.event?.(event);
    }
  }

  private async reconnect(): Promise<void> {
    this.setStatus("offline");
    this.timer = setTimeout(async () => {
      try {
        await checkSession();
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) {
          // The backend was restarted, so the old session is gone for good.
          this.setStatus("signed_out");
          return;
        }
      }
      if (this.timer === undefined) return;
      this.timer = undefined;
      this.open();
    }, this.retry);
    this.retry = Math.min(this.retry * 2, MAX_RETRY_MS);
  }

  private sync(): void {
    for (const listener of [...this.listeners]) listener.sync?.();
  }

  private setStatus(status: LiveStatus): void {
    this.status = status;
    for (const changed of this.watchers) changed();
  }
}

/** The connection used by the whole page. */
export const live = new LiveConnection();

/** Receive live events for as long as the component is on the page. */
export function useLive({ event, sync }: LiveListener): void {
  const onEvent = useEffectEvent((item: LiveEvent) => event?.(item));
  const onSync = useEffectEvent(() => sync?.());
  useEffect(() => live.listen({ event: (item) => onEvent(item), sync: () => onSync() }), []);
}

/** State of the live connection, kept up to date. */
export function useLiveStatus(): LiveStatus {
  return useSyncExternalStore(live.watchStatus, () => live.status);
}
