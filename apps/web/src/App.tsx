import { AlertCircle, X } from "lucide-react";

import { BenchmarksTab } from "./components/BenchmarksTab";
import { HeaderBar } from "./components/HeaderBar";
import { LiveMonitorTab } from "./components/LiveMonitorTab";
import { TriageQueueTab } from "./components/TriageQueueTab";
import { useSentinelStream } from "./hooks/useSentinelStream";
import { useSentinelStore } from "./store/useSentinelStore";

function App() {
  // Single shared SSE connection mounted once at app shell level.
  useSentinelStream();

  const activeTab = useSentinelStore((s) => s.activeTab);
  const lastError = useSentinelStore((s) => s.lastError);
  const setLastError = useSentinelStore((s) => s.setLastError);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <HeaderBar />

      <main className="mx-auto max-w-[1440px] px-4 py-4">
        {lastError && (
          <div className="mb-4 flex items-center justify-between gap-2 rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-2 text-xs text-rose-200">
            <div className="flex items-center gap-2">
              <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
              <span>{lastError}</span>
            </div>
            <button
              type="button"
              onClick={() => setLastError(null)}
              className="rounded p-0.5 text-rose-300 hover:bg-rose-900/60"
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
