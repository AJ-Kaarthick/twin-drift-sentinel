import { useState } from "react";
import {
  Activity,
  BarChart3,
  ClipboardList,
  Pause,
  Play,
  RotateCcw,
  Zap,
} from "lucide-react";

import { ApiError, sentinelApi } from "../lib/api";
import { useSentinelStore } from "../store/useSentinelStore";
import type { ActiveTab, DriftModeLiteral } from "../types/api";

const STATUS_BADGE: Record<string, string> = {
  idle: "border-slate-700 bg-slate-800/80 text-slate-300",
  running: "border-emerald-500/40 bg-emerald-500/10 text-emerald-300",
  paused: "border-amber-500/40 bg-amber-500/10 text-amber-300",
  completed: "border-sky-500/40 bg-sky-500/10 text-sky-300",
  reconnecting: "border-rose-500/40 bg-rose-500/10 text-rose-300",
};

const DRIFT_MODES: Array<{ value: DriftModeLiteral; label: string }> = [
  { value: "load_surge", label: "Load Surge (Benign)" },
  { value: "covariate", label: "Covariate Shift" },
  { value: "novel_attack", label: "Novel Attack Burst" },
];

export function HeaderBar() {
  const activeTab = useSentinelStore((s) => s.activeTab);
  const setActiveTab = useSentinelStore((s) => s.setActiveTab);
  const connectionStatus = useSentinelStore((s) => s.connectionStatus);
  const engineState = useSentinelStore((s) => s.engineState);
  const speedMs = useSentinelStore((s) => s.speedMs);
  const setSpeedMs = useSentinelStore((s) => s.setSpeedMs);
  const detector = useSentinelStore((s) => s.detector);
  const pendingTriageCount = useSentinelStore((s) => s.pendingTriageCount);
  const applySnapshot = useSentinelStore((s) => s.applySnapshot);
  const setLastError = useSentinelStore((s) => s.setLastError);

  const [busy, setBusy] = useState(false);
  const [driftOpen, setDriftOpen] = useState(false);
  const [driftMode, setDriftMode] = useState<DriftModeLiteral>("load_surge");
  const [magnitude, setMagnitude] = useState(2.5);
  const [durationTicks, setDurationTicks] = useState(25);
  const [driftFeedback, setDriftFeedback] = useState<string | null>(null);

  const effectiveStatus =
    connectionStatus === "reconnecting" ? "reconnecting" : engineState;

  const handleAction = async (fn: () => Promise<void>) => {
    setBusy(true);
    setLastError(null);
    try {
      await fn();
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Request failed";
      setLastError(msg);
    } finally {
      setBusy(false);
    }
  };

  const handleStart = () =>
    handleAction(async () => {
      const snap = await sentinelApi.startStream({ speed_ms: speedMs, detector });
      applySnapshot(snap);
    });

  const handlePause = () =>
    handleAction(async () => {
      const snap = await sentinelApi.pauseStream();
      applySnapshot(snap);
    });

  const handleReset = () =>
    handleAction(async () => {
      const snap = await sentinelApi.resetStream();
      applySnapshot(snap);
    });

  const handleInjectDrift = async () => {
    setBusy(true);
    setDriftFeedback(null);
    setLastError(null);
    try {
      await sentinelApi.injectDrift({
        mode: driftMode,
        magnitude: Number(magnitude),
        duration_ticks: Number(durationTicks),
      });
      setDriftFeedback(`Scheduled ${driftMode} (${magnitude}x, ${durationTicks} ticks)`);
      window.setTimeout(() => {
        setDriftOpen(false);
        setDriftFeedback(null);
      }, 900);
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Failed to inject drift";
      setLastError(msg);
    } finally {
      setBusy(false);
    }
  };

  const tabs: Array<{
    id: ActiveTab;
    label: string;
    icon: typeof Activity;
    badge?: number;
  }> = [
    { id: "monitor", label: "Live Monitor", icon: Activity },
    {
      id: "triage",
      label: "Triage Queue",
      icon: ClipboardList,
      badge: pendingTriageCount,
    },
    { id: "benchmarks", label: "Model Benchmarks", icon: BarChart3 },
  ];

  return (
    <header className="sticky top-0 z-30 border-b border-slate-800/90 bg-slate-950/95 backdrop-blur">
      <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-2.5">
        <div className="flex items-center gap-3">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-cyan-500/30 bg-cyan-500/10">
            <Activity className="h-4 w-4 text-cyan-400" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-sm font-semibold tracking-tight text-slate-100">
                Twin Drift Sentinel
              </h1>
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium uppercase tracking-wider ${STATUS_BADGE[effectiveStatus] ?? STATUS_BADGE.idle}`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    effectiveStatus === "running"
                      ? "bg-emerald-400 animate-pulse"
                      : effectiveStatus === "reconnecting"
                        ? "bg-rose-400 animate-pulse"
                        : effectiveStatus === "paused"
                          ? "bg-amber-400"
                          : effectiveStatus === "completed"
                            ? "bg-sky-400"
                            : "bg-slate-400"
                  }`}
                />
                {effectiveStatus}
              </span>
            </div>
            <p className="text-[11px] text-slate-500 font-mono">
              SSE: {connectionStatus} · DETECTOR: {detector.toUpperCase()}
            </p>
          </div>
        </div>

        {/* Stream Controls */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center rounded-lg border border-slate-800 bg-slate-900/90 p-0.5">
            {engineState === "running" ? (
              <button
                type="button"
                onClick={handlePause}
                disabled={busy}
                className="inline-flex items-center gap-1.5 rounded-md bg-amber-500/15 px-2.5 py-1 text-xs font-medium text-amber-300 hover:bg-amber-500/25 disabled:opacity-50"
              >
                <Pause className="h-3.5 w-3.5" />
                Pause
              </button>
            ) : (
              <button
                type="button"
                onClick={handleStart}
                disabled={busy || engineState === "completed"}
                className="inline-flex items-center gap-1.5 rounded-md bg-emerald-500/15 px-2.5 py-1 text-xs font-medium text-emerald-300 hover:bg-emerald-500/25 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                Start
              </button>
            )}
            <button
              type="button"
              onClick={handleReset}
              disabled={busy}
              className="ml-0.5 inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium text-slate-300 hover:bg-slate-800 disabled:opacity-50"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reset
            </button>
          </div>

          <label className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-900/90 px-2.5 py-1 text-[11px] text-slate-400">
            <span>Speed</span>
            <input
              type="range"
              min={100}
              max={3000}
              step={50}
              value={speedMs}
              onChange={(e) => setSpeedMs(Number(e.target.value))}
              className="h-1 w-20 accent-cyan-400"
              aria-label="Stream replay speed in milliseconds"
            />
            <span className="w-12 text-right font-mono tabular-nums text-slate-200">
              {speedMs}ms
            </span>
          </label>

          {/* Inject Traffic Drift Popover */}
          <div className="relative">
            <button
              type="button"
              onClick={() => setDriftOpen((o) => !o)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/35 bg-rose-500/10 px-2.5 py-1.5 text-xs font-medium text-rose-300 hover:bg-rose-500/20"
            >
              <Zap className="h-3.5 w-3.5" />
              Inject Traffic Drift
            </button>

            {driftOpen && (
              <div className="absolute right-0 mt-2 w-72 rounded-xl border border-slate-700/80 bg-slate-900 p-4 shadow-2xl">
                <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-200">
                  Synthetic Drift Injection
                </h3>
                <div className="space-y-3 text-xs">
                  <div>
                    <label className="mb-1 block text-slate-400">Mode</label>
                    <select
                      value={driftMode}
                      onChange={(e) => setDriftMode(e.target.value as DriftModeLiteral)}
                      className="w-full rounded-md border border-slate-700 bg-slate-950 px-2 py-1.5 text-slate-100 focus:border-cyan-500 focus:outline-none"
                    >
                      {DRIFT_MODES.map((m) => (
                        <option key={m.value} value={m.value}>
                          {m.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <label className="mb-1 block text-slate-400">Magnitude (x)</label>
                      <input
                        type="number"
                        min={0.5}
                        max={10}
                        step={0.5}
                        value={magnitude}
                        onChange={(e) => setMagnitude(Number(e.target.value))}
                        className="w-full rounded-md border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono tabular-nums text-slate-100 focus:border-cyan-500 focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-slate-400">Duration (ticks)</label>
                      <input
                        type="number"
                        min={1}
                        max={200}
                        step={5}
                        value={durationTicks}
                        onChange={(e) => setDurationTicks(Number(e.target.value))}
                        className="w-full rounded-md border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono tabular-nums text-slate-100 focus:border-cyan-500 focus:outline-none"
                      />
                    </div>
                  </div>
                  {driftFeedback && (
                    <p className="rounded bg-emerald-500/10 px-2 py-1 text-[11px] text-emerald-300">
                      {driftFeedback}
                    </p>
                  )}
                  <div className="flex justify-end gap-2 pt-1">
                    <button
                      type="button"
                      onClick={() => setDriftOpen(false)}
                      className="rounded-md px-2.5 py-1 text-slate-400 hover:text-slate-200"
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      onClick={handleInjectDrift}
                      disabled={busy}
                      className="rounded-md bg-rose-500/80 px-3 py-1 font-medium text-white hover:bg-rose-500 disabled:opacity-50"
                    >
                      Trigger Drift
                    </button>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Navigation Tabs */}
      <div className="mx-auto flex max-w-[1440px] items-center gap-1 border-t border-slate-900 px-4">
        {tabs.map((tab) => {
          const Icon = tab.icon;
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`relative inline-flex items-center gap-2 border-b-2 px-3 py-2 text-xs font-medium transition-colors ${
                active
                  ? "border-cyan-400 text-cyan-300"
                  : "border-transparent text-slate-400 hover:text-slate-200"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {tab.label}
              {typeof tab.badge === "number" && tab.badge > 0 && (
                <span className="rounded-full bg-amber-500/20 px-1.5 py-0.2 font-mono text-[10px] tabular-nums text-amber-300 border border-amber-500/40">
                  {tab.badge}
                </span>
              )}
            </button>
          );
        })}
      </div>
    </header>
  );
}
