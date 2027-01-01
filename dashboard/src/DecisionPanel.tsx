import type { Claim } from "./api";
import { DecisionRecord } from "./DecisionRecord";
import { dateTime, money } from "./format";
import { SentBackDecisions } from "./SentBack";
import { SignOff } from "./SignOff";

interface Props {
  claim: Claim;
  onAnswered: () => void;
}

const AGAIN = "The agent is looking at this claim again.";
const UNDECIDED: Partial<Record<Claim["status"], string>> = {
  in_progress: "The agent is working on this claim.",
  sent_back:
    "A handler sent this claim back to the agent. If the agent doesn't take it in a moment, it's waiting for the next dispatch.",
  left_for_handler:
    "The agent failed on this claim twice, so it's left for a handler. Its steps say what went wrong.",
};

/** Where a claim with no decision stands. */
function undecided({ status, sent_back: sent }: Claim): string {
  if (status === "in_progress" && sent.length > 0) return AGAIN;
  return UNDECIDED[status] ?? "The agent hasn't decided this claim yet.";
}

export function DecisionPanel({ claim, onAnswered }: Readonly<Props>) {
  const { decision } = claim;
  return (
    <section className="panel" aria-labelledby="decision-heading">
      <h2 id="decision-heading">The agent's decision</h2>
      {decision === null ? (
        <p
          className={claim.status === "left_for_handler" ? "alert" : undefined}
        >
          {undecided(claim)}
        </p>
      ) : (
        <>
          <DecisionRecord decision={decision} />
          <PaymentState claim={claim} onAnswered={onAnswered} />
        </>
      )}
      <SentBackDecisions sent={claim.sent_back} />
    </section>
  );
}

/** Why a payment waits for a handler: our limit, or the Gateway's own. */
function whyHeld({ decision }: Claim): string {
  return decision?.held_for === "gateway"
    ? "The Gateway refused the agent's payment."
    : `The payout is over ${money(decision?.approval_limit ?? 0)}.`;
}

function PaymentState({ claim, onAnswered }: Readonly<Props>) {
  const { payment, sign_off: signOff } = claim;
  return (
    <>
      {signOff && (
        <p>
          Signed off by {signOff.handler_name} on{" "}
          <span className="mono">{dateTime(signOff.signed_off_at)}</span>.
        </p>
      )}
      {payment && (
        <p className="paid">
          Paid <span className="mono">{money(payment.amount)}</span> on{" "}
          <span className="mono">{dateTime(payment.paid_at)}</span>.
        </p>
      )}
      {claim.status === "waiting_for_sign_off" && claim.evaluation_id && (
        <p>{whyHeld(claim)} The agent's work on this copy ends here.</p>
      )}
      {claim.status === "waiting_for_sign_off" && !claim.evaluation_id && (
        <>
          <p className="alert">
            The payment is held until a handler signs it off. {whyHeld(claim)}
          </p>
          <SignOff claimId={claim.claim_id} onAnswered={onAnswered} />
        </>
      )}
      {claim.status === "in_progress" && <p>The agent is paying this claim.</p>}
    </>
  );
}
