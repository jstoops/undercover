import { useState } from "react";
import { Link } from "react-router";
import { CLAIM_SETS, paths, type ClaimSet, type Evaluation } from "./api";
import { RunBadge } from "./Badges";
import { EvaluationFacts } from "./EvaluationFacts";
import { CLAIM_SET_LABELS, claimsWorked } from "./labels";
import { PageHeader } from "./PageHeader";
import { Empty, PageState } from "./PageState";
import { StartRun } from "./StartRun";
import { useApi } from "./useApi";

function StartEvaluation({ onStarted }: Readonly<{ onStarted: () => void }>) {
  const [claimSet, setClaimSet] = useState<ClaimSet>("evaluation");
  const [tiny, setTiny] = useState(false);
  return (
    <section className="panel" aria-labelledby="start-heading">
      <h2 id="start-heading">Start an evaluation</h2>
      <StartRun
        what="evaluation"
        path={paths.requestEvaluation}
        choices={{ claim_set: claimSet, tiny }}
        onStarted={onStarted}
      >
        <label htmlFor="claim-set">Claims</label>
        <select
          id="claim-set"
          value={claimSet}
          onChange={(event) => {
            setClaimSet(event.target.value as ClaimSet);
          }}
        >
          {CLAIM_SETS.map((set) => (
            <option key={set} value={set}>
              {CLAIM_SET_LABELS[set]}
            </option>
          ))}
        </select>
        <label htmlFor="how-many">How many</label>
        <select
          id="how-many"
          value={tiny ? "tiny" : "all"}
          onChange={(event) => {
            setTiny(event.target.value === "tiny");
          }}
        >
          <option value="all">All 25</option>
          <option value="tiny">The 5 tiny claims</option>
        </select>
      </StartRun>
    </section>
  );
}

function EvaluationCard({ evaluation }: Readonly<{ evaluation: Evaluation }>) {
  const id = `evaluation-${String(evaluation.run_id)}`;
  return (
    <section className="panel" aria-labelledby={id}>
      <div className="run-header">
        <h2 id={id}>
          <Link to={`/scoreboard/${String(evaluation.run_id)}`}>
            Evaluation {evaluation.run_id}
          </Link>
        </h2>
        <RunBadge status={evaluation.status} />
        <span>{claimsWorked(evaluation)}</span>
      </div>
      <EvaluationFacts evaluation={evaluation} />
    </section>
  );
}

export function ScoreboardPage() {
  const { data: evaluations, error, reload } = useApi(paths.evaluations);
  return (
    <section>
      <PageHeader
        title="Scoreboard"
        purpose="How the agent's decisions compare with our handlers'. An evaluation works copies of claims our handlers have decided, and leaves the queue alone."
      />
      <PageState
        what="The scoreboard"
        error={error}
        loaded={evaluations !== undefined}
      />
      {evaluations && <StartEvaluation onStarted={reload} />}
      {evaluations?.length === 0 && (
        <Empty title="No evaluations yet">
          Each evaluation shows here with how often the agent agreed with our
          handlers. Start the first one above.
        </Empty>
      )}
      {evaluations?.map((evaluation) => (
        <EvaluationCard key={evaluation.run_id} evaluation={evaluation} />
      ))}
    </section>
  );
}
