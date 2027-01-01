import type { SentBack } from "./api";
import { DecisionRecord } from "./DecisionRecord";
import { dateTime } from "./format";

/** Each decision that a handler sent back, newest first, with their note. */
export function SentBackDecisions({ sent }: Readonly<{ sent: SentBack[] }>) {
  return sent.toReversed().map((decision, index) => {
    const number = sent.length - index;
    const heading = `sent-back-${String(number)}`;
    return (
      <section
        key={decision.sent_back_at}
        className="sent-back"
        aria-labelledby={heading}
      >
        <h3 id={heading}>
          {sent.length === 1
            ? "The decision sent back"
            : `Decision ${String(number)}, sent back`}
        </h3>
        <p className="field-label">
          {decision.sent_back_by}&apos;s note,{" "}
          <span className="mono">{dateTime(decision.sent_back_at)}</span>
        </p>
        <blockquote className="quote">{decision.note}</blockquote>
        <DecisionRecord decision={decision} />
      </section>
    );
  });
}
