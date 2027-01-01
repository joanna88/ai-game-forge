import { useState } from "react";
import { Link } from "react-router";

import { EXPERIMENTS_PAGE, getExperiments } from "../../api/client";
import { useLive } from "../../api/live";
import { useLoad } from "../../api/useLoad";
import { Button, Card, Empty, Loading, PageTitle } from "../../components/ui";
import { useThrottled } from "../../components/useThrottled";
import { ExperimentTable } from "./ExperimentTable";
import { Storage } from "./Storage";

/** Stored experiments, comparison and storage. */
export function Experiments() {
  const [offset, setOffset] = useState(0);
  const [chosen, setChosen] = useState<string[]>([]);
  const { data, error, reload } = useLoad(getExperiments, offset);
  const refresh = useThrottled(reload, 1000);
  useLive({
    event: ({ kind }) => {
      if (kind === "status" || kind === "progress") refresh();
    },
    sync: reload,
  });
  const toggle = (id: string) =>
    setChosen((old) => (old.includes(id) ? old.filter((other) => other !== id) : [...old, id]));
  return (
    <>
      <PageTitle title="Experiments">
        {chosen.length > 1 && (
          <Link
            className="link px-2 text-sm"
            to={`/experiments/compare?${chosen.map((id) => `ids=${id}`).join("&")}`}
          >
            Compare {chosen.length} chosen
          </Link>
        )}
        <Link
          to="/experiments/new"
          className="rounded-md bg-accent px-3 py-2 text-sm font-medium text-canvas hover:bg-accent/85"
        >
          New experiment
        </Link>
      </PageTitle>
      <Card>
        {data === null ? (
          <Loading error={error} />
        ) : data.length === 0 && offset === 0 ? (
          <Empty>
            No experiments yet. Start with 1000 games without a language model: they take seconds.
          </Empty>
        ) : (
          <>
            <ExperimentTable experiments={data} chosen={chosen} onChoose={toggle} />
            <Pages offset={offset} size={EXPERIMENTS_PAGE} shown={data.length} onChange={setOffset} />
          </>
        )}
      </Card>
      <p className="mt-3 text-sm text-muted">
        Choose two or more experiments to compare them. The first one chosen is the reference.
      </p>
      <Storage
        onDeleted={() => {
          setChosen([]);
          setOffset(0);
          reload();
        }}
      />
    </>
  );
}

interface PagesProps {
  offset: number;
  size: number;
  shown: number;
  onChange: (offset: number) => void;
}

/** Buttons for moving between pages of a list. */
export function Pages({ offset, size, shown, onChange }: PagesProps) {
  if (offset === 0 && shown < size) return null;
  return (
    <div className="mt-3 flex items-center gap-2">
      <Button disabled={offset === 0} onClick={() => onChange(offset - size)}>
        Previous
      </Button>
      <Button disabled={shown < size} onClick={() => onChange(offset + size)}>
        Next
      </Button>
      <span className="text-sm text-muted">Page {offset / size + 1}</span>
    </div>
  );
}
