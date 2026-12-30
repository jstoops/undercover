import { useId, useState } from "react";
import {
  paths,
  type AllowedModel,
  type PlatformSettings,
  type SettingChange,
  type Settings,
} from "./api";
import { ConfirmDialog } from "./ConfirmDialog";
import { dateTime, money } from "./format";
import { SETTING_LABELS, THEME_LABELS } from "./labels";
import { PageHeader } from "./PageHeader";
import { PageState } from "./PageState";
import { FIELDS, parsed, typed } from "./settingFields";
import { chooseTheme, savedTheme, THEMES } from "./theme";
import { useApi } from "./useApi";
import { useHandler } from "./useHandler";
import { useSubmit } from "./useSubmit";

type Name = keyof Settings;
type Draft = Partial<Record<Name, string>>;

const MEASURES: { title: string; noise: Name; tolerance: Name }[] = [
  {
    title: "Accuracy",
    noise: "accuracy_noise",
    tolerance: "accuracy_tolerance",
  },
  { title: "Grade", noise: "grade_noise", tolerance: "grade_tolerance" },
  { title: "Cost per claim", noise: "cost_noise", tolerance: "cost_tolerance" },
  {
    title: "Time per claim",
    noise: "seconds_noise",
    tolerance: "seconds_tolerance",
  },
];

interface FieldProps {
  name: Name;
  values: Settings;
  draft: Draft;
  /** Left out when the handler can only read the settings. */
  onType: ((name: Name, text: string) => void) | undefined;
}

function Value({ name, values, draft, onType }: Readonly<FieldProps>) {
  const { unit, min = 0, max, step, show } = FIELDS[name];
  if (!onType) return <span className="mono">{show(values[name])}</span>;
  return (
    <span className="setting-input">
      <input
        type="number"
        aria-label={SETTING_LABELS[name]}
        min={min}
        max={max}
        step={step}
        required
        value={draft[name] ?? typed(name, values[name])}
        onChange={(event) => {
          onType(name, event.target.value);
        }}
      />{" "}
      <span className="unit">{unit}</span>
    </span>
  );
}

function Setting({ hint, ...field }: Readonly<FieldProps & { hint: string }>) {
  return (
    <div className="setting">
      <dt>{SETTING_LABELS[field.name]}</dt>
      <dd>
        <Value {...field} />
        <p className="hint">{hint}</p>
      </dd>
    </div>
  );
}

