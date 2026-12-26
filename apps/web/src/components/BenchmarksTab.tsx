import { useCallback, useEffect, useRef, useState } from "react";
import type { ECharts } from "echarts/core";
import { AlertCircle, PlayCircle, Trophy } from "lucide-react";

import { useTheme } from "../hooks/useTheme";
import { ApiError, sentinelApi } from "../lib/api";
import { getChartTheme, type ChartPalette } from "../lib/chartTheme";
import { echarts } from "../lib/echarts";
import type {
  BenchmarkRunStatusResponse,
  BenchmarkSummaryResponse,
} from "../types/api";

function makeTooltipConfig(c: ChartPalette) {
  return {
    backgroundColor: c.tooltipBg,
    borderColor: c.tooltipBorder,
    borderWidth: 1,
    textStyle: {
      color: c.tooltipText,
      fontSize: 11,
      fontFamily: "JetBrains Mono, monospace",
    },
    extraCssText: c.tooltipShadow,
  };
}

function ModelComparisonChart({ summary }: { summary: BenchmarkSummaryResponse }) {
  const { theme } = useTheme();
  const ref = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<ECharts | null>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const chart = echarts.init(el, undefined, { renderer: "canvas" });
    chartRef.current = chart;
    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.dispose();
    };
  }, []);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const c = getChartTheme(theme);
    const models = summary.model_comparison.map((m) => m.model);
    chart.setOption({
      animation: false,
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow", shadowStyle: { color: c.barShadow } },
        ...makeTooltipConfig(c),
      },
      legend: {
        top: 0,
        left: "center",
        textStyle: {
          color: c.textSecondary,
          fontSize: 11,
          fontFamily: "Plus Jakarta Sans, sans-serif",
        },
        itemGap: 16,
      },
      grid: { left: 42, right: 16, top: 44, bottom: 32 },
      xAxis: {
        type: "category",
        data: models,
        axisTick: { show: false },
        axisLabel: {
          color: c.textSecondary,
          fontSize: 10,
          fontFamily: "JetBrains Mono, monospace",
        },
        axisLine: { lineStyle: { color: c.axisLine } },
      },
      yAxis: {
        type: "value",
        min: 0,
        max: 1,
        axisLabel: {
          color: c.textMuted,
          fontSize: 10,
          fontFamily: "JetBrains Mono, monospace",
        },
        splitLine: { lineStyle: { color: c.gridLine, type: "dashed" } },
      },
      series: [
        {
          name: "PR-AUC",
          type: "bar",
          barMaxWidth: 22,
          data: summary.model_comparison.map((m) => m.pr_auc),
          itemStyle: { color: c.indigo, borderRadius: [6, 6, 0, 0] },
        },
        {
          name: "F1 Score",
          type: "bar",
          barMaxWidth: 22,
          data: summary.model_comparison.map((m) => m.f1),
          itemStyle: { color: c.sage, borderRadius: [6, 6, 0, 0] },
        },
        {
          name: "Post-Drift FPR",
          type: "bar",
          barMaxWidth: 22,
          data: summary.model_comparison.map((m) => m.post_drift_fpr),
          itemStyle: { color: c.rose, borderRadius: [6, 6, 0, 0] },
        },
        {
          name: "Overall FPR",
          type: "bar",
          barMaxWidth: 22,
          data: summary.model_comparison.map((m) => m.overall_fpr),
          itemStyle: { color: c.brass, borderRadius: [6, 6, 0, 0] },
        },
      ],
    });
  }, [summary, theme]);

  return <div ref={ref} className="h-[275px] w-full" />;
}

