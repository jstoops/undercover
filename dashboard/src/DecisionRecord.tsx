import type { Calculation, Decision } from "./api";
import { DecisionBadge } from "./Badges";
import { dateTime, money } from "./format";

function CalculationTable({
  calculation,
}: Readonly<{ calculation: Calculation }>) {
  return (
    <table className="calculation">
      <caption>How the payout was worked out</caption>
      <tbody>
        {calculation.lines.map(({ step, amount }, index) => (
          <tr key={index}>
            <td>{step}</td>
            <td className="number">{money(amount)}</td>
          </tr>
        ))}
      </tbody>
      <tfoot>
        <tr>
          <th scope="row">Payout</th>
          <td className="number">{money(calculation.payout)}</td>
        </tr>
      </tfoot>
    </table>
  );
}

/** A decision in full: what it was, why, who made it and how it was worked out. */
export function DecisionRecord({ decision }: Readonly<{ decision: Decision }>) {
  return (
    <>
      <p className="decision-line">
        <DecisionBadge decision={decision.decision} />
        {decision.decision === "approve" && (
          <span className="mono payout-large">{money(decision.payout)}</span>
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
        <div>
          <dt>Decided by</dt>
          <dd>{decision.decided_by}</dd>
        </div>
        <div>
          <dt>Claims manual</dt>
          <dd>
            Version <span className="mono">{decision.manual_version}</span>
          </dd>
        </div>
      </dl>
      {decision.calculation && (
        <CalculationTable calculation={decision.calculation} />
      )}
    </>
  );
}
