import { useEffect, useRef } from "react";
import type { ECharts } from "echarts/core";

import { echarts } from "../lib/echarts";
import type { DetectorLiteral, DriftEventPayload, TickTelemetry } from "../types/api";

interface Props {
  detector: DetectorLiteral;
  lastTick: TickTelemetry | undefined;
  driftEvents: DriftEventPayload[];
}

export function DriftStatusGauge({ detector, lastTick, driftEvents }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<ECharts | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const chart = echarts.init(el, undefined, { renderer: "canvas" });
    chartRef.current = chart;

    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);

    return () => {
      window.removeEventListener("resize", onResize);
      chart.dispose();
      chartRef.current = null;
    };
  }, []);

  const driftState = lastTick?.drift_state ?? "stable";
  const lastDriftTick = driftEvents[driftEvents.length - 1]?.tick ?? null;
  const ticksSinceDrift =
    lastTick && lastDriftTick !== null ? Math.max(0, lastTick.tick - lastDriftTick) : null;
  const inCooldown = ticksSinceDrift !== null && ticksSinceDrift > 0 && ticksSinceDrift <= 5;

  // Map live residual/score state into a clean 0–100% drift severity index.
  const scoreBase = lastTick ? Math.round(lastTick.mean_unsupervised_score * 100) : 0;
  const driftIndex =
    driftState === "drifting"
      ? Math.max(80, scoreBase)
      : driftState === "warning"
        ? Math.max(48, Math.min(79, scoreBase))
        : Math.min(44, scoreBase);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;

    chart.setOption({
      animation: false,
      backgroundColor: "transparent",
      series: [
        {
          name: "Drift Index",
          type: "gauge",
          startAngle: 200,
          endAngle: -20,
          min: 0,
          max: 100,
          radius: "92%",
          center: ["50%", "64%"],
          axisLine: {
            lineStyle: {
              width: 10,
              color: [
                [0.45, "#10b981"],
                [0.75, "#f59e0b"],
                [1, "#f43f5e"],
              ],
            },
          },
          pointer: {
            width: 3,
            length: "58%",
            itemStyle: { color: "#e2e8f0" },
          },
          axisTick: { show: false },
          splitLine: { length: 6, lineStyle: { color: "#475569", width: 1 } },
          axisLabel: { color: "#64748b", fontSize: 9, distance: 12 },
          detail: {
            valueAnimation: false,
            formatter: "{value}%",
            color:
              driftState === "drifting"
                ? "#fda4af"
                : driftState === "warning"
                  ? "#fcd34d"
                  : "#6ee7b7",
            fontSize: 18,
            fontFamily: "monospace",
            offsetCenter: [0, "24%"],
          },
          data: [{ value: driftIndex }],
        },
      ],
    });
  }, [driftIndex, driftState]);

  const statusLabel =
    driftState === "drifting"
      ? "Drifting"
      : driftState === "warning"
        ? "Warning"
        : "Nominal";

  return (
    <div className="flex h-full flex-col rounded-xl border border-slate-800 bg-slate-900/70 p-4">
      <div className="flex items-center justify-between">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
          Drift Status Gauge
        </h2>
        <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] uppercase text-cyan-300">
          {detector}
        </span>
      </div>
      <div ref={containerRef} className="h-[180px] w-full" />
      <div className="mt-1 flex items-center justify-between border-t border-slate-800/80 pt-2 font-mono text-[11px]">
        <span
          className={
            driftState === "drifting"
              ? "text-rose-300"
              : driftState === "warning"
                ? "text-amber-300"
                : "text-emerald-300"
          }
        >
          State: {statusLabel}
        </span>
        <span className="text-slate-400">
          {inCooldown
            ? `Cooldown: ${Math.max(1, 5 - (ticksSinceDrift ?? 0))}t left`
            : "Cooldown: ready"}
        </span>
      </div>
    </div>
  );
}