function BudgetAblationChart({ summary }: { summary: BenchmarkSummaryResponse }) {
  const { theme } = useTheme();
  const ref = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<ECharts | null>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const chart = echarts.init(el, undefined, { renderer: "canvas" });
    chartRef.current = chart;
    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.dispose();
    };
  }, []);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const c = getChartTheme(theme);
    const budgets = Array.from(
      new Set(summary.budget_ablation.map((b) => `${b.budget_pct.toFixed(1)}%`)),
    );
    const unc = summary.budget_ablation.filter((b) => b.strategy === "uncertainty");
    const rnd = summary.budget_ablation.filter((b) => b.strategy === "random");

    chart.setOption({
      animation: false,
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        ...makeTooltipConfig(c),
      },
      legend: {
        top: 0,
        left: "center",
        textStyle: {
          color: c.textSecondary,
          fontSize: 11,
          fontFamily: "Plus Jakarta Sans, sans-serif",
        },
      },
      grid: { left: 42, right: 18, top: 44, bottom: 32 },
      xAxis: {
        type: "category",
        data: budgets,
        axisTick: { show: false },
        axisLabel: {
          color: c.textSecondary,
          fontSize: 10,
          fontFamily: "JetBrains Mono, monospace",
        },
        axisLine: { lineStyle: { color: c.axisLine } },
      },
      yAxis: {
        type: "value",
        min: 0.6,
        max: 1.0,
        axisLabel: {
          color: c.textMuted,
          fontSize: 10,
          fontFamily: "JetBrains Mono, monospace",
        },
        splitLine: { lineStyle: { color: c.gridLine, type: "dashed" } },
      },
      series: [
        {
          name: "Uncertainty F1",
          type: "line",
          smooth: 0.25,
          symbolSize: 7,
          data: unc.map((r) => r.f1),
          lineStyle: { color: c.indigo, width: 2.4 },
          itemStyle: { color: c.indigo },
          areaStyle: { color: c.indigoArea },
        },
        {
          name: "Random F1",
          type: "line",
          smooth: 0.25,
          symbolSize: 7,
          data: rnd.map((r) => r.f1),
          lineStyle: { color: c.textMuted, width: 2, type: "dashed" },
          itemStyle: { color: c.textMuted },
        },
      ],
    });
  }, [summary, theme]);

  return <div ref={ref} className="h-[275px] w-full" />;
}

