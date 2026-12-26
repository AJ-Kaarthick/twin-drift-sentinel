import { useEffect, useRef } from "react";
import type { ECharts } from "echarts/core";

import { echarts } from "../lib/echarts";

interface Props {
  uMatrix: number[][];
  bmuHitGrid: number[][];
  bmuAnomalyGrid: number[][];
}

export function SomTopologyHeatmap({ uMatrix, bmuHitGrid, bmuAnomalyGrid }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<ECharts | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const chart = echarts.init(el, undefined, { renderer: "canvas" });
    chartRef.current = chart;

    const handleResize = () => chart.resize();
    window.addEventListener("resize", handleResize);

    return () => {
      window.removeEventListener("resize", handleResize);
      chart.dispose();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;

    const rows = uMatrix.length || 12;
    const cols = uMatrix[0]?.length || 12;
    const xAxisLabels = Array.from({ length: cols }, (_, i) => String(i));
    const yAxisLabels = Array.from({ length: rows }, (_, i) => String(i));

    const data: Array<[number, number, number, number, number]> = [];
    let maxVal = 0.01;
    for (let u = 0; u < rows; u++) {
      for (let v = 0; v < cols; v++) {
        const dist = Number((uMatrix[u]?.[v] ?? 0).toFixed(4));
        const hits = bmuHitGrid[u]?.[v] ?? 0;
        const anom = Number((bmuAnomalyGrid[u]?.[v] ?? 0).toFixed(3));
        if (dist > maxVal) maxVal = dist;
        data.push([v, u, dist, hits, anom]);
      }
    }

    chart.setOption(
      {
        animation: false,
        backgroundColor: "transparent",
        tooltip: {
          position: "top",
          backgroundColor: "#0f172a",
          borderColor: "#334155",
          textStyle: { color: "#e2e8f0", fontSize: 11, fontFamily: "monospace" },
          formatter: (params: unknown) => {
            const p = params as { value: [number, number, number, number, number] };
            const [v, u, dist, hits, anom] = p.value;
            return [
              `Node (${u}, ${v})`,
              `U-Matrix dist: ${dist.toFixed(4)}`,
              `Batch hits: ${hits}`,
              `Mean anomaly: ${anom.toFixed(3)}`,
            ].join("<br/>");
          },
        },
        grid: { left: 28, right: 16, top: 8, bottom: 52 },
        xAxis: {
          type: "category",
          data: xAxisLabels,
          axisLabel: { color: "#64748b", fontSize: 10, fontFamily: "monospace" },
          splitArea: { show: false },
        },
        yAxis: {
          type: "category",
          data: yAxisLabels,
          axisLabel: { color: "#64748b", fontSize: 10, fontFamily: "monospace" },
          splitArea: { show: false },
        },
        visualMap: {
          min: 0,
          max: maxVal,
          calculable: false,
          orient: "horizontal",
          left: "center",
          bottom: 4,
          itemWidth: 12,
          itemHeight: 160,
          textStyle: { color: "#94a3b8", fontSize: 10 },
          inRange: {
            color: ["#0f172a", "#1e3a5f", "#0e7490", "#f59e0b", "#f43f5e"],
          },
        },
        series: [
          {
            name: "U-Matrix",
            type: "heatmap",
            data,
            itemStyle: {
              borderColor: "#090d16",
              borderWidth: 1,
            },
            label: {
              show: true,
              fontSize: 9,
              fontFamily: "monospace",
              color: "#e2e8f0",
              formatter: (params: unknown) => {
                const p = params as { value: [number, number, number, number, number] };
                const hits = p.value[3];
                return hits > 0 ? String(hits) : "";
              },
            },
          },
        ],
      },
      { notMerge: false },
    );
  }, [uMatrix, bmuHitGrid, bmuAnomalyGrid]);

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
      <div className="mb-2 flex items-center justify-between">
        <div>
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
            2D SOM U-Matrix Topology (12×12)
          </h2>
          <p className="text-[11px] text-slate-500">
            Color = topological distance · Cell number = current batch BMU hits
          </p>
        </div>
      </div>
      <div ref={containerRef} className="h-[290px] w-full" />
    </div>
  );
}
