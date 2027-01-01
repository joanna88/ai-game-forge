import { type ButtonHTMLAttributes, type ReactNode, useId } from "react";

import type { Status, Verdict } from "../api/types";
import { STATUS_NAMES, VERDICT_NAMES } from "../format";

/** Heading of a page with optional elements at its right side. */
export function PageTitle({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
      <h1>{title}</h1>
      {children !== undefined && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}

interface CardProps {
  title?: ReactNode;
  /** Controls on the right side of the title. */
  actions?: ReactNode;
  className?: string;
  children: ReactNode;
}

/** Framed part of a page. */
export function Card({ title, actions, className = "", children }: CardProps) {
  return (
    <section className={`min-w-0 rounded-xl border border-line bg-panel p-5 ${className}`}>
      {title !== undefined && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <h2>{title}</h2>
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}

const BUTTONS = {
  primary: "bg-accent text-canvas font-medium hover:bg-accent/85",
  plain: "border border-line bg-raised hover:border-muted",
  danger: "border border-danger/40 text-danger hover:bg-danger/10",
};

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  look?: keyof typeof BUTTONS;
}

/** Button in one of the styles of the application. */
export function Button({ look = "plain", className = "", ...rest }: ButtonProps) {
  return (
    <button
      type="button"
      className={`rounded-md px-3 py-2 text-sm transition-colors disabled:opacity-50 ${BUTTONS[look]} ${className}`}
      {...rest}
    />
  );
}

interface FieldProps {
  label: string;
  hint?: ReactNode;
  children: (id: string) => ReactNode;
}

/** A labelled form control; the control gets the identifier that connects it to the label. */
export function Field({ label, hint, children }: FieldProps) {
  const id = useId();
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="mb-1 block text-sm text-muted">
        {label}
      </label>
      {children(id)}
      {hint !== undefined && <p className="mt-1 text-xs text-muted">{hint}</p>}
    </div>
  );
}

interface SelectProps<T extends string> {
  label: string;
  value: T;
  options: readonly { value: T; label: string }[];
  onChange: (value: T) => void;
  hint?: ReactNode;
}

/** Labelled list to choose one value from. */
export function Select<T extends string>({ label, value, options, onChange, hint }: SelectProps<T>) {
  return (
    <Field label={label} hint={hint}>
      {(id) => (
        <select
          id={id}
          className="control"
          value={value}
          onChange={(event) => onChange(event.target.value as T)}
        >
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      )}
    </Field>
  );
}

interface NumberInputProps {
  label: string;
  value: number;
  onChange: (value: number) => void;
  min: number;
  max: number;
  step?: number;
  hint?: ReactNode;
  required?: boolean;
  placeholder?: string;
}

/** A number; an empty field is `NaN` until something is typed. */
export function NumberInput({ label, value, onChange, hint, required = true, ...rest }: NumberInputProps) {
  return (
    <Field label={label} hint={hint}>
      {(id) => (
        <input
          id={id}
          type="number"
          className="control"
          value={Number.isNaN(value) ? "" : value}
          onChange={(event) => onChange(event.target.valueAsNumber)}
          required={required}
          {...rest}
        />
      )}
    </Field>
  );
}

/** Message about a problem, read out by screen readers. */
export function ErrorNote({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="rounded-md border border-danger/40 p-3 text-sm text-danger">
      {children}
    </p>
  );
}

/** Reason for caution that does not stop anything. */
export function WarningNote({ children }: { children: ReactNode }) {
  return (
    <p className="rounded-md border border-warn/40 p-3 text-sm text-warn">
      <span aria-hidden>⚠ </span>
      {children}
    </p>
  );
}

interface LoadingProps {
  error: string | null;
}

/** Shown instead of data that has not arrived. */
export function Loading({ error }: LoadingProps) {
  return error === null ? <p className="text-muted">Loading…</p> : <ErrorNote>{error}</ErrorNote>;
}

/** Text shown in place of missing data. */
export function Empty({ children }: { children: ReactNode }) {
  return (
    <p className="rounded-md border border-dashed border-line p-4 text-sm text-muted">{children}</p>
  );
}

interface StatProps {
  label: string;
  value: ReactNode;
  note?: ReactNode;
}

/** Row of `Stat` elements. */
export function Stats({ children }: { children: ReactNode }) {
  return <dl className="grid grid-cols-2 gap-3 md:grid-cols-4">{children}</dl>;
}

/** One important value with its name. */
export function Stat({ label, value, note }: StatProps) {
  return (
    <div className="min-w-0 rounded-lg border border-line bg-panel p-4">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className="mt-1 text-xl font-semibold wrap-break-word">{value}</dd>
      {note !== undefined && <dd className="mt-1 text-xs text-muted">{note}</dd>}
    </div>
  );
}

const STATUS_MARKS: Record<Status, string> = {
  queued: "…",
  running: "▶",
  paused: "❚❚",
  completed: "✓",
  failed: "✕",
  cancelled: "■",
  interrupted: "!",
};

/** State of an experiment or a game. */
export function StatusBadge({ status }: { status: Status }) {
  const tone =
    status === "running"
      ? "text-accent"
      : status === "failed" || status === "interrupted"
        ? "text-danger"
        : "text-muted";
  return (
    <span className={`text-sm whitespace-nowrap ${tone}`}>
      <span aria-hidden>{STATUS_MARKS[status]} </span>
      {STATUS_NAMES[status]}
    </span>
  );
}

/** Conclusion of a learning experiment. */
export function VerdictBadge({ verdict }: { verdict: Verdict }) {
  const [mark, tone] = {
    improved: ["▲", "text-accent"],
    no_evidence: ["＝", "text-muted"],
    worse: ["▼", "text-danger"],
  }[verdict] as [string, string];
  return (
    <span className={`text-sm ${tone}`}>
      <span aria-hidden>{mark} </span>
      {VERDICT_NAMES[verdict]}
    </span>
  );
}

interface TabsProps<T extends string> {
  label: string;
  value: T;
  options: readonly { value: T; label: string }[];
  onChange: (value: T) => void;
}

/** A row of buttons where exactly one is chosen. */
export function Choice<T extends string>({ label, value, options, onChange }: TabsProps<T>) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-1">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={option.value === value}
          onClick={() => onChange(option.value)}
          className={`rounded-md px-2.5 py-1 text-sm ${
            option.value === value ? "bg-raised text-accent" : "text-muted hover:text-ink"
          }`}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
