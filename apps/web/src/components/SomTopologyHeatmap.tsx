import { useEffect, useRef } from "react";
import type { ECharts } from "echarts/core";

import { useTheme } from "../hooks/useTheme";
import { getChartTheme } from "../lib/chartTheme";
import { echarts } from "../lib/echarts";

interface Props {
  uMatrix: number[][];
  bmuHitGrid: number[][];
  bmuAnomalyGrid: number[][];
}

export function SomTopologyHeatmap({ uMatrix, bmuHitGrid, bmuAnomalyGrid }: Props) {
  const { theme } = useTheme();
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

    const c = getChartTheme(theme);
    const rows = uMatrix.length || 12;
    const cols = uMatrix[0]?.length || 12;
    const xAxisLabels = Array.from({ length: cols }, (_, i) => String(i));
    const yAxisLabels = Array.from({ length: rows }, (_, i) => String(i));

    const data: Array<{
      value: [number, number, number, number, number];
      label?: { color: string };
    }> = [];
    let maxVal = 0.01;
    for (let u = 0; u < rows; u++) {
      for (let v = 0; v < cols; v++) {
        const dist = Number((uMatrix[u]?.[v] ?? 0).toFixed(4));
        if (dist > maxVal) maxVal = dist;
      }
    }

    for (let u = 0; u < rows; u++) {
      for (let v = 0; v < cols; v++) {
        const dist = Number((uMatrix[u]?.[v] ?? 0).toFixed(4));
        const hits = bmuHitGrid[u]?.[v] ?? 0;
        const anom = Number((bmuAnomalyGrid[u]?.[v] ?? 0).toFixed(3));
        const normalized = maxVal > 0 ? dist / maxVal : 0;
        data.push({
          value: [v, u, dist, hits, anom],
          label: { color: normalized >= 0.56 ? c.somHighText : c.somLowText },
        });
      }
    }

    chart.setOption(
      {
        animation: false,
        backgroundColor: "transparent",
        tooltip: {
          position: "top",
          backgroundColor: c.tooltipBg,
          borderColor: c.tooltipBorder,
          borderWidth: 1,
          textStyle: {
            color: c.tooltipText,
            fontSize: 11,
            fontFamily: "JetBrains Mono, monospace",
          },
          extraCssText: c.tooltipShadow,
          formatter: (params: unknown) => {
            const p = params as { value: [number, number, number, number, number] };
            const [v, u, dist, hits, anom] = p.value;
            return [
              `<strong style="color:${c.indigo}">Node (${u}, ${v})</strong>`,
              `U-Matrix dist: ${dist.toFixed(4)}`,
              `Batch hits: ${hits}`,
              `Mean anomaly: ${anom.toFixed(3)}`,
            ].join("<br/>");
          },
        },
        grid: { left: 28, right: 14, top: 8, bottom: 52 },
        xAxis: {
          type: "category",
          data: xAxisLabels,
          axisLine: { lineStyle: { color: c.axisLine } },
          axisTick: { show: false },
          axisLabel: {
            color: c.textMuted,
            fontSize: 10,
            fontFamily: "JetBrains Mono, monospace",
          },
          splitArea: { show: false },
        },
        yAxis: {
          type: "category",
          data: yAxisLabels,
          axisLine: { lineStyle: { color: c.axisLine } },
          axisTick: { show: false },
          axisLabel: {
            color: c.textMuted,
            fontSize: 10,
            fontFamily: "JetBrains Mono, monospace",
          },
          splitArea: { show: false },
        },
        visualMap: {
          min: 0,
          max: maxVal,
          calculable: false,
          orient: "horizontal",
          left: "center",
          bottom: 4,
          itemWidth: 11,
          itemHeight: 180,
          text: ["Boundary", "Dense"],
          textStyle: {
            color: c.textMuted,
            fontSize: 10,
            fontFamily: "Plus Jakarta Sans, sans-serif",
          },
          inRange: {
            color: c.somRamp,
          },
        },
        series: [
          {
            name: "U-Matrix",
            type: "heatmap",
            data,
            itemStyle: {
              borderColor: c.somTileBorder,
              borderWidth: 2,
              borderRadius: 3,
            },
            label: {
              show: true,
              fontSize: 9,
              fontWeight: 600,
              fontFamily: "JetBrains Mono, monospace",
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
  }, [uMatrix, bmuHitGrid, bmuAnomalyGrid, theme]);

  return (
    <div className="porcelain-card flex h-full flex-col p-5">
      <div className="mb-3 flex items-start justify-between gap-2">
        <div>
          <h2 className="text-[13px] font-semibold tracking-[-0.01em] text-[var(--ink-primary)]">
            2D SOM U-Matrix Topology (12×12)
          </h2>
          <p className="mt-0.5 text-[11px] text-[var(--ink-muted)]">
            Painterly distance map · Cell numbers show current batch BMU hits
          </p>
        </div>
      </div>
      <div ref={containerRef} className="h-[300px] w-full" />
    </div>
  );
}
