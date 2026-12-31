import { paths, type Claim } from "./api";
import { DecisionBadge } from "./Badges";
import { dateTime, money } from "./format";
import { useHandler } from "./useHandler";
import { useSubmit } from "./useSubmit";

interface Props {
  claim: Claim;
  onSignedOff: () => void;
}

const UNDECIDED: Partial<Record<Claim["status"], string>> = {
  in_progress: "The agent is working on this claim.",
  left_for_handler:
    "The agent failed on this claim twice, so it's left for a handler. Its steps say what went wrong.",
};

export function DecisionPanel({ claim, onSignedOff }: Readonly<Props>) {
  const { decision } = claim;
  return (
    <section className="panel" aria-labelledby="decision-heading">
      <h2 id="decision-heading">The agent's decision</h2>
      {decision === null ? (
        <p
          className={claim.status === "left_for_handler" ? "alert" : undefined}
        >
          {UNDECIDED[claim.status] ??
            "The agent hasn't decided this claim yet."}
        </p>
      ) : (
        <>
          <p className="decision-line">
            <DecisionBadge decision={decision.decision} />
            {decision.decision === "approve" && (
              <span className="mono payout-large">
                {money(decision.payout)}
              </span>
            )}
          </p>
          <blockquote className="quote">{decision.reason}</blockquote>
          <dl className="facts">
            <div>
              <dt>Policy section</dt>
              <dd>{decision.section}</dd>
            </div>
            <div>
              <dt>Decided</dt>
              <dd className="mono">{dateTime(decision.decided_at)}</dd>
            </div>
          </dl>
          <PaymentState claim={claim} onSignedOff={onSignedOff} />
        </>
      )}
    </section>
  );
}

function PaymentState({ claim, onSignedOff }: Readonly<Props>) {
  const { payment, sign_off: signOff } = claim;
  const limit = claim.decision?.approval_limit ?? 0;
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
        <p>
          A payout over {money(limit)} needs a handler's sign-off, so the
          agent's work on this copy ends here.
        </p>
      )}
      {claim.status === "waiting_for_sign_off" && !claim.evaluation_id && (
        <>
          <p className="alert">
            The payment is held until a handler signs off, because the payout is
            over {money(limit)}.
          </p>
          <SignOff claimId={claim.claim_id} onSignedOff={onSignedOff} />
        </>
      )}
      {claim.status === "in_progress" && <p>The agent is paying this claim.</p>}
    </>
  );
}

/** Lets a handler sign off a held payout, or says why this one can't. */
function SignOff({
  claimId,
  onSignedOff,
}: Readonly<{ claimId: string; onSignedOff: () => void }>) {
  const handler = useHandler();
  const { busy, error, submit } = useSubmit(
    paths.signOff(claimId),
    onSignedOff,
  );
  if (!handler.can_approve_over_limit)
    return (
      <p>
        You can't sign it off, because your role doesn't cover payouts over the
        limit. Ask a senior handler to open this claim.
      </p>
    );
  return (
    <form
      className="form"
      onSubmit={(event) => {
        event.preventDefault();
        void submit({});
      }}
    >
      <button type="submit" disabled={busy}>
        Sign off and pay
      </button>
      <span>You sign it off as {handler.name}.</span>
      {error && (
        <p role="alert" className="alert">
          {error}
        </p>
      )}
    </form>
  );
}
