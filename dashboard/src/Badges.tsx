import type { DecisionKind, RunStatus, Status, VersionStatus } from "./api";
import {
  DECISION_LABELS,
  RUN_LABELS,
  STATUS_LABELS,
  VERSION_LABELS,
} from "./labels";

export function StatusBadge({ status }: Readonly<{ status: Status }>) {
  return (
    <span className={`badge status-${status}`}>{STATUS_LABELS[status]}</span>
  );
}

export function DecisionBadge({
  decision,
}: Readonly<{ decision: DecisionKind }>) {
  return (
    <span className={`badge decision-${decision}`}>
      {DECISION_LABELS[decision]}
    </span>
  );
}

export function RunBadge({ status }: Readonly<{ status: RunStatus }>) {
  return <span className={`badge run-${status}`}>{RUN_LABELS[status]}</span>;
}

/** Where a version stands. Only one of those kept is the current one. */
export function VersionBadge({
  status,
  current,
}: Readonly<{ status: VersionStatus; current: boolean }>) {
  return (
    <span className={`badge version-${current ? "current" : status}`}>
      {current ? "Current" : VERSION_LABELS[status]}
    </span>
  );
}
