import type { RunFacts } from "./api";

/** Why a run ended before its claims did, when it was stopped. */
export function WhyStopped({
  run,
}: Readonly<{ run: Pick<RunFacts, "status" | "why_stopped"> }>) {
  if (run.status !== "stopped") return null;
  return <p className="notice">Stopped: {run.why_stopped}</p>;
}
