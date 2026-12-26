import { useCallback, useEffect, useRef, useState } from "react";
import type { ECharts } from "echarts/core";
import { AlertCircle, PlayCircle, Trophy } from "lucide-react";

import { ApiError, sentinelApi } from "../lib/api";
import { echarts } from "../lib/echarts";
import type {
  BenchmarkRunStatusResponse,
  BenchmarkSummaryResponse,
} from "../types/api";

function ModelComparisonChart({ summary }: { summary: BenchmarkSummaryResponse }) {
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
    const models = summary.model_comparison.map((m) => m.model);
    chart.setOption({
      animation: false,
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        backgroundColor: "#0f172a",
        borderColor: "#334155",
        textStyle: { color: "#e2e8f0", fontSize: 11, fontFamily: "monospace" },
      },
      legend: {
        top: 2,
        textStyle: { color: "#94a3b8", fontSize: 11 },
      },
      grid: { left: 42, right: 16, top: 34, bottom: 32 },
      xAxis: {
        type: "category",
        data: models,
        axisLabel: { color: "#94a3b8", fontSize: 10, fontFamily: "monospace" },
        axisLine: { lineStyle: { color: "#334155" } },
      },
      yAxis: {
        type: "value",
        min: 0,
        max: 1,
        axisLabel: { color: "#64748b", fontSize: 10, fontFamily: "monospace" },
        splitLine: { lineStyle: { color: "#1e293b" } },
      },
      series: [
        {
          name: "PR-AUC",
          type: "bar",
          data: summary.model_comparison.map((m) => m.pr_auc),
          itemStyle: { color: "#22d3ee" },
        },
        {
          name: "F1 Score",
          type: "bar",
          data: summary.model_comparison.map((m) => m.f1),
          itemStyle: { color: "#34d399" },
        },
        {
          name: "Post-Drift FPR",
          type: "bar",
          data: summary.model_comparison.map((m) => m.post_drift_fpr),
          itemStyle: { color: "#f43f5e" },
        },
        {
          name: "Overall FPR",
          type: "bar",
          data: summary.model_comparison.map((m) => m.overall_fpr),
          itemStyle: { color: "#f59e0b" },
        },
      ],
    });
  }, [summary]);

  return <div ref={ref} className="h-[270px] w-full" />;
}

function BudgetAblationChart({ summary }: { summary: BenchmarkSummaryResponse }) {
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
        backgroundColor: "#0f172a",
        borderColor: "#334155",
        textStyle: { color: "#e2e8f0", fontSize: 11, fontFamily: "monospace" },
      },
      legend: { top: 2, textStyle: { color: "#94a3b8", fontSize: 11 } },
      grid: { left: 42, right: 16, top: 34, bottom: 32 },
      xAxis: {
        type: "category",
        data: budgets,
        axisLabel: { color: "#94a3b8", fontSize: 10, fontFamily: "monospace" },
        axisLine: { lineStyle: { color: "#334155" } },
      },
      yAxis: {
        type: "value",
        min: 0.6,
        max: 1.0,
        axisLabel: { color: "#64748b", fontSize: 10, fontFamily: "monospace" },
        splitLine: { lineStyle: { color: "#1e293b" } },
      },
      series: [
        {
          name: "Uncertainty F1",
          type: "line",
          data: unc.map((r) => r.f1),
          lineStyle: { color: "#22d3ee", width: 2 },
          itemStyle: { color: "#22d3ee" },
        },
        {
          name: "Random F1",
          type: "line",
          data: rnd.map((r) => r.f1),
          lineStyle: { color: "#94a3b8", width: 2, type: "dashed" },
          itemStyle: { color: "#94a3b8" },
        },
      ],
    });
  }, [summary]);

  return <div ref={ref} className="h-[270px] w-full" />;
}

