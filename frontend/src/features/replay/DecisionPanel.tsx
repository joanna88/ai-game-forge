import type { ReactNode } from "react";

import type { DecisionView, GameId } from "../../api/types";
import { Card, Empty } from "../../components/ui";
import { actionName, count, duration, signed, TWO_PLAYERS } from "../../format";
import { playerMark } from "../../games/Board";

interface Props {
  game: GameId;
  decision: DecisionView | undefined;
  /** Whether this decision was used for learning. */
  training?: boolean;
}

/** Agent Inspector: everything that is known about one decision. */
export function DecisionPanel({ game, decision, training = false }: Props) {
  if (decision === undefined) {
    return (
      <Card title="Agent Inspector">
        <Empty>Choose a move to see what the agent saw and why it moved.</Empty>
      </Card>
    );
  }
  const { move, player, rewards, action, legal, errors } = decision;
  return (
    <Card title={`Agent Inspector: move ${move}`}>
      <dl className="space-y-4 text-sm">
        <Item name="Chosen move">
          <span className="font-semibold text-accent">{actionName(game, action)}</span>{" "}
          <span className="text-muted">
            by player {player + 1} {playerMark(game, player)}
          </span>
          {decision.fallback && (
            <p className="mt-1 text-warn">
              Drawn at random, because the model gave no valid answer. This is not its decision.
            </p>
          )}
        </Item>
        <Item name="Justification given by the agent">
          {decision.reason === null ? (
            <NotStored />
          ) : (
            <>
              <p className="wrap-anywhere">{decision.reason || "None."}</p>
              <p className="mt-1 text-xs text-muted">
                A short text written with the move. It is not a record of how the agent really
                decided.
              </p>
            </>
          )}
        </Item>
        <Item name="Reward after the move">{signed(rewards[player] ?? 0)}</Item>
        <Item name="Legal moves">{legal.map((item) => actionName(game, item)).join("; ")}</Item>
        <Item name="What the agent saw">
          <pre className="max-h-64 overflow-auto rounded-md bg-canvas p-3 text-xs">
            {decision.observation}
          </pre>
          {TWO_PLAYERS.has(game) && (
            <p className="mt-1 text-xs text-muted">
              Agents count {game === "connect_four" ? "columns" : "cells"} from 0, this page from 1.
            </p>
          )}
        </Item>
        <Item name={training ? "Stored experience" : "Situation as learning agents see it"}>
          <code className="text-xs wrap-anywhere">{decision.state_key}</code>
          <p className="mt-1 text-xs text-muted">
            {training
              ? "The agent learned from this situation, the chosen move and the reward."
              : "Nothing was learned from this game."}
          </p>
        </Item>
        {errors !== null && errors.length > 0 && (
          <Item name="Rejected answers">
            <ul className="list-disc pl-5">
              {errors.map((error, index) => (
                <li key={index} className="wrap-anywhere">
                  {error}
                </li>
              ))}
            </ul>
          </Item>
        )}
        {decision.response_excerpt && (
          <Item name="Answer of the model (excerpt)">
            <pre className="max-h-40 overflow-auto rounded-md bg-canvas p-3 text-xs whitespace-pre-wrap wrap-anywhere">
              {decision.response_excerpt}
            </pre>
          </Item>
        )}
        {decision.latency_ms !== null && (
          <Item name="Cost">
            {duration(decision.latency_ms)}
            {decision.prompt_tokens !== null &&
              `, ${count(decision.prompt_tokens)} tokens in the question`}
            {decision.completion_tokens !== null &&
              `, ${count(decision.completion_tokens)} in the answer`}
          </Item>
        )}
      </dl>
    </Card>
  );
}

/** One fact about the decision. */
function Item({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div>
      <dt className="mb-1 text-muted">{name}</dt>
      <dd>{children}</dd>
    </div>
  );
}

/** Shown in place of details that were not stored. */
function NotStored() {
  return (
    <p className="text-muted">
      Details of this decision were not stored. Large experiments keep them only for a sample of
      games.
    </p>
  );
}
