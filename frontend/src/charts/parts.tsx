export const GRID = { stroke: "var(--color-line)", vertical: false } as const;
export const AXIS = {
  axisLine: false,
  tick: { fill: "var(--color-muted)", fontSize: 12 },
  tickLine: false,
} as const;

/** Names of the lines with their colours. */
export function Legend({ items }: { items: { label: string; color: string }[] }) {
  return (
    <ul className="flex flex-wrap gap-4 text-xs text-muted">
      {items.map(({ label, color }) => (
        <li key={label} className="flex items-center gap-1.5">
          <span aria-hidden className="size-2 rounded-full" style={{ backgroundColor: color }} />
          {label}
        </li>
      ))}
    </ul>
  );
}

/** Values under the pointer. */
export function TooltipBox({ title, lines }: { title: string; lines: string[] }) {
  return (
    <div className="rounded-lg border border-line bg-raised/95 px-3 py-2 text-xs shadow-xl backdrop-blur">
      <p className="font-medium">{title}</p>
      {lines.map((line) => (
        <p key={line} className="text-muted">
          {line}
        </p>
      ))}
    </div>
  );
}
