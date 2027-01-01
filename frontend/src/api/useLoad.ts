import { useCallback, useEffect, useState } from "react";

import { messageOf } from "./client";

interface Loaded<T> {
  /** Data for the current argument, or `null` until it arrives. */
  data: T | null;
  /** Why the latest attempt failed. Older data stays available. */
  error: string | null;
  reload: () => void;
}

/**
 * Loads data when the component appears and whenever `argument` changes.
 * `load` has to be a function defined outside components. `null` loads nothing.
 */
export function useLoad<T, A extends string | number>(
  load: (argument: A) => Promise<T>,
  argument: A | null,
): Loaded<T> {
  const [result, setResult] = useState<{ argument: A; data: T | null; error: string | null }>();
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (argument === null) return;
    let active = true;
    load(argument).then(
      (data) => active && setResult({ argument, data, error: null }),
      (cause: unknown) =>
        active &&
        setResult((old) => ({
          argument,
          data: old?.argument === argument ? old.data : null,
          error: messageOf(cause),
        })),
    );
    return () => {
      active = false;
    };
  }, [load, argument, attempt]);
  const reload = useCallback(() => setAttempt((n) => n + 1), []);
  const current = result?.argument === argument ? result : undefined;
  return { data: current?.data ?? null, error: current?.error ?? null, reload };
}
