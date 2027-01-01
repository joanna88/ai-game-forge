import type { LearningResult } from "../../api/types";
import { OutcomeBars } from "../../charts/OutcomeBars";
import { Card, VerdictBadge, WarningNote } from "../../components/ui";
import { count, percent, signed } from "../../format";

/** Whether the agent really learned something. */
export function Verdict({ result }: { result: LearningResult }) {
  const { comparison, random_outcome, rounds, warnings } = result;
  const accepted = rounds.filter((round) => round.accepted).length;
  return (
    <Card title="Did the agent improve?" actions={<VerdictBadge verdict={comparison.verdict} />}>
      <div className="grid gap-6 md:grid-cols-2">
        <OutcomeBars
          bars={[
            ["before", "Before learning", comparison.before] as const,
            ["after", "After learning", comparison.after] as const,
            ["random", "Random player", random_outcome] as const,
          ].map(([id, label, outcome]) => ({
            id,
            label,
            outcome,
            games: comparison.games,
            quiet: id !== "after",
          }))}
        />
        <div className="space-y-2 text-sm">
          <p className="text-lg font-semibold">
            {signed(comparison.difference)}{" "}
            <span className="text-sm font-normal text-muted">
              (95% interval {signed(comparison.low)} to {signed(comparison.high)})
            </span>
          </p>
          <p>{comparison.explanation}</p>
          <p className="text-muted">
            {count(comparison.games)} test games on the same boards before and after, never used for
            learning. {accepted} of {rounds.length} new strategies were accepted.
          </p>
          {(result.fallback_before > 0 || result.fallback_after > 0) && (
            <p className="text-muted">
              Random fallback moves: {percent(result.fallback_before)} before,{" "}
              {percent(result.fallback_after)} after.
            </p>
          )}
          <p className="text-muted">
            Only the strategy changed. The weights of a language model are never trained here.
          </p>
          {warnings.map((warning) => (
            <WarningNote key={warning}>{warning}</WarningNote>
          ))}
        </div>
      </div>
    </Card>
  );
}
