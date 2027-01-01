import { useCallback, useEffect, useRef } from "react";

/** Returns a function that calls `action` at most once per `ms`, always also after the last call. */
export function useThrottled(action: () => void, ms: number): () => void {
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(
    () => () => {
      clearTimeout(timer.current);
      timer.current = undefined;
    },
    [],
  );
  return useCallback(() => {
    timer.current ??= setTimeout(() => {
      timer.current = undefined;
      action();
    }, ms);
  }, [action, ms]);
}
