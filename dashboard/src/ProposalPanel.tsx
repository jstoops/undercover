import { useId, useState } from "react";
import { paths, type WaitingProposal } from "./api";
import { ConfirmDialog } from "./ConfirmDialog";
import { DiffView, ModelChange } from "./DiffView";
import { useHandler } from "./useHandler";
import { useSubmit } from "./useSubmit";

interface Props {
  roundId: number;
  proposal: WaitingProposal;
  onAnswered: () => void;
}

const WORDS = {
  change: {
    title: "A new version waits for approval",
    approve: "Approve the change",
    reject: "Reject the change",
    effect:
      "It is saved as a new version and tested. Dispatches use it only if our rule keeps it.",
  },
  recipe: {
    title: "A new recipe waits for approval",
    approve: "Approve the recipe",
    reject: "Reject the recipe",
    effect: "The next round follows it.",
  },
};

function ApproveDialog({
  roundId,
  proposal,
  onAnswered,
  onClose,
}: Readonly<Props & { onClose: () => void }>) {
  const words = WORDS[proposal.kind];
  const { busy, error, submit } = useSubmit(
    paths.requestApproval(roundId),
    onAnswered,
  );
  return (
    <ConfirmDialog
      title={`${words.approve}?`}
      confirm="Approve"
      busy={busy}
      error={error}
      onConfirm={() => void submit({ proposal_id: proposal.proposal_id })}
      onClose={onClose}
    >
      <p>{words.effect} Your approval is recorded under your name.</p>
    </ConfirmDialog>
  );
}

function RejectDialog({
  roundId,
  proposal,
  onAnswered,
  onClose,
}: Readonly<Props & { onClose: () => void }>) {
  const id = useId();
  const [reason, setReason] = useState("");
  const [missing, setMissing] = useState(false);
  const { busy, error, submit } = useSubmit(
    paths.requestRejection(roundId),
    onAnswered,
  );
  const given = reason.trim();
  return (
    <ConfirmDialog
      title={`${WORDS[proposal.kind].reject}?`}
      confirm="Reject"
      busy={busy}
      error={missing && !given ? "Give the improver a reason first." : error}
      onConfirm={() => {
        setMissing(!given);
        if (given)
          void submit({ proposal_id: proposal.proposal_id, reason: given });
      }}
      onClose={onClose}
    >
      <p>The improver reads your reason, and may propose again.</p>
      <label htmlFor={id} className="field-label">
        Reason
      </label>
      <textarea
        id={id}
        rows={4}
        required
        value={reason}
        onChange={(event) => {
          setReason(event.target.value);
        }}
      />
    </ConfirmDialog>
  );
}

/** What the improver proposes, with what it changes, for a handler to answer. */
export function ProposalPanel(props: Readonly<Props>) {
  const { proposal, onAnswered } = props;
  const { can_approve_over_limit: canAnswer } = useHandler();
  const [asking, setAsking] = useState<"approve" | "reject">();
  const words = WORDS[proposal.kind];
  const { change } = proposal;
  const close = () => {
    setAsking(undefined);
  };
  const dialog = {
    ...props,
    onClose: close,
    onAnswered: () => {
      close();
      onAnswered();
    },
  };
  return (
    <section className="proposal" aria-labelledby="proposal-heading">
      <h3 id="proposal-heading">{words.title}</h3>
      <p className="field-label">The improver's reason</p>
      <blockquote className="quote">{proposal.reason}</blockquote>
      {"before" in change && (
        <ModelChange before={change.before} after={change.after} />
      )}
      <DiffView
        change={change}
        what={proposal.kind === "change" ? "Instructions" : "Recipe"}
      />
      {canAnswer && (
        <div className="actions">
          <button
            type="button"
            className="button"
            onClick={() => {
              setAsking("approve");
            }}
          >
            {words.approve}
          </button>
          <button
            type="button"
            className="button quiet"
            onClick={() => {
              setAsking("reject");
            }}
          >
            {words.reject}
          </button>
        </div>
      )}
      {asking === "approve" && <ApproveDialog {...dialog} />}
      {asking === "reject" && <RejectDialog {...dialog} />}
    </section>
  );
}
