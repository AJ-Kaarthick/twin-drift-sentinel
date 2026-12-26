import { useState } from "react";
import { AlertCircle, X } from "lucide-react";

import { BenchmarksTab } from "./components/BenchmarksTab";
import { GuidedDemoRibbon } from "./components/GuidedDemoRibbon";
import { HeaderBar } from "./components/HeaderBar";
import { LiveMonitorTab } from "./components/LiveMonitorTab";
import { TriageQueueTab } from "./components/TriageQueueTab";
import { useSentinelStream } from "./hooks/useSentinelStream";
import { useTheme } from "./hooks/useTheme";
import { useSentinelStore } from "./store/useSentinelStore";
import type { ActiveTab } from "./types/api";

function App() {
  // Single shared SSE connection & reactive theme sync mounted once at app shell level.
  useSentinelStream();
  useTheme();

  const activeTab = useSentinelStore((s) => s.activeTab);
  const setActiveTab = useSentinelStore((s) => s.setActiveTab);
  const currentTick = useSentinelStore((s) => s.currentTick);
  const driftEvents = useSentinelStore((s) => s.driftEvents);
  const labeledCount = useSentinelStore((s) => s.labeledCount);
  const lastError = useSentinelStore((s) => s.lastError);
  const setLastError = useSentinelStore((s) => s.setLastError);

  const [showRibbon, setShowRibbon] = useState(true);
  const [startedOnce, setStartedOnce] = useState(false);
  const [driftScheduledOnce, setDriftScheduledOnce] = useState(false);
  const [visitedBenchmarks, setVisitedBenchmarks] = useState(false);

  const handleNavigate = (tab: ActiveTab) => {
    setActiveTab(tab);
    if (tab === "benchmarks") setVisitedBenchmarks(true);
  };

  return (
    <div className="min-h-screen text-[var(--ink-primary)]">
      <HeaderBar
        onStreamStarted={() => setStartedOnce(true)}
        onDriftScheduled={() => setDriftScheduledOnce(true)}
      />

      {showRibbon && (
        <GuidedDemoRibbon
          steps={{
            started: startedOnce || currentTick > 0,
            drifted: driftScheduledOnce || driftEvents.length > 0,
            triaged: labeledCount > 0,
            reviewedBenchmarks: visitedBenchmarks || activeTab === "benchmarks",
          }}
          onNavigate={handleNavigate}
          onDismiss={() => setShowRibbon(false)}
        />
      )}

      <main className="mx-auto max-w-[1440px] px-4 py-5 sm:px-6">
        {lastError && (
          <div className="mb-4 flex items-center justify-between gap-2 rounded-xl border border-[var(--accent-rose-border)] bg-[var(--accent-rose-soft)] px-3.5 py-2.5 text-xs text-[var(--accent-rose-ink)]">
            <div className="flex items-center gap-2">
              <AlertCircle className="h-4 w-4 shrink-0 text-[var(--accent-rose)]" />
              <span>{lastError}</span>
            </div>
            <button
              type="button"
              onClick={() => setLastError(null)}
              className="rounded-full p-1 text-[var(--accent-rose)] transition-colors hover:bg-[var(--accent-rose-soft-hover)]"
              aria-label="Dismiss error"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        {activeTab === "monitor" && <LiveMonitorTab />}
        {activeTab === "triage" && <TriageQueueTab />}
        {activeTab === "benchmarks" && <BenchmarksTab />}
      </main>
    </div>
  );
}

export default App;
