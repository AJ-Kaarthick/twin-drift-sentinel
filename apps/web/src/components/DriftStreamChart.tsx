import { useEffect, useRef } from "react";
import type { ECharts } from "echarts/core";

import { echarts } from "../lib/echarts";
import type { DriftEventPayload, TickTelemetry } from "../types/api";

interface Props {
  ticks: TickTelemetry[];
  driftEvents: DriftEventPayload[];
}

export function DriftStreamChart({ ticks, driftEvents }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<ECharts | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const chart = echarts.init(el, undefined, { renderer: "canvas" });
    chartRef.current = chart;

    const handleResize = () => chart.resize();
    window.addEventListener("resize", handleResize);

    return () => {
      window.removeEventListener("resize", handleResize);
      chart.dispose();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;

    const labels = ticks.map((t) => String(t.tick));
    const tickSet = new Set(labels);
    const residualSeries = ticks.map((t) => Number(t.mean_residual_norm.toFixed(4)));
    const unsupSeries = ticks.map((t) => Number(t.mean_unsupervised_score.toFixed(4)));
    const hybridSeries = ticks.map((t) => Number(t.mean_hybrid_score.toFixed(4)));

    const markLines = driftEvents
      .filter((d) => tickSet.has(String(d.tick)))
      .map((d) => ({
        xAxis: String(d.tick),
        lineStyle: { color: "#f43f5e", type: "dashed" as const, width: 1.5 },
        label: {
          show: true,
          formatter: `Drift t${d.tick}`,
          color: "#fda4af",
          fontSize: 10,
          backgroundColor: "#4c0519",
          padding: [2, 4],
          borderRadius: 2,
        },
      }));

    chart.setOption(
      {
        animation: false,
        backgroundColor: "transparent",
        tooltip: {
          trigger: "axis",
          backgroundColor: "#0f172a",
          borderColor: "#334155",
          textStyle: { color: "#e2e8f0", fontSize: 12, fontFamily: "monospace" },
        },
        legend: {
          top: 0,
          left: "center",
          textStyle: { color: "#94a3b8", fontSize: 11 },
          itemWidth: 14,
          itemHeight: 8,
          itemGap: 16,
        },
        grid: { left: 48, right: 54, top: 52, bottom: 28 },
        xAxis: {
          type: "category",
          data: labels,
          boundaryGap: false,
          axisLine: { lineStyle: { color: "#334155" } },
          axisLabel: { color: "#64748b", fontSize: 10, fontFamily: "monospace" },
        },
        yAxis: [
          {
            type: "value",
            name: "Score",
            min: 0,
            max: 1,
            nameGap: 12,
            nameTextStyle: { color: "#64748b", fontSize: 10 },
            axisLabel: { color: "#64748b", fontSize: 10, fontFamily: "monospace" },
            splitLine: { lineStyle: { color: "#1e293b" } },
          },
          {
            type: "value",
            name: "Residual",
            nameGap: 12,
            nameTextStyle: { color: "#64748b", fontSize: 10 },
            axisLabel: { color: "#64748b", fontSize: 10, fontFamily: "monospace" },
            splitLine: { show: false },
          },
        ],
        series: [
          {
            name: "Hybrid Score",
            type: "line",
            yAxisIndex: 0,
            data: hybridSeries,
            showSymbol: false,
            lineStyle: { color: "#22d3ee", width: 2 },
            areaStyle: { color: "rgba(34, 211, 238, 0.08)" },
            markLine: {
              symbol: ["none", "none"],
              silent: true,
              data: markLines,
            },
          },
          {
            name: "Unsupervised Score",
            type: "line",
            yAxisIndex: 0,
            data: unsupSeries,
            showSymbol: false,
            lineStyle: { color: "#a78bfa", width: 1.5, type: "dotted" },
          },
          {
            name: "Twin Residual Norm",
            type: "line",
            yAxisIndex: 1,
            data: residualSeries,
            showSymbol: false,
            lineStyle: { color: "#f59e0b", width: 1.5 },
          },
        ],
      },
      { notMerge: false },
    );
  }, [ticks, driftEvents]);

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
      <div className="mb-2 flex items-center justify-between">
        <div>
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
            Behavioral Twin Residual & Anomaly Stream
          </h2>
          <p className="text-[11px] text-slate-500">
            Sliding 250-tick window · Canvas renderer · Vertical markers denote ADWIN/KSWIN drift triggers
          </p>
        </div>
        <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[10px] tabular-nums text-slate-400">
          {ticks.length}/250 ticks
        </span>
      </div>
      <div ref={containerRef} className="h-[290px] w-full" />
    </div>
  );
}
