import { useEffect, useRef } from "react";
import type { ECharts } from "echarts/core";

import { useTheme } from "../hooks/useTheme";
import { getChartTheme } from "../lib/chartTheme";
import { echarts } from "../lib/echarts";
import type { DriftEventPayload, TickTelemetry } from "../types/api";

interface Props {
  ticks: TickTelemetry[];
  driftEvents: DriftEventPayload[];
}

export function DriftStreamChart({ ticks, driftEvents }: Props) {
  const { theme } = useTheme();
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

    const c = getChartTheme(theme);
    const labels = ticks.map((t) => String(t.tick));
    const tickSet = new Set(labels);
    const residualSeries = ticks.map((t) => Number(t.mean_residual_norm.toFixed(4)));
    const unsupSeries = ticks.map((t) => Number(t.mean_unsupervised_score.toFixed(4)));
    const hybridSeries = ticks.map((t) => Number(t.mean_hybrid_score.toFixed(4)));

    const markLines = driftEvents
      .filter((d) => tickSet.has(String(d.tick)))
      .map((d) => ({
        xAxis: String(d.tick),
        lineStyle: { color: c.rose, type: "dashed" as const, width: 1.5 },
        label: {
          show: true,
          formatter: `Drift t${d.tick}`,
          color: c.roseText,
          fontSize: 10,
          fontFamily: "JetBrains Mono, monospace",
          backgroundColor: c.roseSoftBg,
          borderColor: c.roseSoftBorder,
          borderWidth: 1,
          padding: [2, 6],
          borderRadius: 4,
        },
      }));

    chart.setOption(
      {
        animation: false,
        backgroundColor: "transparent",
        tooltip: {
          trigger: "axis",
          backgroundColor: c.tooltipBg,
          borderColor: c.tooltipBorder,
          borderWidth: 1,
          textStyle: {
            color: c.tooltipText,
            fontSize: 11,
            fontFamily: "JetBrains Mono, monospace",
          },
          extraCssText: c.tooltipShadow,
        },
        legend: {
          top: 0,
          left: "center",
          textStyle: {
            color: c.textSecondary,
            fontSize: 11,
            fontFamily: "Plus Jakarta Sans, sans-serif",
          },
          itemWidth: 14,
          itemHeight: 8,
          itemGap: 20,
        },
        grid: { left: 48, right: 56, top: 56, bottom: 28 },
        xAxis: {
          type: "category",
          data: labels,
          boundaryGap: false,
          axisLine: { lineStyle: { color: c.axisLine } },
          axisTick: { show: false },
          axisLabel: {
            color: c.textSecondary,
            fontSize: 10,
            fontFamily: "JetBrains Mono, monospace",
          },
        },
        yAxis: [
          {
            type: "value",
            name: "Score",
            min: 0,
            max: 1,
            nameGap: 14,
            nameTextStyle: {
              color: c.textSecondary,
              fontSize: 10,
              fontFamily: "JetBrains Mono, monospace",
            },
            axisLabel: {
              color: c.textSecondary,
              fontSize: 10,
              fontFamily: "JetBrains Mono, monospace",
            },
            splitLine: { lineStyle: { color: c.gridLine, type: "dashed" } },
          },
          {
            type: "value",
            name: "Residual",
            nameGap: 14,
            nameTextStyle: {
              color: c.brassInk,
              fontSize: 10,
              fontFamily: "JetBrains Mono, monospace",
            },
            axisLabel: {
              color: c.textMuted,
              fontSize: 10,
              fontFamily: "JetBrains Mono, monospace",
            },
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
            smooth: 0.15,
            lineStyle: { color: c.indigo, width: 2.2 },
            itemStyle: { color: c.indigo },
            areaStyle: { color: c.indigoArea },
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
            lineStyle: { color: c.textMuted, width: 1.5, type: "dotted" },
            itemStyle: { color: c.textMuted },
          },
          {
            name: "Twin Residual Norm",
            type: "line",
            yAxisIndex: 1,
            data: residualSeries,
            showSymbol: false,
            smooth: 0.15,
            lineStyle: { color: c.brass, width: 1.9 },
            itemStyle: { color: c.brass },
            areaStyle: { color: c.brassArea },
          },
        ],
      },
      { notMerge: false },
    );
  }, [ticks, driftEvents, theme]);

  return (
    <div className="porcelain-card flex h-full flex-col p-5">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-[13px] font-semibold tracking-[-0.01em] text-[var(--ink-primary)]">
            Behavioral Twin Residual &amp; Anomaly Stream
          </h2>
          <p className="mt-0.5 text-[11px] text-[var(--ink-muted)]">
            Sliding 250-tick window · Canvas renderer · Rose markers denote ADWIN / KSWIN drift triggers
          </p>
        </div>
        <span className="rounded-full border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-2.5 py-0.5 font-mono text-[10px] font-medium tabular-nums text-[var(--ink-secondary)]">
          {ticks.length} / 250 ticks
        </span>
      </div>

      <div className="relative h-[300px] w-full">
        <div ref={containerRef} className="h-full w-full" />
        {ticks.length === 0 && (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
            <div className="rounded-full border border-[var(--border-hairline)] bg-[var(--bg-subtle)]/95 px-4 py-2 text-xs text-[var(--ink-secondary)] shadow-[var(--pill-shadow)]">
              Press <span className="font-semibold text-[var(--accent-indigo)]">Start</span> to
              replay chronological UNSW-NB15 traffic
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
