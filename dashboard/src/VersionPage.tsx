import { useParams } from "react-router";
import { paths, type ConfigurationChange, type Version } from "./api";
import { VersionBadge } from "./Badges";
import { DiffView, ModelChange, ModelName } from "./DiffView";
import { dateTime } from "./format";
import { InstructionsText } from "./InstructionsText";
import { PageHeader } from "./PageHeader";
import { PageState } from "./PageState";
import { useApi } from "./useApi";

function Origin({ version }: Readonly<{ version: Version }>) {
  return (
    <section className="panel" aria-labelledby="origin-heading">
      <h2 id="origin-heading">Why it was made</h2>
      <blockquote className="quote">{version.reason}</blockquote>
      <dl className="facts">
        <div>
          <dt>Proposed by</dt>
          <dd>{version.proposed_by}</dd>
        </div>
        <div>
          <dt>Approved by</dt>
          <dd>{version.approved_by ?? "Not needed"}</dd>
        </div>
        <div>
          <dt>Made</dt>
          <dd className="mono">{dateTime(version.created_at)}</dd>
        </div>
        <div>
          <dt>Model and effort</dt>
          <dd>
            <ModelName choice={version} />
          </dd>
        </div>
      </dl>
    </section>
  );
}

function Change({
  change,
}: Readonly<{ change: ConfigurationChange | null | undefined }>) {
  return (
    <section className="panel" aria-labelledby="change-heading">
      <h2 id="change-heading">What it changed</h2>
      {change === null && (
        <p>
          This is the first version, so there is nothing to compare it with.
        </p>
      )}
      {change && (
        <>
          <ModelChange before={change.before} after={change.after} />
          <DiffView change={change} what="Instructions" />
        </>
      )}
    </section>
  );
}

export function VersionPage() {
  const { version: number = "" } = useParams();
  const { data: versions, error } = useApi(paths.versions);
  const { data: change } = useApi(paths.versionChange(number), false);
  const version = versions?.find((one) => String(one.version) === number);
  const current = versions?.find((one) => one.status === "kept");
  return (
    <section>
      <PageHeader
        title={`Version ${number}`}
        back={{ to: "/configuration", label: "Back to the configuration" }}
        purpose="One version of the claim agent's configuration, and what it changed from the version it was built from."
      >
        {version && (
          <VersionBadge
            status={version.status}
            current={version.version === current?.version}
          />
        )}
      </PageHeader>
      <PageState
        what="This version"
        error={versions && !version ? "There is no such version" : error}
        loaded={version !== undefined}
      />
      {version && (
        <>
          <Origin version={version} />
          <Change change={change} />
          <section className="panel" aria-labelledby="text-heading">
            <h2 id="text-heading">Its instructions in full</h2>
            <InstructionsText text={version.instructions} />
          </section>
        </>
      )}
    </section>
  );
}
