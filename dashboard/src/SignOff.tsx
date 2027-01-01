import { useId, useState } from "react";
import { paths } from "./api";
import { useHandler } from "./useHandler";
import { useSubmit } from "./useSubmit";

const LONGEST_NOTE = 1000;

interface Props {
  claimId: string;
  onAnswered: () => void;
}

/** Lets a handler sign off a held payout or send it back, or says why this one can't. */
export function SignOff({ claimId, onAnswered }: Readonly<Props>) {
  const handler = useHandler();
  const id = useId();
  const [note, setNote] = useState("");
  const [missing, setMissing] = useState(false);
  const signOff = useSubmit(paths.signOff(claimId), onAnswered);
  const sendBack = useSubmit(paths.sendBack(claimId), onAnswered);
  if (!handler.can_approve_over_limit)
    return (
      <p>
        You can't sign it off or send it back, because your role doesn't cover
        payouts over the limit. Ask a senior handler to open this claim.
      </p>
    );
  const busy = signOff.busy || sendBack.busy;
  const given = note.trim();
  const error =
    missing && !given
      ? "Say what the agent should look at again first."
      : (signOff.error ?? sendBack.error);
  return (
    <div className="answer">
      <p>
        You answer as {handler.name}. Sign it off to pay it now, or send it back
        for the agent to decide again.
      </p>
      <label htmlFor={id} className="field-label">
        What to look at again, if you send it back
      </label>
      <textarea
        id={id}
        rows={3}
        maxLength={LONGEST_NOTE}
        value={note}
        onChange={(event) => {
          setNote(event.target.value);
        }}
      />
      <div className="actions">
        <button
          type="button"
          className="button"
          disabled={busy}
          onClick={() => {
            setMissing(false);
            void signOff.submit({});
          }}
        >
          Sign off and pay
        </button>
        <button
          type="button"
          className="button quiet"
          disabled={busy}
          onClick={() => {
            setMissing(!given);
            if (given) void sendBack.submit({ note: given });
          }}
        >
          Send back
        </button>
      </div>
      {error && (
        <p role="alert" className="alert">
          {error}
        </p>
      )}
    </div>
  );
}
