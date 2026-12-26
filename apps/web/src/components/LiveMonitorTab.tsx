import { AlertTriangle, CheckCircle2, Info, ShieldAlert } from "lucide-react";

import { useSentinelStore } from "../store/useSentinelStore";
import { DriftStatusGauge } from "./DriftStatusGauge";
import { DriftStreamChart } from "./DriftStreamChart";
import { SomTopologyHeatmap } from "./SomTopologyHeatmap";

export function LiveMonitorTab() {
  const currentTick = useSentinelStore((s) => s.currentTick);
  const totalTicks = useSentinelStore((s) => s.totalTicks);
  const detector = useSentinelStore((s) => s.detector);
  const latestMetrics = useSentinelStore((s) => s.latestMetrics);
  const recentTicks = useSentinelStore((s) => s.recentTicks);
  const driftEvents = useSentinelStore((s) => s.driftEvents);
  const feedEvents = useSentinelStore((s) => s.feedEvents);
  const uMatrix = useSentinelStore((s) => s.uMatrix);
  const bmuHitGrid = useSentinelStore((s) => s.bmuHitGrid);
  const bmuAnomalyGrid = useSentinelStore((s) => s.bmuAnomalyGrid);
  const budgetUsedPct = useSentinelStore((s) => s.budgetUsedPct);
  const labeledCount = useSentinelStore((s) => s.labeledCount);
  const rfVersion = useSentinelStore((s) => s.rfVersion);
  const rfActive = useSentinelStore((s) => s.rfActive);

  const lastTick = recentTicks[recentTicks.length - 1];
  const isDrifting =
    lastTick?.drift_state === "drifting" || lastTick?.drift_detected === true;
  const isWarning = lastTick?.drift_state === "warning";
  const progressPct =
    totalTicks > 0 ? Math.min(100, Math.round((currentTick / totalTicks) * 100)) : 0;

  return (
    <div className="space-y-4">
      {/* KPI Strip */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <p className="text-[11px] uppercase tracking-wider text-slate-400">Progress</p>
          <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-slate-100">
            {currentTick}
            <span className="text-xs font-normal text-slate-500"> / {totalTicks}</span>
          </p>
          <div className="mt-1.5 h-1 w-full overflow-hidden rounded-full bg-slate-800">
            <div
              className="h-full bg-cyan-400 transition-all duration-150"
              style={{ width: `${progressPct}%` }}
            />
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <p className="text-[11px] uppercase tracking-wider text-slate-400">Detector</p>
          <p className="mt-1 font-mono text-lg font-semibold uppercase text-cyan-300">
            {detector}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500 font-mono">
            {latestMetrics ? `${latestMetrics.latency_ms.toFixed(1)} ms/tick` : "waiting"}
          </p>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <p className="text-[11px] uppercase tracking-wider text-slate-400">Drift Status</p>
          <div className="mt-1.5 flex items-center gap-1.5">
            {isDrifting ? (
              <span className="inline-flex items-center gap-1 rounded-full border border-rose-500/40 bg-rose-500/15 px-2 py-0.5 text-xs font-medium text-rose-300">
                <AlertTriangle className="h-3.5 w-3.5" />
                Drift Detected
              </span>
            ) : isWarning ? (
              <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-xs font-medium text-amber-300">
                <AlertTriangle className="h-3.5 w-3.5" />
                Warning
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 text-xs font-medium text-emerald-300">
                <CheckCircle2 className="h-3.5 w-3.5" />
                Nominal
              </span>
            )}
          </div>
          <p className="mt-1 text-[11px] text-slate-500 font-mono">
            {driftEvents.length} events logged
          </p>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <p className="text-[11px] uppercase tracking-wider text-slate-400">Rolling FPR</p>
          <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-slate-100">
            {latestMetrics ? `${(latestMetrics.rolling_fpr * 100).toFixed(2)}%` : "0.00%"}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500 font-mono">
            anomaly rate{" "}
            {latestMetrics ? `${(latestMetrics.anomaly_rate * 100).toFixed(1)}%` : "0.0%"}
          </p>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <p className="text-[11px] uppercase tracking-wider text-slate-400">Anomalies Flagged</p>
          <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-amber-300">
            {latestMetrics ? latestMetrics.total_alerts : 0}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500 font-mono">
            +{latestMetrics ? latestMetrics.alert_count : 0} last tick
          </p>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <p className="text-[11px] uppercase tracking-wider text-slate-400">1% Label Budget</p>
          <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-slate-100">
            {budgetUsedPct.toFixed(0)}%
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500 font-mono">
            {labeledCount} labels · RF {rfActive ? `v${rfVersion}` : "cold"}
          </p>
        </div>
      </div>

      {/* Main Charts Row */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <div className="xl:col-span-7">
          <DriftStreamChart ticks={recentTicks} driftEvents={driftEvents} />
        </div>
        <div className="xl:col-span-5">
          <SomTopologyHeatmap
            uMatrix={uMatrix}
            bmuHitGrid={bmuHitGrid}
            bmuAnomalyGrid={bmuAnomalyGrid}
          />
        </div>
      </div>

      {/* Drift Status Gauge & Live Event Feed */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <div className="xl:col-span-4">
          <DriftStatusGauge
            detector={detector}
            lastTick={lastTick}
            driftEvents={driftEvents}
          />
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 xl:col-span-8">
          <div className="mb-2 flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
              Live Event & Alert Feed
            </h2>
            <span className="font-mono text-[11px] text-slate-500">
              {feedEvents.length} recent events
            </span>
          </div>
          {feedEvents.length === 0 ? (
            <p className="py-10 text-center text-xs text-slate-500">
              Press <span className="font-medium text-slate-300">Start</span> to stream UNSW-NB15
              batches and inspect live drift triggers and flagged flows.
            </p>
          ) : (
            <div className="max-h-56 divide-y divide-slate-800/80 overflow-y-auto pr-1">
              {feedEvents.map((ev) => (
                <div key={ev.id} className="flex items-start gap-3 py-2 text-xs">
                  <div className="mt-0.5 shrink-0">
                    {ev.kind === "drift" ? (
                      <AlertTriangle className="h-3.5 w-3.5 text-rose-400" />
                    ) : ev.kind === "model" ? (
                      <Info className="h-3.5 w-3.5 text-cyan-400" />
                    ) : (
                      <ShieldAlert
                        className={`h-3.5 w-3.5 ${
                          ev.severity === "critical" ? "text-rose-400" : "text-amber-400"
                        }`}
                      />
                    )}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-slate-200">{ev.title}</span>
                      <span className="shrink-0 font-mono text-[10px] tabular-nums text-slate-500">
                        tick {ev.tick}
                      </span>
                    </div>
                    <p className="truncate font-mono text-[11px] text-slate-400">{ev.detail}</p>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
