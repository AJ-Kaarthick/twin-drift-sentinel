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
  const progressPct =
    totalTicks > 0 ? Math.min(100, Math.round((currentTick / totalTicks) * 100)) : 0;

  return (
    <div className="space-y-4">
      {/* Unified Telemetry Strip */}
      <div className="porcelain-card grid grid-cols-2 divide-y divide-[var(--border-subtle)] overflow-hidden md:grid-cols-5 md:divide-x md:divide-y-0">
        <div className="px-5 py-3.5">
          <p className="text-[10px] font-semibold uppercase tracking-[0.08em] text-[var(--ink-muted)]">
            Stream Progress
          </p>
          <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-[var(--ink-primary)]">
            {currentTick}
            <span className="text-xs font-normal text-[var(--ink-muted)]"> / {totalTicks}</span>
          </p>
          <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-[var(--bg-recessed)]">
            <div
              className="h-full rounded-full bg-[var(--accent-indigo)] transition-all duration-200"
              style={{ width: `${progressPct}%` }}
            />
          </div>
        </div>

        <div className="px-5 py-3.5">
          <p className="text-[10px] font-semibold uppercase tracking-[0.08em] text-[var(--ink-muted)]">
            Detector &amp; Latency
          </p>
          <p className="mt-1 font-mono text-lg font-semibold uppercase text-[var(--accent-indigo)]">
            {detector}
          </p>
          <p className="mt-0.5 font-mono text-[11px] tabular-nums text-[var(--ink-secondary)]">
            {latestMetrics ? `${latestMetrics.latency_ms.toFixed(1)} ms / tick` : "awaiting tick"}
          </p>
        </div>

        <div className="px-5 py-3.5">
          <p className="text-[10px] font-semibold uppercase tracking-[0.08em] text-[var(--ink-muted)]">
            Rolling FPR
          </p>
          <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-[var(--ink-primary)]">
            {latestMetrics ? `${(latestMetrics.rolling_fpr * 100).toFixed(2)}%` : "0.00%"}
          </p>
          <p className="mt-0.5 font-mono text-[11px] tabular-nums text-[var(--ink-muted)]">
            anomaly rate{" "}
            {latestMetrics ? `${(latestMetrics.anomaly_rate * 100).toFixed(1)}%` : "0.0%"}
          </p>
        </div>

        <div className="px-5 py-3.5">
          <p className="text-[10px] font-semibold uppercase tracking-[0.08em] text-[var(--ink-muted)]">
            Anomalies Flagged
          </p>
          <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-[var(--accent-rose)]">
            {latestMetrics ? latestMetrics.total_alerts : 0}
          </p>
          <p className="mt-0.5 font-mono text-[11px] tabular-nums text-[var(--ink-muted)]">
            +{latestMetrics ? latestMetrics.alert_count : 0} last tick
          </p>
        </div>

        <div className="col-span-2 px-5 py-3.5 md:col-span-1">
          <div className="flex items-center justify-between gap-2">
            <p className="text-[10px] font-semibold uppercase tracking-[0.08em] text-[var(--ink-muted)]">
              1% Label Budget
            </p>
            <span
              className={`rounded-full border px-2 py-0.2 font-mono text-[9px] font-semibold uppercase ${
                rfActive
                  ? "border-[var(--accent-sage-border)] bg-[var(--accent-sage-soft)] text-[var(--accent-sage)]"
                  : "border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--ink-muted)]"
              }`}
            >
              {rfActive ? `RF v${rfVersion}` : "RF Cold"}
            </span>
          </div>
          <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-[var(--ink-primary)]">
            {budgetUsedPct.toFixed(0)}%
          </p>
          <p className="mt-0.5 font-mono text-[11px] tabular-nums text-[var(--ink-muted)]">
            {labeledCount} verified labels
          </p>
        </div>
      </div>

      {/* Primary Row: Residual Stream (8) + Drift Status Gauge (4) */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <div className="xl:col-span-8">
          <DriftStreamChart ticks={recentTicks} driftEvents={driftEvents} />
        </div>
        <div className="xl:col-span-4">
          <DriftStatusGauge
            detector={detector}
            lastTick={lastTick}
            driftEvents={driftEvents}
          />
        </div>
      </div>

      {/* Secondary Row: SOM Topology (6) + Live Telemetry Ledger (6) */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <div className="xl:col-span-6">
          <SomTopologyHeatmap
            uMatrix={uMatrix}
            bmuHitGrid={bmuHitGrid}
            bmuAnomalyGrid={bmuAnomalyGrid}
          />
        </div>

        <div className="porcelain-card flex flex-col p-5 xl:col-span-6">
          <div className="mb-3 flex items-center justify-between gap-2">
            <div>
              <h2 className="text-[13px] font-semibold tracking-[-0.01em] text-[var(--ink-primary)]">
                Live Telemetry &amp; Drift Ledger
              </h2>
              <p className="mt-0.5 text-[11px] text-[var(--ink-muted)]">
                Real-time stream events, drift detections, and model retrains
              </p>
            </div>
            <span className="rounded-full border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-2.5 py-0.5 font-mono text-[10px] tabular-nums text-[var(--ink-secondary)]">
              {feedEvents.length} events
            </span>
          </div>

          {feedEvents.length === 0 ? (
            <div className="flex flex-1 items-center justify-center rounded-xl border border-dashed border-[var(--border-input)] bg-[var(--bg-subtle)] px-4 py-12 text-center text-xs text-[var(--ink-muted)]">
              Stream events will populate here once replay begins.
            </div>
          ) : (
            <div className="max-h-[300px] divide-y divide-[var(--border-subtle)] overflow-y-auto pr-1">
              {feedEvents.map((ev) => {
                const tagClass =
                  ev.kind === "drift"
                    ? "border-[var(--accent-rose-border)] bg-[var(--accent-rose-soft)] text-[var(--accent-rose)]"
                    : ev.kind === "model"
                      ? "border-[var(--accent-indigo-border)] bg-[var(--accent-indigo-soft)] text-[var(--accent-indigo)]"
                      : "border-[var(--accent-brass-border)] bg-[var(--accent-brass-soft)] text-[var(--accent-brass-ink)]";
                const tagLabel =
                  ev.kind === "drift" ? "DRIFT" : ev.kind === "model" ? "MODEL" : "ANOMALY";
                return (
                  <div key={ev.id} className="flex items-start gap-3 py-3 text-xs">
                    <span
                      className={`mt-0.5 shrink-0 rounded-full border px-2 py-0.5 font-mono text-[9px] font-semibold tracking-[0.06em] ${tagClass}`}
                    >
                      {tagLabel}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-[var(--ink-primary)]">{ev.title}</span>
                        <span className="shrink-0 font-mono text-[10px] tabular-nums text-[var(--ink-muted)]">
                          tick {ev.tick}
                        </span>
                      </div>
                      <p className="mt-0.5 truncate font-mono text-[11px] text-[var(--ink-secondary)]">
                        {ev.detail}
                      </p>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
