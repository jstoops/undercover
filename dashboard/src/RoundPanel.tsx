import { useState } from "react";
import { paths, type Round } from "./api";
import { StageBadge } from "./Badges";
import { ConfirmDialog } from "./ConfirmDialog";
import { dateTime, modelCost, money } from "./format";
import { ProposalPanel } from "./ProposalPanel";
import { RoundOutcome } from "./RoundOutcome";
import { currentStep, STEPS } from "./rounds";
import { useHandler } from "./useHandler";
import { useSubmit } from "./useSubmit";

function stateOf(index: number, current: number) {
  if (index === current) return "current";
  return index < current ? "done" : "next";
}

const STATE_WORDS = { done: "done", current: "now", next: "still to come" };

function Steps({ round }: Readonly<{ round: Round }>) {
  const current = currentStep(round);
  return (
    <ol className="stages" aria-label="The round's steps">
      {STEPS.map((step, index) => {
        const state = stateOf(index, current);
        return (
          <li
            key={step}
            className={`stage-${state}`}
            aria-current={state === "current" ? "step" : undefined}
          >
            {step}
            <span className="visually-hidden">, {STATE_WORDS[state]}</span>
          </li>
        );
      })}
    </ol>
  );
}

/** What a round has spent of its limit. */
function Spending({ round }: Readonly<{ round: Round }>) {
  const { cost, settings } = round;
  return (
    <div className="spending">
      <p id="spending" className="field-label">
        Spent of the round's limit
      </p>
      <meter
        aria-labelledby="spending"
        min={0}
        max={settings.round_limit}
        value={cost.total}
      />
      <p className="mono">
        {modelCost(cost.total)} of {money(settings.round_limit)}
      </p>
    </div>
  );
}

function StopRound({
  round,
  onDone,
}: Readonly<{ round: Round; onDone: () => void }>) {
  const [asking, setAsking] = useState(false);
  const close = () => {
    setAsking(false);
  };
  const { busy, error, submit } = useSubmit(
    paths.stopRound(round.round_id),
    () => {
      close();
      onDone();
    },
  );
  return (
    <>
      <button
        type="button"
        className="button danger"
        onClick={() => {
          setAsking(true);
        }}
      >
        Stop the round
      </button>
      {asking && (
        <ConfirmDialog
          title={`Stop round ${String(round.round_id)}?`}
          confirm="Stop the round"
          busy={busy}
          error={error}
          onConfirm={() => void submit({})}
          onClose={close}
        >
          <p>
            Claims already being worked finish, and no more start.{" "}
            {round.kept
              ? `Version ${String(round.version)} was kept, and stays the current version.`
              : `Version ${String(round.base_version)} stays the current version.`}
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}

/** The round that is open: where it has got to, and what waits for a handler. */
export function RoundPanel({
  round,
  onDone,
}: Readonly<{ round: Round; onDone: () => void }>) {
  const { can_approve_over_limit: canAct } = useHandler();
  return (
    <section className="panel" aria-labelledby="round-heading">
      <div className="run-header">
        <h2 id="round-heading">Round {round.round_id}</h2>
        <span role="status">
          <StageBadge round={round} />
        </span>
        <span className="push">
          {canAct && <StopRound round={round} onDone={onDone} />}
        </span>
      </div>
      <p className="run-meta">
        Started by {round.started_by} on{" "}
        <span className="mono">{dateTime(round.started_at)}</span>, following
        recipe version {round.recipe_version}
      </p>
      {!canAct && (
        <p className="notice">
          You can follow the round but not act on it, because your role doesn't
          cover payouts over the approval limit. A senior handler approves,
          rejects and stops.
        </p>
      )}
      <Steps round={round} />
      <Spending round={round} />
      {round.version !== null && <RoundOutcome round={round} />}
      {round.waiting && (
        <ProposalPanel
          key={round.waiting.proposal_id}
          roundId={round.round_id}
          proposal={round.waiting}
          onAnswered={onDone}
        />
      )}
    </section>
  );
}