function RuleTable(fields: Readonly<Omit<FieldProps, "name">>) {
  return (
    <div className="table-scroll">
      <table className="rule-table">
        <thead>
          <tr>
            <th scope="col">Measure</th>
            <th scope="col">Noise</th>
            <th scope="col">Tolerance</th>
          </tr>
        </thead>
        <tbody>
          {MEASURES.map(({ title, noise, tolerance }) => (
            <tr key={title}>
              <th scope="row">{title}</th>
              <td>
                <Value name={noise} {...fields} />
              </td>
              <td>
                <Value name={tolerance} {...fields} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ChangeList({
  changes,
}: Readonly<{ changes: Pick<SettingChange, "name" | "before" | "value">[] }>) {
  return (
    <ul>
      {changes.map(({ name, before, value }) => (
        <li key={name}>
          {SETTING_LABELS[name]}:{" "}
          <span className="mono">
            {FIELDS[name].show(before)} to {FIELDS[name].show(value)}
          </span>
        </li>
      ))}
    </ul>
  );
}

function SettingsForm({
  values,
  onSaved,
}: Readonly<{ values: Settings; onSaved: () => void }>) {
  const { can_approve_over_limit: canChange } = useHandler();
  const [draft, setDraft] = useState<Draft>({});
  const [asking, setAsking] = useState(false);
  const { busy, error, answer, submit } = useSubmit(
    paths.settings,
    () => {
      setAsking(false);
      setDraft({});
      onSaved();
    },
    "PUT",
  );
  const changes = (Object.keys(draft) as Name[])
    .map((name) => ({
      name,
      before: values[name],
      value: parsed(name, draft[name] ?? ""),
    }))
    .filter(({ before, value }) => before !== value);
  const wanted = Object.fromEntries(
    changes.map(({ name, value }) => [name, value]),
  );
  const fields = {
    values,
    draft,
    onType: canChange
      ? (name: Name, text: string) => {
          setDraft({ ...draft, [name]: text });
        }
      : undefined,
  };

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        setAsking(true);
      }}
    >
      {!canChange && (
        <p className="notice">
          You can read the settings but not change them, because your role
          doesn't cover payouts over the approval limit. Ask a senior handler to
          make a change.
        </p>
      )}
      <section className="panel" aria-labelledby="payouts-heading">
        <h2 id="payouts-heading">Payouts</h2>
        <dl>
          <Setting
            name="approval_limit"
            hint="A payout over this waits for a senior handler to sign it off. A new limit applies to the decisions and payments made after it."
            {...fields}
          />
        </dl>
      </section>
      <section className="panel" aria-labelledby="objectives-heading">
        <h2 id="objectives-heading">Business objectives</h2>
        <p>
          A new version of the claim agent is never kept below these, measured
          on the held-out set.
        </p>
        <dl>
          <Setting
            name="accuracy_floor"
            hint="The share of claims with the right decision and payout."
            {...fields}
          />
          <Setting
            name="grade_floor"
            hint="The judge's average grade for the explanations, from 0 for F to 3 for A."
            {...fields}
          />
        </dl>
      </section>
      <section className="panel" aria-labelledby="rule-heading">
        <h2 id="rule-heading">When a change counts</h2>
        <p>
          A new version is kept when at least one measure improves by more than
          its noise and none gets worse by more than its tolerance. Accuracy and
          the grade count as differences. Cost and time count as a share of the
          old value.
        </p>
        <RuleTable {...fields} />
      </section>
      <section className="panel" aria-labelledby="rounds-heading">
        <h2 id="rounds-heading">The improver's rounds</h2>
        <dl>
          <Setting
            name="round_limit"
            hint="Covers the improver, the round's evaluations and the judge. A round that is open keeps the settings it started with."
            {...fields}
          />
          <Setting
            name="evaluation_agents"
            hint="How many claims a round's evaluations work at the same time."
            {...fields}
          />
        </dl>
      </section>
      {canChange && (
        <div className="save-bar">
          <button type="submit" className="button" disabled={!changes.length}>
            Save changes
          </button>
          <button
            type="button"
            className="button quiet"
            disabled={!changes.length}
            onClick={() => {
              setDraft({});
            }}
          >
            Discard
          </button>
          <span role="status">
            {changes.length > 0 && `${String(changes.length)} not saved yet`}
            {answer !== undefined && !changes.length && "Saved"}
          </span>
        </div>
      )}
      {asking && (
        <ConfirmDialog
          title="Change these settings?"
          confirm="Save changes"
          busy={busy}
          error={error}
          onConfirm={() => void submit({ ...values, ...wanted })}
          onClose={() => {
            setAsking(false);
          }}
        >
          <ChangeList changes={changes} />
          <p>The change is recorded under your name and applies at once.</p>
        </ConfirmDialog>
      )}
    </form>
  );
}

function History({ changes }: Readonly<{ changes: SettingChange[] }>) {
  return (
    <section className="panel" aria-labelledby="history-heading">
      <h2 id="history-heading">Changes to the settings</h2>
      {changes.length === 0 ? (
        <p>Nothing has changed since the platform was set up.</p>
      ) : (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">When</th>
                <th scope="col">Setting</th>
                <th scope="col" className="number">
                  Before
                </th>
                <th scope="col" className="number">
                  After
                </th>
                <th scope="col">Changed by</th>
              </tr>
            </thead>
            <tbody>
              {changes.map(({ name, before, value, ...made }) => (
                <tr key={`${made.changed_at} ${name}`}>
                  <td className="mono nowrap">{dateTime(made.changed_at)}</td>
                  <td>{SETTING_LABELS[name]}</td>
                  <td className="number">{FIELDS[name].show(before)}</td>
                  <td className="number">{FIELDS[name].show(value)}</td>
                  <td>{made.changed_by}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function Models({ models }: Readonly<{ models: AllowedModel[] }>) {
  return (
    <section className="panel" aria-labelledby="models-heading">
      <h2 id="models-heading">Models allowed</h2>
      <p>
        The models the claim agent may use. They are set in{" "}
        <span className="mono">data/models.json</span> by the IT team, and can't
        be changed here.
      </p>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th scope="col">Model</th>
              <th scope="col">Reasoning efforts</th>
              <th scope="col" className="number">
                Input, per million tokens
              </th>
              <th scope="col" className="number">
                Output, per million tokens
              </th>
            </tr>
          </thead>
          <tbody>
            {models.map((model) => (
              <tr key={model.model}>
                <td className="mono">{model.model}</td>
                <td>{model.efforts.join(", ")}</td>
                <td className="number">{money(model.price_in)}</td>
                <td className="number">{money(model.price_out)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Appearance() {
  const id = useId();
  const [theme, setTheme] = useState(savedTheme);
  return (
    <section className="panel" aria-labelledby={id}>
      <h2 id={id}>Appearance</h2>
      <p>How the dashboard looks in this browser. It changes nothing else.</p>
      <div className="choices" role="radiogroup" aria-labelledby={id}>
        {THEMES.map((choice) => (
          <label key={choice}>
            <input
              type="radio"
              name="theme"
              checked={theme === choice}
              onChange={() => {
                setTheme(choice);
                chooseTheme(choice);
              }}
            />
            {THEME_LABELS[choice]}
          </label>
        ))}
      </div>
    </section>
  );
}

export function SettingsPage() {
  const { data, error, reload } = useApi<PlatformSettings>(
    paths.settings,
    false,
  );
  const { data: models } = useApi(paths.models, false);
  return (
    <section>
      <PageHeader
        title="Settings"
        purpose="The rules the claims platform works to. The claim agent and the improver can't change any of them."
      />
      <PageState
        what="The settings"
        error={error}
        loaded={data !== undefined}
        onRetry={reload}
      />
      {data && (
        <>
          <SettingsForm values={data.values} onSaved={reload} />
          {models && <Models models={models} />}
          <History changes={data.changes} />
        </>
      )}
      <Appearance />
    </section>
  );
}
