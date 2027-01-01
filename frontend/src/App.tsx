import { lazy, Suspense } from "react";
import { Link, Route, Routes } from "react-router";

import { Layout } from "./components/Layout";
import { Loading, PageTitle } from "./components/ui";

// Every area is loaded when it is first opened.
const Dashboard = lazy(async () => ({
  default: (await import("./features/dashboard/Dashboard")).Dashboard,
}));
const Playground = lazy(async () => ({
  default: (await import("./features/playground/Playground")).Playground,
}));
const Experiments = lazy(async () => ({
  default: (await import("./features/experiments/Experiments")).Experiments,
}));
const Builder = lazy(async () => ({
  default: (await import("./features/experiments/Builder")).Builder,
}));
const Compare = lazy(async () => ({
  default: (await import("./features/experiments/Compare")).Compare,
}));
const Details = lazy(async () => ({
  default: (await import("./features/experiments/Details")).Details,
}));
const Replay = lazy(async () => ({
  default: (await import("./features/replay/Replay")).Replay,
}));
const ModelsAgents = lazy(async () => ({
  default: (await import("./features/models/ModelsAgents")).ModelsAgents,
}));
const StrategyDetails = lazy(async () => ({
  default: (await import("./features/models/StrategyDetails")).StrategyDetails,
}));

/** Addresses of all views. */
export function App() {
  return (
    <Suspense fallback={<Loading error={null} />}>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Dashboard />} />
          <Route path="playground" element={<Playground />} />
          <Route path="experiments">
            <Route index element={<Experiments />} />
            <Route path="new" element={<Builder />} />
            <Route path="compare" element={<Compare />} />
            <Route path=":experimentId" element={<Details />} />
            <Route path=":experimentId/games/:episodeId" element={<Replay />} />
          </Route>
          <Route path="models-agents" element={<ModelsAgents />} />
          <Route path="strategies/:strategyId" element={<StrategyDetails />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
    </Suspense>
  );
}

/** Shown for an address that leads nowhere. */
function NotFound() {
  return (
    <>
      <PageTitle title="Page not found" />
      <Link to="/" className="link">
        Back to the Dashboard
      </Link>
    </>
  );
}
