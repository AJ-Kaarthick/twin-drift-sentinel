import { useState } from "react";
import { Moon, Pause, Play, RotateCcw, Sun, Zap } from "lucide-react";

import { useTheme } from "../hooks/useTheme";
import { ApiError, sentinelApi } from "../lib/api";
import { useSentinelStore } from "../store/useSentinelStore";
import type { ActiveTab, DriftModeLiteral } from "../types/api";

interface Props {
  onStreamStarted?: () => void;
  onDriftScheduled?: () => void;
}

const DRIFT_MODES: Array<{ value: DriftModeLiteral; label: string }> = [
  { value: "load_surge", label: "Load Surge (Benign)" },
  { value: "covariate", label: "Covariate Shift" },
  { value: "novel_attack", label: "Novel Attack Burst" },
];

function BrandCrest() {
  return (
    <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-[var(--border-crest)] bg-[var(--bg-crest)] shadow-[0_1px_2px_rgba(0,0,0,0.06)]">
      <svg viewBox="0 0 32 32" className="h-6 w-6" aria-hidden="true">
        <path
          d="M4 17.5C7.2 17.5 8.4 10.5 11.4 10.5C14.4 10.5 15.2 22 18.2 22C21 22 22 13.5 24.4 13.5C26 13.5 26.6 17.5 28 17.5"
          fill="none"
          stroke="var(--accent-indigo)"
          strokeWidth="2.2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <circle cx="18.2" cy="22" r="2.2" fill="var(--accent-brass)" />
        <circle cx="11.4" cy="10.5" r="1.8" fill="var(--accent-indigo)" />
      </svg>
    </div>
  );
}

