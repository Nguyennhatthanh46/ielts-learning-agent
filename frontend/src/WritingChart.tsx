import { useEffect, useMemo, useRef } from "react";
import type { ReactNode } from "react";
import {
  ArcElement, BarController, BarElement, CategoryScale, Chart, LineController,
  LineElement, LinearScale, PieController, PointElement, Tooltip,
} from "chart.js";
import type { ChartConfiguration, Plugin } from "chart.js";
import type { Table } from "./api.ts";

Chart.register(
  ArcElement, BarController, BarElement, CategoryScale, LineController,
  LineElement, LinearScale, PieController, PointElement, Tooltip,
);

type PlotType = "bar" | "line" | "pie";
type Plot = ChartConfiguration<PlotType, number[], string>;

const types = new Map<string, PlotType>([
  ["line_graph", "line"],
  ["bar_chart", "bar"],
  ["bar_chart_and_table", "bar"],
  ["pie_chart", "pie"],
]);
const palette = ["#245c47", "#3b627e", "#85553e", "#66557b", "#3f6e71", "#765f31"];
const muted = "#54635b";
const grid = "#dce3dc";
const options = { responsive: true, maintainAspectRatio: false, animation: false, color: muted } as const;

const pieLabels: Plugin<PlotType> = {
  id: "writingPieLabels",
  afterDatasetsDraw(chart) {
    const { ctx } = chart;
    ctx.save();
    ctx.font = "600 11px system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillStyle = "#fff";
    chart.getDatasetMeta(0).data.forEach((arc, index) => {
      const value = chart.data.datasets[0].data[index];
      if (!(arc instanceof ArcElement) || typeof value !== "number" || value === 0) return;
      const angle = (arc.startAngle + arc.endAngle) / 2;
      const radius = arc.outerRadius * .74;
      ctx.fillText(`${value}%`, arc.x + Math.cos(angle) * radius, arc.y + Math.sin(angle) * radius);
    });
    ctx.restore();
  },
};

function makePlots(questionType: string, { columns, rows }: Table) {
  const type = types.get(questionType);
  if (!type || columns.length < 2 || !rows.length) return null;

  const labels = rows.map(([label]) => label);
  const series = columns.slice(1).map((heading, index) => {
    const [, label = heading, unit = ""] = heading.match(/^(.+?)\s*\(([^()]+)\)$/) ?? [];
    const values = rows.map((row) => {
      const cell = row[index + 1]?.trim();
      return cell ? Number(cell) : NaN;
    });
    return { label, unit, values };
  });
  const unit = series[0].unit;
  if (series.some((entry) => entry.unit !== unit || !entry.values.every(Number.isFinite))) return null;

  const legend = type === "pie" ? labels : series.map(({ label }) => label);
  const colors = legend.map((_, index) => palette[index % palette.length]);
  if (type === "pie") {
    if (series.some(({ values }) => values.some((value) => value < 0) || !values.some((value) => value > 0))) {
      return null;
    }
    const plots = series.map(({ label, values }) => ({
      label,
      config: {
        type,
        data: { labels, datasets: [{ data: values, backgroundColor: colors, borderColor: "#fff" }] },
        options: { ...options },
        plugins: [pieLabels],
      } satisfies Plot,
    }));
    return { unit, legend, colors, plots };
  }

  const config: Plot = {
    type,
    data: {
      labels,
      datasets: series.map(({ label, values }, index) => ({
        label,
        data: values,
        backgroundColor: colors[index],
        borderColor: colors[index],
        ...(type === "line" ? { borderWidth: 2, pointRadius: 3, borderDash: index ? [index * 3, 3] : [] } : {}),
      })),
    },
    options: {
      ...options,
      scales: {
        x: { title: { display: true, text: columns[0], color: muted }, grid: { display: false } },
        y: { beginAtZero: type === "bar", grid: { color: grid } },
      },
    },
  };
  return { unit, legend, colors, plots: [{ label: "", config }] };
}

function ChartCanvas({ config, label }: { config: Plot; label: string }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const chart = new Chart(canvas.current!, config);
    return () => chart.destroy();
  }, [config]);
  return (
    <div className="chart-canvas">
      <canvas ref={canvas} role="img" aria-label={label} />
    </div>
  );
}

export function WritingChart({ table, questionType, title, children }: {
  table: Table;
  questionType: string;
  title: string | null;
  children: ReactNode;
}) {
  const data = useMemo(() => makePlots(questionType, table), [questionType, table]);
  if (!data) return children;
  const caption = title || "Task 1 chart";

  return (
    <>
      <figure className="task-chart">
        <figcaption>
          <strong>{caption}</strong>
          {data.unit && <span className="muted">{data.unit}</span>}
        </figcaption>
        <div className={data.plots.length > 1 ? "chart-plots chart-plots-pair" : "chart-plots"}>
          {data.plots.map(({ label, config }) => (
            <div key={label}>
              {label && <p className="chart-period">{label}</p>}
              <ChartCanvas config={config} label={label ? `${caption} (${label})` : caption} />
            </div>
          ))}
        </div>
        <ul className="chart-legend">
          {data.legend.map((label, index) => (
            <li key={label}><span aria-hidden="true" style={{ backgroundColor: data.colors[index] }} />{label}</li>
          ))}
        </ul>
      </figure>
      <details className="chart-data">
        <summary>View chart data</summary>
        {children}
      </details>
    </>
  );
}
