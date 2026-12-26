import { useEffect, useRef } from "react";
import type { ECharts } from "echarts/core";

import { useTheme } from "../hooks/useTheme";
import { getChartTheme } from "../lib/chartTheme";
import { echarts } from "../lib/echarts";
import type { DetectorLiteral, DriftEventPayload, TickTelemetry } from "../types/api";

interface Props {
  detector: DetectorLiteral;
  lastTick: TickTelemetry | undefined;
  driftEvents: DriftEventPayload[];
}

export function DriftStatusGauge({ detector, lastTick, driftEvents }: Props) {
  const { theme } = useTheme();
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

  const lastDriftTick = driftEvents[driftEvents.length - 1]?.tick ?? null;
  const ticksSinceDrift =
    lastTick && lastDriftTick !== null ? Math.max(0, lastTick.tick - lastDriftTick) : null;
  const inCooldown = ticksSinceDrift !== null && ticksSinceDrift > 0 && ticksSinceDrift <= 5;

  // Honest drift metric: actual mean residual norm relative to warmup baseline.
  const shiftRatio = lastTick ? Math.max(0, Number(lastTick.residual_shift_ratio.toFixed(2))) : 0;
  const gaugeValue = Math.min(4.0, shiftRatio);

  const severity: "nominal" | "elevated" | "severe" =
    shiftRatio >= 2.5 ? "severe" : shiftRatio >= 1.5 ? "elevated" : "nominal";

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;

    const c = getChartTheme(theme);

    chart.setOption({
      animation: false,
      backgroundColor: "transparent",
      series: [
        {
          name: "Residual Shift Ratio",
          type: "gauge",
          startAngle: 200,
          endAngle: -20,
          min: 0,
          max: 4,
          splitNumber: 4,
          radius: "92%",
          center: ["50%", "66%"],
          axisLine: {
            roundCap: true,
            lineStyle: {
              width: 12,
              color: [
                [0.375, c.sage], // 0 – 1.5x Nominal
                [0.625, c.brass], // 1.5 – 2.5x Elevated
                [1, c.rose], // 2.5x+ Severe Shift
              ],
            },
          },
          pointer: {
            width: 3,
            length: "56%",
            itemStyle: { color: c.textPrimary },
          },
          anchor: {
            show: true,
            showAbove: true,
            size: 10,
            itemStyle: {
              color: c.gaugeAnchorBg,
              borderColor: c.textPrimary,
              borderWidth: 2,
            },
          },
          axisTick: { show: false },
          splitLine: { length: 7, lineStyle: { color: c.gaugeSplit, width: 1.2 } },
          axisLabel: {
            color: c.textMuted,
            fontSize: 9,
            distance: 15,
            fontFamily: "JetBrains Mono, monospace",
            formatter: (v: number) => `${v}×`,
          },
          detail: {
            valueAnimation: false,
            formatter: () => `${shiftRatio.toFixed(2)}×`,
            color:
              severity === "severe"
                ? c.rose
                : severity === "elevated"
                  ? c.brassInk
                  : c.sage,
            fontSize: 23,
            fontWeight: 600,
            fontFamily: "JetBrains Mono, monospace",
            offsetCenter: [0, "28%"],
          },
          data: [{ value: gaugeValue }],
        },
      ],
    });
  }, [gaugeValue, shiftRatio, severity, theme]);

  const statusLabel =
    severity === "severe"
      ? "Severe Shift"
      : severity === "elevated"
        ? "Elevated"
        : "Nominal";

  const statePillClass =
    severity === "severe"
      ? "border-[var(--accent-rose-border)] bg-[var(--accent-rose-soft)] text-[var(--accent-rose)]"
      : severity === "elevated"
        ? "border-[var(--accent-brass-border)] bg-[var(--accent-brass-soft)] text-[var(--accent-brass-ink)]"
        : "border-[var(--accent-sage-border)] bg-[var(--accent-sage-soft)] text-[var(--accent-sage)]";

  return (
    <div className="porcelain-card flex h-full flex-col justify-between p-5">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h2 className="text-[13px] font-semibold tracking-[-0.01em] text-[var(--ink-primary)]">
            Drift Status Gauge
          </h2>
          <p className="mt-0.5 text-[11px] text-[var(--ink-muted)]">
            Mean Twin Residual vs. Warmup Baseline
          </p>
        </div>
        <span className="rounded-full border border-[var(--accent-indigo-border)] bg-[var(--accent-indigo-soft)] px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase text-[var(--accent-indigo)]">
          {detector}
        </span>
      </div>

      <div ref={containerRef} className="h-[225px] w-full" />

      <div className="space-y-2 border-t border-[var(--border-subtle)] pt-3">
        <div className="flex items-center justify-between text-xs">
          <span
            className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${statePillClass}`}
          >
            {statusLabel}
          </span>
          <span className="font-mono text-[11px] tabular-nums text-[var(--ink-secondary)]">
            {inCooldown
              ? `Cooldown: ${Math.max(1, 5 - (ticksSinceDrift ?? 0))}t left`
              : "Cooldown: ready"}
          </span>
        </div>
        <div className="flex items-center justify-between font-mono text-[10px] text-[var(--ink-muted)]">
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-[var(--accent-sage)]" /> 0–1.5× Nominal
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-[var(--accent-brass)]" /> 1.5–2.5× Elev
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-[var(--accent-rose)]" /> 2.5×+ Severe
          </span>
        </div>
      </div>
    </div>
  );
}
