import { scaleLinear, scaleLog } from "d3-scale";

import { ChartFigure } from "@/components/charts/ChartFigure";
import { formatEdge, oddsRatioTicks } from "@/lib/charts";
import { formatOddsRatio, formatPValue } from "@/lib/format";
import type { CurveRow } from "@/lib/report/types";

const W = 360;
const H = 220;
const LEFT = 36;
const RIGHT = 10;
const TOP = 10;
const BOTTOM = 26;

/** How many curve points the table fallback lists: enough to read the shape, not all 50. */
const TABLE_ROWS = 10;

/**
 * One predictor modelled as a curve. The line is the odds ratio at each value
 * against a reference value, with its 95% band, so the shape can be read the
 * way a single odds ratio could not show it.
 */
export function CurveChart({ curve }: { curve: CurveRow }) {
  const name = curve.label.replace(/ \(curve\)$/, "");
  const points = curve.curve;

  const x = scaleLinear()
    .domain([points[0].x, points[points.length - 1].x])
    .range([LEFT, W - RIGHT]);
  const low = Math.min(...points.map((p) => p.lo), 1);
  const high = Math.max(...points.map((p) => p.hi), 1);
  const y = scaleLog()
    .domain([low, high])
    .nice()
    .range([H - BOTTOM, TOP]);
  const [yMin, yMax] = y.domain();

  const line = points
    .map((p, i) => `${i ? "L" : "M"}${x(p.x)},${y(p.or)}`)
    .join(" ");
  const band =
    points.map((p, i) => `${i ? "L" : "M"}${x(p.x)},${y(p.hi)}`).join(" ") +
    " " +
    [...points]
      .reverse()
      .map((p) => `L${x(p.x)},${y(p.lo)}`)
      .join(" ") +
    " Z";

  const step = Math.max(Math.floor(points.length / TABLE_ROWS), 1);
  const listed = points.filter(
    (_, i) => i % step === 0 || i === points.length - 1,
  );

  return (
    <ChartFigure
      title={`${curve.label}: odds ratio against ${name} of ${formatEdge(curve.reference)}`}
      table={
        <table className="w-full text-left text-xs tabular-nums">
          <caption className="sr-only">
            Odds ratio and 95% interval at {listed.length} values of {name},
            against {formatEdge(curve.reference)}.
          </caption>
          <thead className="text-ink-muted">
            <tr>
              <th scope="col" className="py-1 pr-3 font-medium">
                {name}
              </th>
              <th scope="col" className="py-1 pr-3 text-right font-medium">
                Odds ratio
              </th>
              <th scope="col" className="py-1 text-right font-medium">
                95% CI
              </th>
            </tr>
          </thead>
          <tbody className="divide-line divide-y">
            {listed.map((p) => (
              <tr key={p.x}>
                <th scope="row" className="py-1 pr-3 font-normal">
                  {formatEdge(p.x)}
                </th>
                <td className="py-1 pr-3 text-right">
                  {formatOddsRatio(p.or)}
                </td>
                <td className="py-1 text-right">
                  {formatOddsRatio(p.lo)} to {formatOddsRatio(p.hi)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      }
    >
      <svg
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={`${curve.label}. The odds are highest at ${formatEdge(curve.highest.x)} (odds ratio ${formatOddsRatio(curve.highest.or)}) and lowest at ${formatEdge(curve.lowest.x)} (odds ratio ${formatOddsRatio(curve.lowest.or)}), against ${formatEdge(curve.reference)}.`}
        className="h-auto w-full"
      >
        {oddsRatioTicks(yMin, yMax).map((t) => (
          <g key={t}>
            <line
              x1={LEFT}
              x2={W - RIGHT}
              y1={y(t)}
              y2={y(t)}
              className={t === 1 ? "stroke-chart-ref" : "stroke-chart-grid"}
              strokeDasharray={t === 1 ? "4 3" : undefined}
            />
            <text
              x={LEFT - 6}
              y={y(t) + 3}
              textAnchor="end"
              className="fill-ink-muted text-[9px]"
            >
              {formatEdge(t)}
            </text>
          </g>
        ))}
        {x.ticks(6).map((t) => (
          <text
            key={t}
            x={x(t)}
            y={H - 8}
            textAnchor="middle"
            className="fill-ink-muted text-[9px]"
          >
            {formatEdge(t)}
          </text>
        ))}

        <path d={band} className="fill-chart-1/20" />
        <path
          d={line}
          className="stroke-chart-1"
          fill="none"
          strokeWidth={2}
          strokeLinejoin="round"
        />
        {/* The reference value sits at an odds ratio of 1 by definition. */}
        <circle
          cx={x(curve.reference)}
          cy={y(1)}
          r={3.5}
          className="fill-surface stroke-chart-1"
          strokeWidth={1.5}
        />
      </svg>

      <p className="text-ink-faint mt-1 text-xs">
        Vertical axis: odds ratio (log scale). The ring marks the reference
        value; the shaded band is the 95% interval.
      </p>
      <p className="mt-3 text-sm">{curve.interpretation}</p>
      <p className="text-ink-faint mt-2 text-xs">
        Joint test of all three parts: {formatPValue(curve.pValue)}. Test that
        it differs from a straight line: {formatPValue(curve.curvaturePValue)}.
      </p>
    </ChartFigure>
  );
}
