import { Fragment } from "react";
import { Link } from "react-router";
import type { Proposal, Round } from "./api";
import { StageBadge } from "./Badges";
import { dateTime, modelCost } from "./format";
import { ANSWER_LABELS, PROPOSAL_LABELS } from "./labels";
import { RoundOutcome } from "./RoundOutcome";

function Answer({ proposal }: Readonly<{ proposal: Proposal }>) {
  return (
    <li>
      {PROPOSAL_LABELS[proposal.kind]}{" "}
      {ANSWER_LABELS[proposal.status].toLowerCase()}
      {proposal.decided_by && proposal.decided_at && (
        <>
          {" "}
          by {proposal.decided_by} on{" "}
          <span className="mono">{dateTime(proposal.decided_at)}</span>
        </>
      )}
      {proposal.answer && <span className="secondary">{proposal.answer}</span>}
    </li>
  );
}

function Evaluations({ round }: Readonly<{ round: Round }>) {
  return (
    <div>
      <dt>Evaluations</dt>
      <dd>
        {round.evaluations.length === 0 && "None needed"}
        {round.evaluations.map(({ run_id }, index) => (
          <Fragment key={run_id}>
            {index > 0 && ", "}
            <Link to={`/scoreboard/${String(run_id)}`} className="mono">
              {run_id}
            </Link>
          </Fragment>
        ))}
      </dd>
    </div>
  );
}

function RoundRecord({ round }: Readonly<{ round: Round }>) {
  const id = `round-${String(round.round_id)}`;
  const { cost } = round;
  return (
    <section className="panel" aria-labelledby={id}>
      <div className="run-header">
        <h3 id={id}>Round {round.round_id}</h3>
        <StageBadge round={round} />
      </div>
      <p className="run-meta">
        Started by {round.started_by} on{" "}
        <span className="mono">{dateTime(round.started_at)}</span>, following
        recipe version {round.recipe_version}
      </p>
      {round.why_stopped && <p className="notice">{round.why_stopped}</p>}
      {round.version === null ? (
        <p>No new version was tried.</p>
      ) : (
        <RoundOutcome round={round} />
      )}
      <dl className="facts">
        <div>
          <dt>What it cost</dt>
          <dd className="mono">{modelCost(cost.total)}</dd>
        </div>
        <div>
          <dt>Evaluations' cost</dt>
          <dd className="mono">{modelCost(cost.evaluations)}</dd>
        </div>
        <div>
          <dt>Improver's cost</dt>
          <dd className="mono">{modelCost(cost.improver)}</dd>
        </div>
        <div>
          <dt>Judge's cost</dt>
          <dd className="mono">{modelCost(cost.judge)}</dd>
        </div>
        <Evaluations round={round} />
      </dl>
      {round.proposals.length > 0 && (
        <ul className="answers" aria-label="Who decided what">
          {round.proposals.map((proposal) => (
            <Answer key={proposal.proposal_id} proposal={proposal} />
          ))}
        </ul>
      )}
    </section>
  );
}

/** The rounds that have ended, newest first. */
export function RoundList({ rounds }: Readonly<{ rounds: Round[] }>) {
  return (
    <section aria-labelledby="rounds-heading">
      <h2 id="rounds-heading">Rounds so far</h2>
      {rounds.map((round) => (
        <RoundRecord key={round.round_id} round={round} />
      ))}
    </section>
  );
}