function FprTrajectoryChart({ summary }: { summary: BenchmarkSummaryResponse }) {
  const { theme } = useTheme();
  const ref = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<ECharts | null>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const chart = echarts.init(el, undefined, { renderer: "canvas" });
    chartRef.current = chart;
    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.dispose();
    };
  }, []);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const c = getChartTheme(theme);
    const pts = summary.fpr_trajectory;
    const ticks = pts.map((p) => String(p.tick ?? 0));
    const driftTick = summary.dataset_profile.drift_injection_tick;
    const postDriftEnd = driftTick + 40;

    const nearestLabel = (target: number) =>
      pts.length > 0
        ? String(
            pts.reduce((best, cur) =>
              Math.abs((cur.tick ?? 0) - target) < Math.abs((best.tick ?? 0) - target)
                ? cur
                : best,
            ).tick ?? target,
          )
        : String(target);

    const driftLabel = nearestLabel(driftTick);
    const bandEndLabel = nearestLabel(postDriftEnd);

    chart.setOption({
      animation: false,
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        ...makeTooltipConfig(c),
      },
      legend: {
        top: 0,
        left: "center",
        textStyle: {
          color: c.textSecondary,
          fontSize: 11,
          fontFamily: "Plus Jakarta Sans, sans-serif",
        },
        itemGap: 20,
      },
      grid: { left: 48, right: 24, top: 56, bottom: 32 },
      xAxis: {
        type: "category",
        data: ticks,
        boundaryGap: false,
        axisTick: { show: false },
        axisLabel: {
          color: c.textSecondary,
          fontSize: 10,
          fontFamily: "JetBrains Mono, monospace",
        },
        axisLine: { lineStyle: { color: c.axisLine } },
      },
      yAxis: {
        type: "value",
        name: "FPR",
        min: 0,
        nameGap: 14,
        nameTextStyle: {
          color: c.textSecondary,
          fontSize: 10,
          fontFamily: "JetBrains Mono, monospace",
        },
        axisLabel: {
          color: c.textMuted,
          fontSize: 10,
          fontFamily: "JetBrains Mono, monospace",
        },
        splitLine: { lineStyle: { color: c.gridLine, type: "dashed" } },
      },
      series: [
        {
          name: "isolation_forest",
          type: "line",
          showSymbol: false,
          smooth: 0.15,
          data: pts.map((p) => p.isolation_forest ?? 0),
          lineStyle: { color: c.brass, width: 1.9 },
          itemStyle: { color: c.brass },
          markLine: {
            symbol: ["none", "none"],
            silent: true,
            data: [
              {
                xAxis: driftLabel,
                lineStyle: { color: c.rose, type: "dashed", width: 1.5 },
                label: {
                  show: true,
                  position: "end",
                  distance: 6,
                  formatter: `Drift t${driftTick}`,
                  color: c.roseText,
                  fontSize: 10,
                  fontFamily: "JetBrains Mono, monospace",
                  backgroundColor: c.roseSoftBg,
                  borderColor: c.roseSoftBorder,
                  borderWidth: 1,
                  padding: [2, 6],
                  borderRadius: 4,
                },
              },
            ],
          },
          markArea: {
            silent: true,
            itemStyle: { color: c.markAreaBg },
            data:
              driftLabel !== bandEndLabel
                ? [
                    [
                      {
                        xAxis: driftLabel,
                        label: {
                          show: true,
                          position: "insideBottom",
                          distance: 8,
                          padding: [2, 6],
                          formatter: "post-drift window",
                          color: c.markAreaText,
                          fontSize: 10,
                          fontFamily: "JetBrains Mono, monospace",
                        },
                      },
                      { xAxis: bandEndLabel },
                    ],
                  ]
                : [],
          },
        },
        {
          name: "static_dbscan",
          type: "line",
          showSymbol: false,
          smooth: 0.15,
          data: pts.map((p) => p.static_dbscan ?? 0),
          lineStyle: { color: c.textMuted, width: 1.8, type: "dotted" },
          itemStyle: { color: c.textMuted },
        },
        {
          name: "hybrid_active_1pct",
          type: "line",
          showSymbol: false,
          smooth: 0.15,
          data: pts.map((p) => p.hybrid_active_1pct ?? 0),
          lineStyle: { color: c.indigo, width: 2.3 },
          itemStyle: { color: c.indigo },
          areaStyle: { color: c.indigoArea },
        },
      ],
    });
  }, [summary, theme]);

  return <div ref={ref} className="h-[275px] w-full" />;
}

