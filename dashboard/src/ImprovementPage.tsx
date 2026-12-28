import { useState } from "react";
import { Link } from "react-router";
import { paths, type Recipe } from "./api";
import { ConfirmDialog } from "./ConfirmDialog";
import { dateTime, money } from "./format";
import { PageHeader } from "./PageHeader";
import { Empty, PageState } from "./PageState";
import { RoundList } from "./RoundList";
import { RoundPanel } from "./RoundPanel";
import { isOpen } from "./rounds";
import { useApi } from "./useApi";
import { useHandler } from "./useHandler";
import { useSubmit } from "./useSubmit";
import { VersionChart } from "./VersionChart";

/** Starts a round, once the handler confirms it, or says why this one can't. */
function StartRound({
  limit,
  onStarted,
}: Readonly<{ limit: number; onStarted: () => void }>) {
  const { can_approve_over_limit: canStart } = useHandler();
  const [asking, setAsking] = useState(false);
  const close = () => {
    setAsking(false);
  };
  const { busy, error, submit } = useSubmit(paths.requestRound, () => {
    close();
    onStarted();
  });
  return (
    <section className="panel" aria-labelledby="start-heading">
      <h2 id="start-heading">Start a round</h2>
      <p>
        The improver reads where the claim agent differs from our handlers and
        proposes a change. You approve or reject it, the new version is tested,
        and our rule keeps it or rolls it back.
      </p>
      {canStart ? (
        <button
          type="button"
          className="button"
          onClick={() => {
            setAsking(true);
          }}
        >
          Start a round
        </button>
      ) : (
        <p className="notice">
          You can't start a round, because your role doesn't cover payouts over
          the approval limit. Ask a senior handler to start one.
        </p>
      )}
      {asking && (
        <ConfirmDialog
          title="Start a round?"
          confirm="Start the round"
          busy={busy}
          error={error}
          onConfirm={() => void submit({})}
          onClose={close}
        >
          <p>
            It can spend up to {money(limit)} on model calls. It waits for you
            before anything changes.
          </p>
        </ConfirmDialog>
      )}
    </section>
  );
}

function Recipes({ recipes }: Readonly<{ recipes: Recipe[] }>) {
  return (
    <section className="panel" aria-labelledby="recipes-heading">
      <h2 id="recipes-heading">The improver's recipe</h2>
      <p>What the improver follows in a round. The newest version is in use.</p>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th scope="col">Version</th>
              <th scope="col">Why it was made</th>
              <th scope="col">Proposed and approved</th>
              <th scope="col">Made</th>
            </tr>
          </thead>
          <tbody>
            {recipes.map((recipe) => (
              <tr key={recipe.version}>
                <td className="nowrap">
                  <Link to={`/improvement/recipes/${String(recipe.version)}`}>
                    Recipe version {recipe.version}
                  </Link>
                </td>
                <td>{recipe.reason}</td>
                <td>
                  {recipe.proposed_by}
                  {recipe.approved_by && `, approved by ${recipe.approved_by}`}
                </td>
                <td className="mono nowrap">{dateTime(recipe.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function ImprovementPage() {
  const { data: rounds, error, reload } = useApi(paths.rounds);
  const { data: settings } = useApi(paths.settings);
  const { data: versions } = useApi(paths.versions);
  const { data: scores } = useApi(paths.scores);
  const { data: recipes } = useApi(paths.recipes);
  const open = rounds?.find(isOpen);
  const ended = rounds?.filter((round) => !isOpen(round)) ?? [];
  return (
    <section>
      <PageHeader
        title="Improvement"
        purpose="Where the improver makes the claim agent better, one round at a time. Nothing it proposes takes effect until a senior handler approves it."
      />
      <PageState
        what="The rounds"
        error={error}
        loaded={rounds !== undefined && settings !== undefined}
      />
      {rounds && settings && (
        <>
          {open ? (
            <RoundPanel round={open} onDone={reload} />
          ) : (
            <StartRound
              limit={settings.values.round_limit}
              onStarted={reload}
            />
          )}
          {versions && scores && (
            <section className="panel" aria-labelledby="chart-heading">
              <h2 id="chart-heading">Each version tried</h2>
              <p>
                Average scores on the held-out set, which the improver never
                sees claim by claim.
              </p>
              <VersionChart
                versions={versions}
                scores={scores}
                settings={settings.values}
              />
            </section>
          )}
          {ended.length > 0 && <RoundList rounds={ended} />}
          {rounds.length === 0 && (
            <Empty title="No rounds yet">
              Each round shows here with its verdict, its scores and what it
              cost. A senior handler can start the first one above.
            </Empty>
          )}
          {recipes && <Recipes recipes={recipes} />}
        </>
      )}
    </section>
  );
}
