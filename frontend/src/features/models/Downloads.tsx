import { type FormEvent, useEffect, useState } from "react";

import { cancelDownload, getDownload, getModels, planDownload, startDownload } from "../../api/client";
import type { DownloadView, PlanView } from "../../api/types";
import { useLoad } from "../../api/useLoad";
import { useAction } from "../../components/useAction";
import { Button, Card, ErrorNote, Field, WarningNote } from "../../components/ui";
import { bytes, percent } from "../../format";

const REFRESH_MS = 1000;

/** Downloading from Hugging Face: first the size and licence, then the user's consent. */
export function Downloads() {
  const [repo, setRepo] = useState("");
  const [file, setFile] = useState<string | null>(null);
  const [plan, setPlan] = useState<PlanView | null>(null);
  const { busy, error, run } = useAction();
  const download = useLoad(getDownload, "");
  const stored = useLoad(getModels, "").data?.stored ?? [];
  const running = download.data?.state === "running";
  const { reload } = download;
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(reload, REFRESH_MS);
    return () => clearInterval(timer);
  }, [running, reload]);

  const check = (gguf: string | null) =>
    void run(async () => {
      setPlan(null);
      setFile(gguf);
      setPlan(await planDownload(repo.trim(), gguf));
    });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    check(null);
  };

  return (
    <Card title="Download from Hugging Face">
      <form onSubmit={submit} className="flex max-w-xl items-end gap-2">
        <div className="flex-1">
          <Field label="Repository">
            {(id) => (
              <input
                id={id}
                className="control"
                required
                maxLength={200}
                placeholder="author/model"
                value={repo}
                onChange={(event) => {
                  setRepo(event.target.value);
                  setPlan(null);
                }}
              />
            )}
          </Field>
        </div>
        <Button type="submit" disabled={busy || running}>
          Check size
        </Button>
      </form>
      <p className="mt-2 text-xs text-muted">
        Checking downloads nothing. Models with safetensors files work with the Transformers
        provider, a GGUF file with llama-server. For Ollama use <code>ollama pull</code>.
      </p>
      <div className="mt-4 max-w-xl space-y-3">
        {error !== null && <ErrorNote>{error}</ErrorNote>}
        {plan && plan.files.length === 0 && plan.gguf_files.length > 0 && (
          <div>
            <p className="mb-2 text-sm">Choose one GGUF file:</p>
            <ul className="max-h-60 space-y-1 overflow-auto">
              {plan.gguf_files.map(({ name, size }) => (
                <li key={name}>
                  <Button className="w-full text-left wrap-anywhere" disabled={busy} onClick={() => check(name)}>
                    {name} <span className="text-muted">({bytes(size)})</span>
                  </Button>
                </li>
              ))}
            </ul>
          </div>
        )}
        {plan && plan.files.length > 0 && (
          <Consent
            plan={plan}
            busy={busy}
            onCancel={() => setPlan(null)}
            onAgree={() =>
              void run(async () => {
                await startDownload(plan, file);
                setPlan(null);
                reload();
              })
            }
          />
        )}
        {download.data && download.data.state !== "idle" && (
          <Progress
            download={download.data}
            onCancel={() =>
              void run(async () => {
                await cancelDownload();
                reload();
              })
            }
          />
        )}
      </div>
      {stored.length > 0 && (
        <>
          <h3 className="mt-6 font-medium">On your computer</h3>
          <ul className="mt-2 space-y-1 text-sm">
            {stored.map((model) => (
              <li key={model.id} className="wrap-anywhere">
                {model.source}{" "}
                <span className="text-muted">
                  ({model.kind}, {bytes(model.size_bytes)}, revision {model.revision.slice(0, 8)})
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}

interface ConsentProps {
  plan: PlanView;
  busy: boolean;
  onAgree: () => void;
  onCancel: () => void;
}

/** Everything to know before a download, with a button to agree. */
function Consent({ plan, busy, onAgree, onCancel }: ConsentProps) {
  return (
    <div className="space-y-3 rounded-md border border-line bg-canvas p-4 text-sm">
      <p className="font-medium wrap-anywhere">{plan.repo_id}</p>
      <p>
        {bytes(plan.total_bytes)} in {plan.files.length} files · licence: {plan.license || "not given"}{" "}
        · {bytes(plan.free_bytes)} free on the disk
      </p>
      <details>
        <summary className="text-muted">Files and version</summary>
        <p className="mt-2 text-xs wrap-anywhere text-muted">Revision {plan.revision}</p>
        <ul className="mt-1 text-xs text-muted">
          {plan.files.map(({ name, size }) => (
            <li key={name}>
              {name} ({bytes(size)})
            </li>
          ))}
        </ul>
      </details>
      {!plan.fits_on_disk && <WarningNote>There is not enough free space on the disk.</WarningNote>}
      <div className="flex gap-2">
        <Button look="primary" disabled={busy || !plan.fits_on_disk} onClick={onAgree}>
          Download {bytes(plan.total_bytes)}
        </Button>
        <Button onClick={onCancel}>Do not download</Button>
      </div>
    </div>
  );
}

/** How far the download has got. */
function Progress({ download, onCancel }: { download: DownloadView; onCancel: () => void }) {
  const { state, repo_id, done_bytes, total_bytes, message } = download;
  const label =
    { running: "Downloading", completed: "Downloaded", cancelled: "Cancelled", failed: "Failed" }[
      state
    ] ?? state;
  return (
    <div role="status" className="rounded-md border border-line p-3 text-sm">
      <p className="wrap-anywhere">
        {label}: {repo_id}
        {state === "running" && ` · ${percent(total_bytes ? done_bytes / total_bytes : 0)}`}
      </p>
      {message && <p className="mt-1 text-muted">{message}</p>}
      {state === "running" && (
        <div className="mt-2 flex items-center gap-3">
          <progress
            aria-label="Download progress"
            className="h-2 flex-1 accent-accent"
            max={total_bytes}
            value={done_bytes}
          />
          <Button onClick={onCancel}>Cancel</Button>
        </div>
      )}
    </div>
  );
}
