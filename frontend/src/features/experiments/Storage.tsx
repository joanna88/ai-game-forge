import { useState } from "react";

import { countOld, deleteOld, getStorage } from "../../api/client";
import type { OldKind, OldResults } from "../../api/types";
import { useLoad } from "../../api/useLoad";
import { useAction } from "../../components/useAction";
import { Button, Card, ErrorNote, Loading, NumberInput, Select } from "../../components/ui";
import { bytes, count } from "../../format";

const KINDS: { value: OldKind; label: string }[] = [
  { value: "experiments", label: "Experiments" },
  { value: "matches", label: "Playground games" },
];

/** Space used by results, and deleting old ones. Nothing is ever deleted automatically. */
export function Storage({ onDeleted }: { onDeleted: () => void }) {
  const space = useLoad(getStorage, "");
  const [kind, setKind] = useState<OldKind>("experiments");
  const [days, setDays] = useState(30);
  const valid = Number.isInteger(days) && days >= 0 && days <= 36500;
  const query = valid ? `kind=${kind}&older_than_days=${days}` : null;
  const old = useLoad(countOld, query);
  const [confirmed, setConfirmed] = useState<string | null>(null);
  const { busy, error, run } = useAction();

  const remove = (chosen: string) =>
    void run(async () => {
      await deleteOld(chosen);
      setConfirmed(null);
      space.reload();
      old.reload();
      onDeleted();
    });

  return (
    <Card title="Storage" className="mt-6">
      {space.data === null ? (
        <Loading error={space.error} />
      ) : (
        <p className="text-sm">
          Results take {bytes(space.data.database_bytes)}. Free on the disk:{" "}
          {bytes(space.data.free_bytes)}.
        </p>
      )}
      <div className="mt-4 grid gap-3 sm:grid-cols-2 md:max-w-xl">
        <Select label="Delete" value={kind} options={KINDS} onChange={setKind} />
        <NumberInput label="Older than (days)" value={days} onChange={setDays} min={0} max={36500} />
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-2 text-sm">
        {old.data === null || query === null ? (
          <p className="text-muted">{old.error ?? "Enter the number of days."}</p>
        ) : old.data.experiments === 0 ? (
          <p className="text-muted">Nothing that old.</p>
        ) : confirmed === query ? (
          <>
            <span>Delete for good? {described(kind, old.data)}.</span>
            <Button look="danger" disabled={busy} onClick={() => remove(query)}>
              Yes, delete
            </Button>
            <Button disabled={busy} onClick={() => setConfirmed(null)}>
              Keep
            </Button>
          </>
        ) : (
          <>
            <span>{described(kind, old.data)}</span>
            <Button look="danger" onClick={() => setConfirmed(query)}>
              Delete
            </Button>
          </>
        )}
      </div>
      {error !== null && <ErrorNote>{error}</ErrorNote>}
    </Card>
  );
}

/** Says in words what a cleanup would delete. */
function described(kind: OldKind, { experiments, games }: OldResults): string {
  return kind === "matches"
    ? `Playground games: ${count(experiments)}`
    : `Experiments: ${count(experiments)}, with ${count(games)} games and all their strategies`;
}