export function HeaderBar({ onStreamStarted, onDriftScheduled }: Props) {
  const { theme, toggleTheme } = useTheme();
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

  const isConnected = connectionStatus === "connected";

  const statusPillStyle =
    effectiveStatus === "running"
      ? "border-[var(--accent-sage-border)] bg-[var(--accent-sage-soft)] text-[var(--accent-sage)]"
      : effectiveStatus === "reconnecting" || effectiveStatus === "error"
        ? "border-[var(--accent-rose-border)] bg-[var(--accent-rose-soft)] text-[var(--accent-rose)]"
        : effectiveStatus === "paused"
          ? "border-[var(--accent-brass-border)] bg-[var(--accent-brass-soft)] text-[var(--accent-brass-ink)]"
          : effectiveStatus === "completed"
            ? "border-[var(--accent-indigo-border)] bg-[var(--accent-indigo-soft)] text-[var(--accent-indigo)]"
            : "border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--ink-secondary)]";

  const statusDotColor =
    effectiveStatus === "running"
      ? "bg-[var(--accent-sage)] animate-pulse"
      : effectiveStatus === "reconnecting"
        ? "bg-[var(--accent-rose)] animate-pulse"
        : effectiveStatus === "error"
          ? "bg-[var(--accent-rose)]"
          : effectiveStatus === "paused"
            ? "bg-[var(--accent-brass)]"
            : effectiveStatus === "completed"
              ? "bg-[var(--accent-indigo)]"
              : isConnected
                ? "bg-[var(--accent-sage)]"
                : "bg-[var(--ink-muted)]";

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
      onStreamStarted?.();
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
      onDriftScheduled?.();
      setDriftFeedback(`Scheduled ${driftMode} (${magnitude}×, ${durationTicks} ticks)`);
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

  const tabs: Array<{ id: ActiveTab; label: string; badge?: number }> = [
    { id: "monitor", label: "Live Monitor" },
    { id: "triage", label: "Triage Queue", badge: pendingTriageCount },
    { id: "benchmarks", label: "Model Benchmarks" },
  ];

  return (
    <header className="sticky top-0 z-30 border-b border-[var(--border-hairline)] bg-[var(--bg-header)] backdrop-blur-md transition-colors duration-150">
      <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
        {/* Left: Brand Identity + Live Status */}
        <div className="flex items-center gap-3">
          <BrandCrest />
          <div>
            <h1 className="font-serif-editorial text-[19px] font-medium leading-none tracking-[-0.015em] text-[var(--ink-primary)]">
              Twin-Drift Sentinel
            </h1>
            <div className="mt-1.5 flex items-center gap-1.5">
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[10px] font-medium uppercase tracking-[0.06em] ${statusPillStyle}`}
              >
                <span className={`h-1.5 w-1.5 rounded-full ${statusDotColor}`} />
                {effectiveStatus === "idle" && isConnected
                  ? "SSE Connected"
                  : effectiveStatus}
              </span>
              <span className="inline-flex items-center rounded-full border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-2 py-0.5 font-mono text-[10px] font-medium uppercase text-[var(--ink-secondary)]">
                {detector}
              </span>
            </div>
          </div>
        </div>

        {/* Center: Tactile Segmented Pill Track */}
        <nav
          aria-label="Primary navigation"
          className="order-3 flex w-full items-center justify-center rounded-full border border-[var(--border-hairline)] bg-[var(--bg-recessed)] p-1 lg:order-2 lg:w-auto"
        >
          {tabs.map((tab) => {
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={`inline-flex items-center gap-2 rounded-full px-3.5 py-1.5 text-xs font-medium transition-all duration-150 ${
                  active
                    ? "bg-[var(--bg-pill-active)] text-[var(--ink-primary)] shadow-[var(--pill-shadow)]"
                    : "text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]"
                }`}
              >
                <span>{tab.label}</span>
                {typeof tab.badge === "number" && tab.badge > 0 && (
                  <span className="rounded-full bg-[var(--accent-rose)] px-1.5 py-0.2 font-mono text-[10px] font-semibold tabular-nums text-white">
                    {tab.badge}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        {/* Right: Primary Transport, Theme & Drift Controls */}
        <div className="order-2 flex flex-wrap items-center gap-2 lg:order-3">
          {engineState === "running" ? (
            <button
              type="button"
              onClick={handlePause}
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-full bg-[var(--accent-brass)] px-3.5 py-1.5 text-xs font-semibold text-white transition-all duration-150 hover:bg-[var(--accent-brass-hover)] disabled:opacity-50"
            >
              <Pause className="h-3.5 w-3.5" />
              Pause
            </button>
          ) : (
            <button
              type="button"
              onClick={handleStart}
              disabled={busy || engineState === "completed"}
              className="inline-flex items-center gap-1.5 rounded-full bg-[var(--accent-indigo)] px-3.5 py-1.5 text-xs font-semibold text-white transition-all duration-150 hover:bg-[var(--accent-indigo-hover)] disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              Start
            </button>
          )}

          <button
            type="button"
            onClick={handleReset}
            disabled={busy}
            title="Reset stream and session tables"
            aria-label="Reset stream"
            className="inline-flex h-8 w-8 items-center justify-center rounded-full border border-[var(--border-hairline)] bg-[var(--bg-surface)] text-[var(--ink-secondary)] transition-all duration-150 hover:border-[var(--border-strong)] hover:bg-[var(--bg-recessed)] hover:text-[var(--ink-primary)] disabled:opacity-50"
          >
            <RotateCcw className="h-3.5 w-3.5" />
          </button>

          <button
            type="button"
            onClick={toggleTheme}
            title={theme === "light" ? "Switch to Obsidian Dark Mode" : "Switch to Daylight Light Mode"}
            aria-label="Toggle color theme"
            className="inline-flex h-8 w-8 items-center justify-center rounded-full border border-[var(--border-hairline)] bg-[var(--bg-surface)] text-[var(--ink-secondary)] transition-all duration-150 hover:border-[var(--border-strong)] hover:bg-[var(--bg-recessed)] hover:text-[var(--ink-primary)]"
          >
            {theme === "light" ? (
              <Moon className="h-3.5 w-3.5" />
            ) : (
              <Sun className="h-3.5 w-3.5 text-[var(--accent-brass)]" />
            )}
          </button>

          <label className="hidden items-center gap-2 rounded-full border border-[var(--border-hairline)] bg-[var(--bg-surface)] px-3 py-1 text-[11px] text-[var(--ink-secondary)] sm:flex">
            <span className="font-medium text-[var(--ink-muted)]">Speed</span>
            <input
              type="range"
              min={100}
              max={3000}
              step={50}
              value={speedMs}
              onChange={(e) => setSpeedMs(Number(e.target.value))}
              className="instrument-slider w-16"
              aria-label="Stream replay speed in milliseconds"
            />
            <span className="w-12 text-right font-mono tabular-nums text-[var(--ink-primary)]">
              {speedMs}ms
            </span>
          </label>

          {/* Inject Traffic Drift Popover */}
          <div className="relative">
            <button
              type="button"
              onClick={() => setDriftOpen((o) => !o)}
              className="inline-flex items-center gap-1.5 rounded-full border border-[var(--accent-rose-border)] bg-[var(--accent-rose-soft)] px-3 py-1.5 text-xs font-semibold text-[var(--accent-rose-ink)] transition-all duration-150 hover:bg-[var(--accent-rose-soft-hover)]"
            >
              <Zap className="h-3.5 w-3.5" />
              Inject Drift
            </button>

            {driftOpen && (
              <div className="porcelain-popover absolute right-0 mt-2 w-72 p-4">
                <div className="mb-3 flex items-center justify-between">
                  <h3 className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[var(--ink-secondary)]">
                    Inject Traffic Drift
                  </h3>
                  <span className="rounded-full bg-[var(--accent-brass-soft)] px-2 py-0.5 font-mono text-[10px] text-[var(--accent-brass-ink)]">
                    live stream
                  </span>
                </div>
                <div className="space-y-3 text-xs">
                  <div>
                    <label className="mb-1 block font-medium text-[var(--ink-secondary)]">
                      Mode
                    </label>
                    <select
                      value={driftMode}
                      onChange={(e) => setDriftMode(e.target.value as DriftModeLiteral)}
                      className="w-full rounded-xl border border-[var(--border-input)] bg-[var(--bg-input)] px-2.5 py-1.5 text-[var(--ink-primary)] focus:border-[var(--accent-indigo)] focus:outline-none"
                    >
                      {DRIFT_MODES.map((m) => (
                        <option key={m.value} value={m.value}>
                          {m.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="grid grid-cols-2 gap-2.5">
                    <div>
                      <label className="mb-1 block font-medium text-[var(--ink-secondary)]">
                        Magnitude (×)
                      </label>
                      <input
                        type="number"
                        min={0.5}
                        max={10}
                        step={0.5}
                        value={magnitude}
                        onChange={(e) => setMagnitude(Number(e.target.value))}
                        className="w-full rounded-xl border border-[var(--border-input)] bg-[var(--bg-input)] px-2.5 py-1.5 font-mono tabular-nums text-[var(--ink-primary)] focus:border-[var(--accent-indigo)] focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block font-medium text-[var(--ink-secondary)]">
                        Duration (ticks)
                      </label>
                      <input
                        type="number"
                        min={1}
                        max={200}
                        step={5}
                        value={durationTicks}
                        onChange={(e) => setDurationTicks(Number(e.target.value))}
                        className="w-full rounded-xl border border-[var(--border-input)] bg-[var(--bg-input)] px-2.5 py-1.5 font-mono tabular-nums text-[var(--ink-primary)] focus:border-[var(--accent-indigo)] focus:outline-none"
                      />
                    </div>
                  </div>
                  {driftFeedback && (
                    <p className="rounded-xl border border-[var(--accent-sage-border)] bg-[var(--accent-sage-soft)] px-2.5 py-1.5 text-[11px] font-medium text-[var(--accent-sage)]">
                      {driftFeedback}
                    </p>
                  )}
                  <div className="flex items-center justify-end gap-2 pt-1">
                    <button
                      type="button"
                      onClick={() => setDriftOpen(false)}
                      className="rounded-full px-3 py-1 text-xs font-medium text-[var(--ink-muted)] transition-colors hover:bg-[var(--bg-recessed)] hover:text-[var(--ink-primary)]"
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      onClick={handleInjectDrift}
                      disabled={busy}
                      className="rounded-full bg-[var(--accent-rose)] px-3.5 py-1 text-xs font-semibold text-white transition-colors hover:bg-[var(--accent-rose-hover)] disabled:opacity-50"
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
    </header>
  );
}