function FprTrajectoryChart({ summary }: { summary: BenchmarkSummaryResponse }) {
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
    const pts = summary.fpr_trajectory;
    const ticks = pts.map((p) => String(p.tick ?? 0));
    const driftTick = summary.dataset_profile.drift_injection_tick;
    // Pick nearest sampled tick label so category markLine renders reliably.
    const driftLabel =
      pts.length > 0
        ? String(
            pts.reduce((best, cur) =>
              Math.abs((cur.tick ?? 0) - driftTick) < Math.abs((best.tick ?? 0) - driftTick)
                ? cur
                : best,
            ).tick ?? driftTick,
          )
        : String(driftTick);

    chart.setOption({
      animation: false,
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        backgroundColor: "#0f172a",
        borderColor: "#334155",
        textStyle: { color: "#e2e8f0", fontSize: 11, fontFamily: "monospace" },
      },
      legend: { top: 0, left: "center", textStyle: { color: "#94a3b8", fontSize: 11 } },
      grid: { left: 48, right: 24, top: 44, bottom: 32 },
      xAxis: {
        type: "category",
        data: ticks,
        boundaryGap: false,
        axisLabel: { color: "#64748b", fontSize: 10, fontFamily: "monospace" },
        axisLine: { lineStyle: { color: "#334155" } },
      },
      yAxis: {
        type: "value",
        name: "FPR",
        min: 0,
        nameGap: 12,
        nameTextStyle: { color: "#64748b", fontSize: 10 },
        axisLabel: { color: "#64748b", fontSize: 10, fontFamily: "monospace" },
        splitLine: { lineStyle: { color: "#1e293b" } },
      },
      series: [
        {
          name: "isolation_forest",
          type: "line",
          showSymbol: false,
          data: pts.map((p) => p.isolation_forest ?? 0),
          lineStyle: { color: "#f59e0b", width: 1.8 },
          markLine: {
            symbol: ["none", "none"],
            silent: true,
            data: [
              {
                xAxis: driftLabel,
                lineStyle: { color: "#f43f5e", type: "dashed", width: 1.5 },
                label: {
                  show: true,
                  formatter: `Drift t${driftTick}`,
                  color: "#fda4af",
                  fontSize: 10,
                  backgroundColor: "#4c0519",
                  padding: [2, 5],
                  borderRadius: 2,
                },
              },
            ],
          },
        },
        {
          name: "static_dbscan",
          type: "line",
          showSymbol: false,
          data: pts.map((p) => p.static_dbscan ?? 0),
          lineStyle: { color: "#a78bfa", width: 1.8, type: "dotted" },
        },
        {
          name: "hybrid_active_1pct",
          type: "line",
          showSymbol: false,
          data: pts.map((p) => p.hybrid_active_1pct ?? 0),
          lineStyle: { color: "#22d3ee", width: 2.2 },
          areaStyle: { color: "rgba(34, 211, 238, 0.08)" },
        },
      ],
    });
  }, [summary]);

  return <div ref={ref} className="h-[260px] w-full" />;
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

  const bestF1 = summary
    ? Math.max(...summary.model_comparison.map((m) => m.f1))
    : 0;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">
            Offline Benchmark & Ablation Suite
          </h2>
          {summary && (
            <p className="mt-0.5 font-mono text-[11px] text-slate-400">
              run_id={summary.run_id} · {summary.dataset_profile.dataset_rows.toLocaleString()} rows
              (warmup {summary.dataset_profile.warmup_rows.toLocaleString()}, drift tick{" "}
              {summary.dataset_profile.drift_injection_tick})
            </p>
          )}
        </div>
        <div className="flex items-center gap-2">
          {status && (
            <span className="rounded-full border border-slate-700 bg-slate-950 px-2.5 py-1 font-mono text-[11px] uppercase text-slate-300">
              status: {status.status}
            </span>
          )}
          <button
            type="button"
            onClick={() => void handleRerun()}
            disabled={status?.status === "running"}
            className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500/20 border border-cyan-500/40 px-3 py-1.5 text-xs font-medium text-cyan-200 hover:bg-cyan-500/30 disabled:opacity-50"
          >
            <PlayCircle className="h-3.5 w-3.5" />
            {status?.status === "running" ? "Running…" : "Re-run Benchmarks"}
          </button>
        </div>
      </div>

      {notice && (
        <div className="rounded-lg border border-cyan-500/30 bg-cyan-950/30 px-3 py-2 text-xs text-cyan-200">
          {notice}
        </div>
      )}

      {error && (
        <div className="flex items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-950/40 px-3 py-2 text-xs text-rose-200">
          <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {loading && !summary ? (
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-8 text-center text-xs text-slate-500">
          Loading benchmark summary…
        </div>
      ) : summary ? (
        <>
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 xl:col-span-7">
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-200">
                Core Model Comparison (load_surge Drift)
              </h3>
              <ModelComparisonChart summary={summary} />
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 xl:col-span-5">
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-200">
                Label Budget Ablation (Uncertainty vs Random F1)
              </h3>
              <BudgetAblationChart summary={summary} />
            </div>
          </div>

          {/* Rolling FPR Trajectory Chart */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <div className="mb-2 flex items-center justify-between">
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
                  Rolling False Positive Rate (FPR) Trajectory
                </h3>
                <p className="text-[11px] text-slate-500">
                  Post-drift spike and recovery comparison across static baselines and 1% active
                  hybrid (load_surge at tick {summary.dataset_profile.drift_injection_tick})
                </p>
              </div>
              <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[10px] tabular-nums text-slate-400">
                {summary.fpr_trajectory.length} samples
              </span>
            </div>
            <FprTrajectoryChart summary={summary} />
          </div>

          {/* Full Model Metrics Table */}
          <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-200">
              Full Evaluation Metrics
            </h3>
            <table className="w-full text-left font-mono text-xs tabular-nums">
              <thead className="border-b border-slate-800 text-[11px] uppercase text-slate-400">
                <tr>
                  <th className="py-2 pr-3">Model</th>
                  <th className="py-2 px-3 text-right">PR-AUC</th>
                  <th className="py-2 px-3 text-right">Overall FPR</th>
                  <th className="py-2 px-3 text-right">Post-Drift FPR</th>
                  <th className="py-2 px-3 text-right">Precision</th>
                  <th className="py-2 px-3 text-right">Recall</th>
                  <th className="py-2 px-3 text-right">F1</th>
                  <th className="py-2 px-3 text-right">Drift Delay</th>
                  <th className="py-2 pl-3 text-right">Labels</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {summary.model_comparison.map((row) => {
                  const isWinner = row.f1 === bestF1;
                  return (
                    <tr
                      key={row.model}
                      className={
                        isWinner
                          ? "bg-emerald-500/10 text-emerald-100"
                          : "text-slate-300 hover:bg-slate-800/40"
                      }
                    >
                      <td className="py-2 pr-3 font-medium">
                        <span className="inline-flex items-center gap-1.5">
                          {isWinner && <Trophy className="h-3.5 w-3.5 text-emerald-400" />}
                          {row.model}
                        </span>
                      </td>
                      <td className="py-2 px-3 text-right">{row.pr_auc.toFixed(4)}</td>
                      <td className="py-2 px-3 text-right">{row.overall_fpr.toFixed(4)}</td>
                      <td className="py-2 px-3 text-right">{row.post_drift_fpr.toFixed(4)}</td>
                      <td className="py-2 px-3 text-right">{row.precision.toFixed(4)}</td>
                      <td className="py-2 px-3 text-right">{row.recall.toFixed(4)}</td>
                      <td className="py-2 px-3 text-right font-semibold">{row.f1.toFixed(4)}</td>
                      <td className="py-2 px-3 text-right">
                        {row.drift_detection_delay_ticks !== null
                          ? `${row.drift_detection_delay_ticks}t`
                          : "—"}
                      </td>
                      <td className="py-2 pl-3 text-right">{row.labels_used}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Drift Comparison & Budget Ablation Tables */}
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-200">
                Drift Detector Comparison (ADWIN vs KSWIN)
              </h3>
              <table className="w-full text-left font-mono text-xs tabular-nums">
                <thead className="border-b border-slate-800 text-[11px] uppercase text-slate-400">
                  <tr>
                    <th className="py-2 pr-3">Scenario</th>
                    <th className="py-2 px-3">Detector</th>
                    <th className="py-2 px-3 text-right">Delay</th>
                    <th className="py-2 px-3 text-right">Pre-Drift FA</th>
                    <th className="py-2 pl-3 text-right">Post-Drift FPR</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70 text-slate-300">
                  {summary.drift_comparison.map((row) => (
                    <tr key={`${row.scenario}-${row.detector}`}>
                      <td className="py-2 pr-3">{row.scenario}</td>
                      <td className="py-2 px-3 uppercase">{row.detector}</td>
                      <td className="py-2 px-3 text-right">
                        {row.drift_detection_delay_ticks !== null
                          ? `${row.drift_detection_delay_ticks}t`
                          : "—"}
                      </td>
                      <td className="py-2 px-3 text-right">
                        {row.false_drift_alarms_pre_injection}
                      </td>
                      <td className="py-2 pl-3 text-right">{row.post_drift_fpr.toFixed(4)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-200">
                Label Budget Ablation Details
              </h3>
              <table className="w-full text-left font-mono text-xs tabular-nums">
                <thead className="border-b border-slate-800 text-[11px] uppercase text-slate-400">
                  <tr>
                    <th className="py-2 pr-3">Budget</th>
                    <th className="py-2 px-3">Strategy</th>
                    <th className="py-2 px-3 text-right">Labels</th>
                    <th className="py-2 px-3 text-right">PR-AUC</th>
                    <th className="py-2 pl-3 text-right">F1</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70 text-slate-300">
                  {summary.budget_ablation.map((row) => (
                    <tr key={`${row.budget_pct}-${row.strategy}`}>
                      <td className="py-2 pr-3">{row.budget_pct.toFixed(1)}%</td>
                      <td className="py-2 px-3">{row.strategy}</td>
                      <td className="py-2 px-3 text-right">{row.labels_used}</td>
                      <td className="py-2 px-3 text-right">{row.pr_auc.toFixed(4)}</td>
                      <td className="py-2 pl-3 text-right font-semibold">{row.f1.toFixed(4)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}
