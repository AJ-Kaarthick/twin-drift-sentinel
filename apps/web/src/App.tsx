import { LineChart } from "echarts/charts";
import { GridComponent, TooltipComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { Activity } from "lucide-react";

echarts.use([LineChart, GridComponent, TooltipComponent, CanvasRenderer]);

function App() {
  return (
    <main className="min-h-screen bg-slate-950 text-slate-100 flex items-center justify-center p-6">
      <div className="max-w-lg w-full rounded-xl border border-slate-800 bg-slate-900/80 p-8 shadow-lg">
        <div className="flex items-center gap-3 mb-3">
          <Activity className="h-6 w-6 text-emerald-400" />
          <h1 className="text-2xl font-semibold tracking-tight">Twin-Drift Sentinel</h1>
        </div>
        <p className="text-sm text-slate-400">
          Phase 0 scaffold ready. Tailwind CSS and selective ECharts core modules (
          <code className="text-slate-300">v{echarts.version}</code>) compiled cleanly.
        </p>
      </div>
    </main>
  );
}

export default App;
