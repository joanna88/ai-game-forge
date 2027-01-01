import { useState } from "react";

import { controlExperiment, type ExperimentAction } from "../../api/client";
import type { ExperimentDetails, Progress } from "../../api/types";
import { Button, Card, ErrorNote } from "../../components/ui";
import { useAction } from "../../components/useAction";
import { count, isActive, PHASE_NAMES } from "../../format";
import { SpeedSlider } from "../playground/SpeedSlider";

interface ControlsProps {
  id: string;
  item: ExperimentDetails;
  progress: Progress | null;
  reload: () => void;
}

/** Progress and commands of an experiment that has not ended. */
export function Controls({ id, item, progress, reload }: ControlsProps) {
  const [delay, setDelay] = useState(item.config.live.delay_ms);
  const [asked, setAsked] = useState(false);
  const { busy, error, run } = useAction();
  const command = async (action: ExperimentAction, value = 0) => {
    const done = await run(() => controlExperiment(id, action, value));
    if (action !== "set_delay") reload();
    return done;
  };
  return (
    <Card>
      {progress !== null && (
        <div className="mb-4">
          <div className="mb-1 flex justify-between text-sm">
            <span>{PHASE_NAMES[progress.phase]}</span>
            <span className="text-muted tabular-nums">
              {count(progress.done)} of {item.config.kind === "learning" && "up to "}
              {count(progress.total)} games
            </span>
          </div>
          <progress
            aria-label="Progress of the experiment"
            className="h-2 w-full appearance-none overflow-hidden rounded-full bg-canvas [&::-moz-progress-bar]:bg-accent [&::-webkit-progress-bar]:bg-canvas [&::-webkit-progress-value]:bg-accent"
            max={progress.total}
            value={progress.done}
          />
        </div>
      )}
      <div className="flex flex-wrap items-end gap-2">
        {item.status === "running" && (
          <Button disabled={busy} onClick={() => void command("pause")}>
            Pause
          </Button>
        )}
        {item.status === "paused" && (
          <Button look="primary" disabled={busy} onClick={() => void command("resume")}>
            Resume
          </Button>
        )}
        {isActive(item.status) && (
          <Button
            disabled={busy}
            onClick={async () => setAsked(await command("watch_next"))}
          >
            Watch the next game
          </Button>
        )}
        <Button look="danger" disabled={busy} onClick={() => void command("stop")}>
          Stop
        </Button>
        {isActive(item.status) && (
          <div className="ml-auto w-56">
            <SpeedSlider
              value={delay}
              onChange={(value) => {
                setDelay(value);
                void command("set_delay", value);
              }}
            />
          </div>
        )}
      </div>
      {asked && <p className="mt-2 text-sm text-muted">The next game will be shown below.</p>}
      {error !== null && (
        <div className="mt-3">
          <ErrorNote>{error}</ErrorNote>
        </div>
      )}
    </Card>
  );
}
