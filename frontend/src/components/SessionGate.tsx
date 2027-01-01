import { type ReactNode, useEffect, useState } from "react";

import { ApiError } from "../api/client";

type State = "loading" | "ready" | ApiError;

interface Props {
  /** Sign-in in progress, started once when the page loads. */
  session: Promise<void>;
  children: ReactNode;
}

/** Shows the application only after the session is confirmed. */
export function SessionGate({ session, children }: Props) {
  const [state, setState] = useState<State>("loading");

  useEffect(() => {
    let active = true;
    session.then(
      () => active && setState("ready"),
      (error: unknown) =>
        active &&
        setState(error instanceof ApiError ? error : new ApiError(0, "unknown", "Unknown error.")),
    );
    return () => {
      active = false;
    };
  }, [session]);

  if (state === "ready") return children;
  if (state === "loading") return <p className="p-8 text-muted">Connecting to the application…</p>;

  const needsLink = state.status === 401;
  return (
    <main className="mx-auto max-w-lg p-8" role="alert">
      <h1 className="text-2xl font-semibold">
        {needsLink ? "Open the link from the terminal" : "Could not connect"}
      </h1>
      <p className="mt-3 text-muted">
        {needsLink
          ? "Each time it starts, the application prints a new link with a token in the terminal. It protects your results from other pages open in your browser."
          : `${state.message} Check that the application is running and reload the page.`}
      </p>
    </main>
  );
}
