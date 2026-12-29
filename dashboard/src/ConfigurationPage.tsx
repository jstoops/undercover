import { Link } from "react-router";
import { paths, type Version, type VersionScores } from "./api";
import { VersionBadge } from "./Badges";
import { ModelName } from "./DiffView";
import { dateTime, gradeScore, percent } from "./format";
import { InstructionsText } from "./InstructionsText";
import { PageHeader } from "./PageHeader";
import { PageState } from "./PageState";
import { useApi } from "./useApi";

/** A version's average scores on the held-out set, once a round tested it. */
function HeldOut({ scores }: Readonly<{ scores?: VersionScores }>) {
  const held = scores?.held_out;
  if (!held)
    return (
      <>
        <td className="number">Not tested</td>
        <td className="number">Not tested</td>
      </>
    );
  return (
    <>
      <td className="number">{percent(held.accuracy)}</td>
      <td className="number">
        {held.grade === null ? "Not graded" : gradeScore(held.grade)}
      </td>
    </>
  );
}

function VersionTable({
  versions,
  current,
  scores,
}: Readonly<{
  versions: Version[];
  current: Version;
  scores: VersionScores[];
}>) {
  return (
    <section className="panel" aria-labelledby="versions-heading">
      <h2 id="versions-heading">Every version</h2>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th scope="col">Version</th>
              <th scope="col">Status</th>
              <th scope="col">Why it was made</th>
              <th scope="col">Model and effort</th>
              <th scope="col">Proposed and approved</th>
              <th scope="col" className="number wrap">
                Held-out accuracy
              </th>
              <th scope="col" className="number wrap">
                Held-out grade, of 3
              </th>
            </tr>
          </thead>
          <tbody>
            {versions.map((version) => (
              <tr key={version.version}>
                <td className="nowrap">
                  <Link to={`/configuration/${String(version.version)}`}>
                    Version {version.version}
                  </Link>
                </td>
                <td>
                  <VersionBadge
                    status={version.status}
                    current={version.version === current.version}
                  />
                </td>
                <td className="why">{version.reason}</td>
                <td>
                  <span className="mono nowrap">{version.model}</span>
                  <span className="secondary">{version.effort} effort</span>
                </td>
                <td>
                  {version.proposed_by}
                  {version.approved_by &&
                    `, approved by ${version.approved_by}`}
                  <span className="secondary mono nowrap">
                    {dateTime(version.created_at)}
                  </span>
                </td>
                <HeldOut
                  scores={scores.find((one) => one.version === version.version)}
                />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function CurrentVersion({ version }: Readonly<{ version: Version }>) {
  return (
    <section className="panel" aria-labelledby="current-heading">
      <div className="run-header">
        <h2 id="current-heading">Version {version.version}</h2>
        <VersionBadge status={version.status} current />
      </div>
      <p className="run-meta">
        Runs on <ModelName choice={version} />
      </p>
      <InstructionsText text={version.instructions} />
    </section>
  );
}

export function ConfigurationPage() {
  const { data: versions, error } = useApi(paths.versions);
  const { data: scores } = useApi(paths.scores);
  const current = versions?.find((version) => version.status === "kept");
  return (
    <section>
      <PageHeader
        title="Configuration"
        purpose="What the claim agent works from: its instructions, its model and its reasoning effort. Every dispatch uses the current version. The improver proposes new ones, and nothing here can be edited by hand."
      />
      <PageState
        what="The configuration"
        error={error}
        loaded={versions !== undefined}
      />
      {versions && current && (
        <>
          <VersionTable
            versions={versions}
            current={current}
            scores={scores ?? []}
          />
          <CurrentVersion version={current} />
        </>
      )}
    </section>
  );
}
