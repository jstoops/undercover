import type { ReactNode } from "react";
import type { VersionRecord } from "./api";
import { dateTime } from "./format";

/** Why a version of the configuration or the recipe was made, by whom and when. */
export function VersionOrigin({
  record,
  children,
}: Readonly<{ record: VersionRecord; children?: ReactNode }>) {
  return (
    <section className="panel" aria-labelledby="origin-heading">
      <h2 id="origin-heading">Why it was made</h2>
      <blockquote className="quote">{record.reason}</blockquote>
      <dl className="facts">
        <div>
          <dt>Proposed by</dt>
          <dd>{record.proposed_by}</dd>
        </div>
        <div>
          <dt>Approved by</dt>
          <dd>{record.approved_by ?? "Not needed"}</dd>
        </div>
        <div>
          <dt>Made</dt>
          <dd className="mono">{dateTime(record.created_at)}</dd>
        </div>
        {children}
      </dl>
    </section>
  );
}