export function BenchmarksTab() {
  const [summary, setSummary] = useState<BenchmarkSummaryResponse | null>(null);
  const [status, setStatus] = useState<BenchmarkRunStatusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [sum, st] = await Promise.all([
        sentinelApi.getBenchmarkSummary(),
        sentinelApi.getBenchmarkStatus(),
      ]);
      setSummary(sum);
      setStatus(st);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load benchmark summary.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSummary();
  }, [loadSummary]);

  // Poll /benchmarks/status while a background run is active.
  useEffect(() => {
    if (status?.status !== "running") return;
    const timer = window.setInterval(async () => {
      try {
        const next = await sentinelApi.getBenchmarkStatus();
        setStatus(next);
        if (next.status === "completed") {
          setNotice("Benchmark run completed. Refreshed latest metrics.");
          await loadSummary();
        } else if (next.status === "failed") {
          setError(next.error ?? "Benchmark run failed.");
        }
      } catch {
        // Ignore transient poll error.
      }
    }, 3000);
    return () => window.clearInterval(timer);
  }, [status?.status, loadSummary]);

  const handleRerun = async () => {
    setError(null);
    setNotice(null);
    try {
      const next = await sentinelApi.runBenchmarks({});
      setStatus(next);
      setNotice(`Started background benchmark job ${next.job_id ?? ""}.`);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setNotice("A benchmark job is already running. Polling status…");
        setStatus(await sentinelApi.getBenchmarkStatus());
      } else {
        setError(err instanceof ApiError ? err.detail : "Failed to start benchmark job.");
      }
    }
  };

  const bestF1 = summary ? Math.max(...summary.model_comparison.map((m) => m.f1)) : 0;
  const hybridRow = summary?.model_comparison.find((m) => m.model === "hybrid_active_1pct");
  const ifRow = summary?.model_comparison.find((m) => m.model === "isolation_forest");

  return (
    <div className="space-y-5">
      {/* Headline Editorial Summary Strip */}
      <div className="porcelain-card p-6">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[var(--border-subtle)] pb-4">
          <div>
            <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.09em] text-[var(--accent-indigo)]">
              Offline Evaluation Report
            </p>
            <h2 className="font-serif-editorial mt-1 text-2xl font-medium tracking-[-0.015em] text-[var(--ink-primary)]">
              Benchmark &amp; Ablation Summary
            </h2>
            {summary && (
              <p className="mt-1 font-mono text-[11px] text-[var(--ink-muted)]">
                run_id={summary.run_id} ·{" "}
                {summary.dataset_profile.dataset_rows.toLocaleString()} rows (warmup{" "}
                {summary.dataset_profile.warmup_rows.toLocaleString()}, drift tick{" "}
                {summary.dataset_profile.drift_injection_tick})
              </p>
            )}
          </div>
          <div className="flex items-center gap-2">
            {status && (
              <span className="rounded-full border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-3 py-1 font-mono text-[10px] font-medium uppercase text-[var(--ink-secondary)]">
                status: {status.status}
              </span>
            )}
            <button
              type="button"
              onClick={() => void handleRerun()}
              disabled={status?.status === "running"}
              className="inline-flex items-center gap-1.5 rounded-full bg-[var(--accent-indigo)] px-4 py-1.5 text-xs font-semibold text-white transition-all duration-150 hover:bg-[var(--accent-indigo-hover)] disabled:opacity-50"
            >
              <PlayCircle className="h-3.5 w-3.5" />
              {status?.status === "running" ? "Running…" : "Re-run Benchmarks"}
            </button>
          </div>
        </div>

        {summary && hybridRow && (
          <div className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-4">
            <div>
              <p className="text-[10px] font-semibold uppercase tracking-[0.07em] text-[var(--ink-muted)]">
                Hybrid 1% F1
              </p>
              <p className="font-serif-editorial mt-1 text-3xl font-medium tabular-nums text-[var(--accent-sage)]">
                {hybridRow.f1.toFixed(4)}
              </p>
              {ifRow && (
                <p className="mt-0.5 font-mono text-[11px] text-[var(--ink-secondary)]">
                  +{(hybridRow.f1 - ifRow.f1).toFixed(4)} vs Isolation Forest
                </p>
              )}
            </div>
            <div>
              <p className="text-[10px] font-semibold uppercase tracking-[0.07em] text-[var(--ink-muted)]">
                Hybrid PR-AUC
              </p>
              <p className="font-serif-editorial mt-1 text-3xl font-medium tabular-nums text-[var(--accent-indigo)]">
                {hybridRow.pr_auc.toFixed(4)}
              </p>
              <p className="mt-0.5 font-mono text-[11px] text-[var(--ink-muted)]">
                {hybridRow.labels_used} labels (1.0% budget)
              </p>
            </div>
            <div>
              <p className="text-[10px] font-semibold uppercase tracking-[0.07em] text-[var(--ink-muted)]">
                Overall FPR
              </p>
              <p className="font-serif-editorial mt-1 text-3xl font-medium tabular-nums text-[var(--ink-primary)]">
                {(hybridRow.overall_fpr * 100).toFixed(2)}%
              </p>
              {ifRow && (
                <p className="mt-0.5 font-mono text-[11px] text-[var(--ink-secondary)]">
                  vs {(ifRow.overall_fpr * 100).toFixed(2)}% Isolation Forest
                </p>
              )}
            </div>
            <div>
              <p className="text-[10px] font-semibold uppercase tracking-[0.07em] text-[var(--ink-muted)]">
                Attack Ratio
              </p>
              <p className="font-serif-editorial mt-1 text-3xl font-medium tabular-nums text-[var(--ink-primary)]">
                {(summary.dataset_profile.attack_ratio * 100).toFixed(2)}%
              </p>
              <p className="mt-0.5 font-mono text-[11px] text-[var(--ink-muted)]">
                {summary.dataset_profile.stream_ticks} stream ticks
              </p>
            </div>
          </div>
        )}
      </div>

      {notice && (
        <div className="rounded-xl border border-[var(--accent-indigo-border)] bg-[var(--accent-indigo-soft)] px-3.5 py-2.5 text-xs text-[var(--accent-indigo)]">
          {notice}
        </div>
      )}

      {error && (
        <div className="flex items-center gap-2 rounded-xl border border-[var(--accent-rose-border)] bg-[var(--accent-rose-soft)] px-3.5 py-2.5 text-xs text-[var(--accent-rose-ink)]">
          <AlertCircle className="h-4 w-4 shrink-0 text-[var(--accent-rose)]" />
          <span>{error}</span>
        </div>
      )}

      {loading && !summary ? (
        <div className="porcelain-card p-10 text-center text-xs text-[var(--ink-muted)]">
          Loading benchmark summary…
        </div>
      ) : summary ? (
        <>
          {/* Full-Width Rolling FPR Trajectory */}
          <div className="porcelain-card p-5">
            <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
              <div>
                <h3 className="text-[13px] font-semibold tracking-[-0.01em] text-[var(--ink-primary)]">
                  Rolling False Positive Rate (FPR) Trajectory
                </h3>
                <p className="mt-0.5 text-[11px] text-[var(--ink-muted)]">
                  Post-drift spike and recovery comparison across static baselines and 1% active
                  hybrid (load_surge at tick {summary.dataset_profile.drift_injection_tick})
                </p>
              </div>
              <span className="rounded-full border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-2.5 py-0.5 font-mono text-[10px] tabular-nums text-[var(--ink-secondary)]">
                {summary.fpr_trajectory.length} samples
              </span>
            </div>
            <FprTrajectoryChart summary={summary} />
          </div>

          {/* Two-Column Comparison Charts */}
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
            <div className="porcelain-card p-5 xl:col-span-7">
              <h3 className="mb-3 text-[13px] font-semibold tracking-[-0.01em] text-[var(--ink-primary)]">
                Core Model Comparison (load_surge Drift)
              </h3>
              <ModelComparisonChart summary={summary} />
            </div>
            <div className="porcelain-card p-5 xl:col-span-5">
              <h3 className="mb-3 text-[13px] font-semibold tracking-[-0.01em] text-[var(--ink-primary)]">
                Label Budget Ablation (0.5% / 1.0% / 2.0%)
              </h3>
              <BudgetAblationChart summary={summary} />
            </div>
          </div>

          {/* Full Scientific Metrics Table */}
          <div className="porcelain-card overflow-x-auto p-5">
            <h3 className="mb-3 text-[13px] font-semibold tracking-[-0.01em] text-[var(--ink-primary)]">
              Full Evaluation Metrics
            </h3>
            <table className="w-full text-left font-mono text-xs tabular-nums">
              <thead className="border-b border-[var(--border-input)] text-[10px] uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                <tr>
                  <th className="py-2.5 pr-3">Model</th>
                  <th className="py-2.5 px-3 text-right">PR-AUC</th>
                  <th className="py-2.5 px-3 text-right">Overall FPR</th>
                  <th className="py-2.5 px-3 text-right">Post-Drift FPR</th>
                  <th className="py-2.5 px-3 text-right">Precision</th>
                  <th className="py-2.5 px-3 text-right">Recall</th>
                  <th className="py-2.5 px-3 text-right">F1</th>
                  <th className="py-2.5 px-3 text-right">Drift Delay</th>
                  <th className="py-2.5 pl-3 text-right">Labels</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {summary.model_comparison.map((row) => {
                  const isWinner = row.f1 === bestF1;
                  return (
                    <tr
                      key={row.model}
                      className={
                        isWinner
                          ? "bg-[var(--accent-sage-soft)] text-[var(--accent-sage-ink)]"
                          : "text-[var(--ink-primary)] transition-colors hover:bg-[var(--bg-surface-hover)]"
                      }
                    >
                      <td className="py-2.5 pr-3 font-medium">
                        <span className="inline-flex items-center gap-1.5">
                          {isWinner && <Trophy className="h-3.5 w-3.5 text-[var(--accent-sage)]" />}
                          {row.model}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-right">{row.pr_auc.toFixed(4)}</td>
                      <td className="py-2.5 px-3 text-right">{row.overall_fpr.toFixed(4)}</td>
                      <td className="py-2.5 px-3 text-right">{row.post_drift_fpr.toFixed(4)}</td>
                      <td className="py-2.5 px-3 text-right">{row.precision.toFixed(4)}</td>
                      <td className="py-2.5 px-3 text-right">{row.recall.toFixed(4)}</td>
                      <td className="py-2.5 px-3 text-right font-semibold">{row.f1.toFixed(4)}</td>
                      <td className="py-2.5 px-3 text-right">
                        {row.drift_detection_delay_ticks !== null
                          ? `${row.drift_detection_delay_ticks}t`
                          : "—"}
                      </td>
                      <td className="py-2.5 pl-3 text-right">{row.labels_used}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Drift Comparison & Budget Ablation Tables */}
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            <div className="porcelain-card overflow-x-auto p-5">
              <h3 className="mb-3 text-[13px] font-semibold tracking-[-0.01em] text-[var(--ink-primary)]">
                Drift Detector Comparison (ADWIN vs KSWIN)
              </h3>
              <table className="w-full text-left font-mono text-xs tabular-nums">
                <thead className="border-b border-[var(--border-input)] text-[10px] uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                  <tr>
                    <th className="py-2.5 pr-3">Scenario</th>
                    <th className="py-2.5 px-3">Detector</th>
                    <th className="py-2.5 px-3 text-right">Delay</th>
                    <th className="py-2.5 px-3 text-right">Pre-Drift FA</th>
                    <th className="py-2.5 pl-3 text-right">Post-Drift FPR</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-subtle)] text-[var(--ink-primary)]">
                  {summary.drift_comparison.map((row) => (
                    <tr
                      key={`${row.scenario}-${row.detector}`}
                      className="transition-colors hover:bg-[var(--bg-surface-hover)]"
                    >
                      <td className="py-2.5 pr-3">{row.scenario}</td>
                      <td className="py-2.5 px-3 uppercase text-[var(--accent-indigo)]">
                        {row.detector}
                      </td>
                      <td className="py-2.5 px-3 text-right">
                        {row.drift_detection_delay_ticks !== null
                          ? `${row.drift_detection_delay_ticks}t`
                          : "—"}
                      </td>
                      <td className="py-2.5 px-3 text-right">
                        {row.false_drift_alarms_pre_injection}
                      </td>
                      <td className="py-2.5 pl-3 text-right">{row.post_drift_fpr.toFixed(4)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="porcelain-card overflow-x-auto p-5">
              <h3 className="mb-3 text-[13px] font-semibold tracking-[-0.01em] text-[var(--ink-primary)]">
                Label Budget Ablation Details
              </h3>
              <table className="w-full text-left font-mono text-xs tabular-nums">
                <thead className="border-b border-[var(--border-input)] text-[10px] uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                  <tr>
                    <th className="py-2.5 pr-3">Budget</th>
                    <th className="py-2.5 px-3">Strategy</th>
                    <th className="py-2.5 px-3 text-right">Labels</th>
                    <th className="py-2.5 px-3 text-right">PR-AUC</th>
                    <th className="py-2.5 pl-3 text-right">F1</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-subtle)] text-[var(--ink-primary)]">
                  {summary.budget_ablation.map((row) => (
                    <tr
                      key={`${row.budget_pct}-${row.strategy}`}
                      className="transition-colors hover:bg-[var(--bg-surface-hover)]"
                    >
                      <td className="py-2.5 pr-3">{row.budget_pct.toFixed(1)}%</td>
                      <td className="py-2.5 px-3">{row.strategy}</td>
                      <td className="py-2.5 px-3 text-right">{row.labels_used}</td>
                      <td className="py-2.5 px-3 text-right">{row.pr_auc.toFixed(4)}</td>
                      <td className="py-2.5 pl-3 text-right font-semibold">{row.f1.toFixed(4)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Matched 1% Active-Learning & TTL Shortcut Ablation (3-Seed Mean ± Std) */}
          {summary.matched_ablation && summary.matched_ablation.length > 0 && (
            <div className="porcelain-card overflow-x-auto p-5">
              <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h3 className="text-[13px] font-semibold tracking-[-0.01em] text-[var(--ink-primary)]">
                    Matched 1% Active-Learning &amp; TTL Shortcut Ablation (3-Seed Mean ± Std)
                  </h3>
                  <p className="mt-0.5 text-[11px] text-[var(--ink-muted)]">
                    Fair apples-to-apples comparison giving IsolationForest the exact same 1%
                    uncertainty ActiveLearner and testing reliance on TTL features (sttl, dttl,
                    ct_state_ttl)
                  </p>
                </div>
                <span className="rounded-full border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-2.5 py-0.5 font-mono text-[10px] text-[var(--ink-secondary)]">
                  seeds: 42, 43, 44
                </span>
              </div>
              <table className="w-full text-left font-mono text-xs tabular-nums">
                <thead className="border-b border-[var(--border-input)] text-[10px] uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                  <tr>
                    <th className="py-2.5 pr-3">Model</th>
                    <th className="py-2.5 px-3 text-right">PR-AUC (mean ± std)</th>
                    <th className="py-2.5 px-3 text-right">F1 (mean ± std)</th>
                    <th className="py-2.5 px-3 text-right">Overall FPR</th>
                    <th className="py-2.5 pl-3 text-right">Post-Drift FPR</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-subtle)] text-[var(--ink-primary)]">
                  {summary.matched_ablation.map((row) => (
                    <tr
                      key={row.model}
                      className={
                        row.model === "hybrid_active_1pct"
                          ? "bg-[var(--accent-indigo-soft)] text-[var(--ink-primary)]"
                          : "hover:bg-[var(--bg-surface-hover)]"
                      }
                    >
                      <td className="py-2.5 pr-3 font-medium">{row.model}</td>
                      <td className="py-2.5 px-3 text-right">
                        {row.pr_auc_mean.toFixed(4)} ± {row.pr_auc_std.toFixed(4)}
                      </td>
                      <td className="py-2.5 px-3 text-right font-semibold">
                        {row.f1_mean.toFixed(4)} ± {row.f1_std.toFixed(4)}
                      </td>
                      <td className="py-2.5 px-3 text-right">
                        {row.overall_fpr_mean.toFixed(4)} ± {row.overall_fpr_std.toFixed(4)}
                      </td>
                      <td className="py-2.5 pl-3 text-right">
                        {row.post_drift_fpr_mean.toFixed(4)} ± {row.post_drift_fpr_std.toFixed(4)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* 3-Column Honest Diagnostics Strip */}
          {(summary.twin_warmup_r2 ||
            (summary.adaptation_ablation && summary.adaptation_ablation.length > 0) ||
            (summary.no_injection_control && summary.no_injection_control.length > 0)) && (
            <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
              {/* 1. Behavioral Twin Warmup R² */}
              {summary.twin_warmup_r2 && (
                <div className="porcelain-card p-5">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-[12px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-secondary)]">
                      Behavioral Twin Warmup R²
                    </h3>
                    <span className="font-mono text-sm font-semibold tabular-nums text-[var(--accent-indigo)]">
                      mean {summary.twin_warmup_r2.mean_r2.toFixed(4)}
                    </span>
                  </div>
                  <div className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1.5 font-mono text-[11px] tabular-nums">
                    {Object.entries(summary.twin_warmup_r2.per_target).map(([feat, val]) => (
                      <div
                        key={feat}
                        className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-1"
                      >
                        <span className="text-[var(--ink-secondary)]">{feat}</span>
                        <span className="font-medium text-[var(--ink-primary)]">
                          {val.toFixed(3)}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* 2. Drift Adaptation (On vs. Off) */}
              {summary.adaptation_ablation && summary.adaptation_ablation.length > 0 && (
                <div className="porcelain-card p-5">
                  <h3 className="text-[12px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-secondary)]">
                    Drift Adaptation (On vs. Off)
                  </h3>
                  <p className="mt-0.5 text-[11px] text-[var(--ink-muted)]">
                    0 labels · load_surge · late window = t+20..t+100
                  </p>
                  <div className="mt-3 space-y-2 font-mono text-[11px] tabular-nums">
                    {summary.adaptation_ablation.map((row) => (
                      <div
                        key={row.mode}
                        className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-2.5"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-semibold text-[var(--ink-primary)]">
                            {row.enable_adaptation ? "Adaptation ON" : "Adaptation OFF"}
                          </span>
                          <span className="text-[var(--accent-brass-ink)]">
                            late FPR {(row.late_window_fpr * 100).toFixed(2)}%
                          </span>
                        </div>
                        <p className="mt-1 text-[10px] text-[var(--ink-muted)]">
                          PR-AUC {row.pr_auc.toFixed(4)} · overall FPR{" "}
                          {(row.overall_fpr * 100).toFixed(2)}% · post-drift{" "}
                          {(row.post_drift_fpr * 100).toFixed(2)}%
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* 3. No-Injection Control */}
              {summary.no_injection_control && summary.no_injection_control.length > 0 && (
                <div className="porcelain-card p-5">
                  <h3 className="text-[12px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-secondary)]">
                    No-Injection Control
                  </h3>
                  <p className="mt-0.5 text-[11px] text-[var(--ink-muted)]">
                    Unperturbed stream alarms (0 labels, seed 42)
                  </p>
                  <div className="mt-3 space-y-2 font-mono text-[11px] tabular-nums">
                    {summary.no_injection_control.map((row) => (
                      <div
                        key={row.detector}
                        className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-2.5"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-semibold uppercase text-[var(--accent-indigo)]">
                            {row.detector}
                          </span>
                          <span className="text-[var(--ink-primary)]">
                            {row.alarms_at_or_after_drift_tick} alarms ≥ drift tick
                          </span>
                        </div>
                        <p className="mt-1 text-[10px] text-[var(--ink-muted)]">
                          ticks:{" "}
                          {row.control_alarm_ticks.length > 0
                            ? row.control_alarm_ticks.join(", ")
                            : "none"}{" "}
                          · FPR {(row.overall_fpr * 100).toFixed(2)}%
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </>
      ) : null}
    </div>
  );
}
