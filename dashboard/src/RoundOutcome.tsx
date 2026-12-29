import { Link } from "react-router";
import type { Round } from "./api";
import { VerdictBadge } from "./Badges";
import { ScoreTable } from "./ScoreTable";

/** The version a round tried: why, the verdict and the scores that decided it. */
export function RoundOutcome({ round }: Readonly<{ round: Round }>) {
  const version = String(round.version);
  return (
    <div className="outcome">
      <div>
        <h3>
          <Link to={`/configuration/${version}`}>Version {version}</Link>
        </h3>
        <blockquote className="quote">{round.reason}</blockquote>
        {round.kept !== null && (
          <p>
            <VerdictBadge kept={round.kept} /> {round.why}.
          </p>
        )}
      </div>
      {round.kept !== null && (
        <ScoreTable before={round.scores_before} after={round.scores_after} />
      )}
    </div>
  );
}
