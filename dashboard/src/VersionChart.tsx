import type { Settings, Version, VersionScores } from "./api";
import { gradeScore, percent } from "./format";

const WIDTH = 560;
const HEIGHT = 240;
const PLOT = { left: 56, right: 104, top: 34, bottom: 30 };
/** With more versions than this, only the last one's value fits beside its dot. */
const MOST_LABELS = 8;

interface Tried {
  version: Version;
  value: number | null;
}

interface Measure {
  title: string;
  top: number;
  ticks: number[];
  floor: number;
  show: (value: number) => string;
  points: Tried[];
}

/** Where a value stands on the chart's one scale, from its floor to its top. */
function heightOf(value: number, top: number): number {
  const tall = HEIGHT - PLOT.top - PLOT.bottom;
  return HEIGHT - PLOT.bottom - (value / top) * tall;
}

function Dots({ title, top, show, points }: Readonly<Measure>) {
  const gap = (WIDTH - PLOT.left - PLOT.right) / points.length;
  return points.map(({ version, value }, index) => {
    const x = PLOT.left + gap * (index + 0.5);
    const kept = version.status === "kept";
    const labelled =
      points.length <= MOST_LABELS || index === points.length - 1;
    return (
      <g key={version.version} className="chart-point">
        <text x={x} y={HEIGHT - 8} textAnchor="middle" className="chart-axis">
          v{version.version}
        </text>
        {value !== null && (
          <>
            <title>
              {`${title} of version ${String(version.version)}: ${show(value)}, ${kept ? "kept" : "not kept"}`}
            </title>
            <circle
              cx={x}
              cy={heightOf(value, top)}
              r="16"
              fill="transparent"
            />
            <circle
              cx={x}
              cy={heightOf(value, top)}
              r={kept ? 8 : 6}
              className={kept ? "chart-kept" : "chart-dropped"}
            />
            {labelled && (
              <text
                x={x}
                y={heightOf(value, top) - 14}
                textAnchor="middle"
                className="chart-value"
              >
                {show(value)}
              </text>
            )}
          </>
        )}
      </g>
    );
  });
}

function MeasureChart(measure: Readonly<Measure>) {
  const { title, top, ticks, floor, show } = measure;
  return (
    <figure className="chart">
      <figcaption>{title}</figcaption>
      <svg
        viewBox={`0 0 ${String(WIDTH)} ${String(HEIGHT)}`}
        aria-hidden="true"
      >
        {ticks.map((tick) => (
          <g key={tick}>
            <line
              x1={PLOT.left}
              x2={WIDTH - PLOT.right}
              y1={heightOf(tick, top)}
              y2={heightOf(tick, top)}
              className="chart-grid"
            />
            <text
              x={PLOT.left - 8}
              y={heightOf(tick, top) + 5}
              textAnchor="end"
              className="chart-axis"
            >
              {show(tick)}
            </text>
          </g>
        ))}
        <line
          x1={PLOT.left}
          x2={WIDTH - PLOT.right}
          y1={heightOf(floor, top)}
          y2={heightOf(floor, top)}
          className="chart-floor"
        />
        <text
          x={WIDTH - PLOT.right + 8}
          y={heightOf(floor, top)}
          className="chart-axis"
        >
          <tspan>Objective</tspan>
          <tspan x={WIDTH - PLOT.right + 8} dy="1.1em">
            {show(floor)}
          </tspan>
        </text>
        <Dots {...measure} />
      </svg>
    </figure>
  );
}

interface Props {
  versions: Version[];
  scores: VersionScores[];
  settings: Settings;
}

/** The held-out accuracy and grade of each version with a verdict, on a chart each. */
export function VersionChart({ versions, scores, settings }: Readonly<Props>) {
  const tried = versions
    .filter(({ status }) => status !== "testing")
    .map((version) => ({
      version,
      held: scores.find((one) => one.version === version.version)?.held_out,
    }))
    .filter(({ held }) => held)
    .sort((a, b) => a.version.version - b.version.version);
  if (tried.length === 0)
    return <p>The first round shows how the current version scores.</p>;
  return (
    <>
      <p className="chart-key">
        <span className="key-kept">Kept</span>
        <span className="key-dropped">Not kept</span>
      </p>
      <div className="charts">
        <MeasureChart
          title="Accuracy"
          top={1}
          ticks={[0, 0.5, 1]}
          floor={settings.accuracy_floor}
          show={percent}
          points={tried.map(({ version, held }) => ({
            version,
            value: held?.accuracy ?? null,
          }))}
        />
        <MeasureChart
          title="Average grade, of 3"
          top={3}
          ticks={[0, 1.5, 3]}
          floor={settings.grade_floor}
          show={gradeScore}
          points={tried.map(({ version, held }) => ({
            version,
            value: held?.grade ?? null,
          }))}
        />
      </div>
      <p id="scores-label" className="chart-note">
        Held-out scores of each version tried
      </p>
      {/* A table ignores the hidden style's size, so an element around it has the style. */}
      <div className="visually-hidden">
        <table aria-labelledby="scores-label">
          <thead>
            <tr>
              <th scope="col">Version</th>
              <th scope="col">Status</th>
              <th scope="col">Accuracy</th>
              <th scope="col">Average grade</th>
            </tr>
          </thead>
          <tbody>
            {tried.map(({ version, held }) => (
              <tr key={version.version}>
                <th scope="row">Version {version.version}</th>
                <td>{version.status === "kept" ? "Kept" : "Not kept"}</td>
                <td>{percent(held?.accuracy ?? 0)}</td>
                <td>
                  {typeof held?.grade === "number"
                    ? gradeScore(held.grade)
                    : "Not graded"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
