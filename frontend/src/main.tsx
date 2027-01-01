import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";

import { App } from "./App";
import { startSession } from "./api/client";
import { SessionGate } from "./components/SessionGate";
import "./index.css";

const root = document.getElementById("root");
if (root === null) throw new Error("Missing #root element");

createRoot(root).render(
  <StrictMode>
    <SessionGate session={startSession()}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </SessionGate>
  </StrictMode>,
);
