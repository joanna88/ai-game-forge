import { Component, type ReactNode } from "react";

import { Button, ErrorNote } from "./ui";

/** Keeps the navigation working when a view breaks. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { broken: boolean }> {
  override state = { broken: false };

  static getDerivedStateFromError() {
    return { broken: true };
  }

  override render() {
    if (!this.state.broken) return this.props.children;
    return (
      <div className="space-y-3">
        <ErrorNote>This view has stopped working. Stored results are safe.</ErrorNote>
        <Button onClick={() => window.location.reload()}>Reload the page</Button>
      </div>
    );
  }
}
