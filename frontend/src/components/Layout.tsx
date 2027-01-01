import { Suspense } from "react";
import { NavLink, Outlet, useLocation } from "react-router";

import { useLiveStatus } from "../api/live";
import { ErrorBoundary } from "./ErrorBoundary";
import { ErrorNote, Loading } from "./ui";

const AREAS = [
  { to: "/", label: "Dashboard" },
  { to: "/playground", label: "Playground" },
  { to: "/experiments", label: "Experiments" },
  { to: "/models-agents", label: "Models & Agents" },
];

/** Shared page layout: navigation across the four areas and the content. */
export function Layout() {
  const { pathname } = useLocation();
  return (
    <div className="mx-auto max-w-6xl px-4 py-6 md:px-8">
      <header className="mb-8 flex flex-col gap-4 border-b border-line pb-4 md:flex-row md:items-center md:justify-between">
        <p className="flex items-baseline gap-3 text-lg font-semibold">
          AI Game Forge <Connection />
        </p>
        <nav aria-label="Main" className="flex flex-wrap gap-1">
          {AREAS.map(({ to, label }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              className={({ isActive }) =>
                `rounded-md px-3 py-2 text-sm transition-colors ${
                  isActive
                    ? "bg-panel text-accent underline underline-offset-4"
                    : "text-muted hover:text-ink"
                }`
              }
            >
              {label}
            </NavLink>
          ))}
        </nav>
      </header>
      <SignedOut />
      <main>
        {/* A new address gets a fresh start after an error. */}
        <ErrorBoundary key={pathname}>
          <Suspense fallback={<Loading error={null} />}>
            <Outlet />
          </Suspense>
        </ErrorBoundary>
      </main>
    </div>
  );
}

/** Whether live events arrive. Silent while everything works. */
function Connection() {
  const status = useLiveStatus();
  return (
    <span role="status" className="text-xs font-normal text-warn">
      {status === "offline" && "⚠ Connection lost, trying again…"}
    </span>
  );
}

/** Tells the user how to sign in again. */
function SignedOut() {
  if (useLiveStatus() !== "signed_out") return null;
  return (
    <div className="mb-6">
      <ErrorNote>
        The application was restarted. Open the new link from the terminal to continue.
      </ErrorNote>
    </div>
  );
}
