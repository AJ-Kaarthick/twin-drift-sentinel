import type { ThemeMode } from "../hooks/useTheme";

export interface ChartPalette {
  textPrimary: string;
  textSecondary: string;
  textMuted: string;
  axisLine: string;
  gridLine: string;
  tooltipBg: string;
  tooltipBorder: string;
  tooltipText: string;
  tooltipShadow: string;
  indigo: string;
  indigoArea: string;
  brass: string;
  brassInk: string;
  brassArea: string;
  sage: string;
  rose: string;
  roseSoftBg: string;
  roseSoftBorder: string;
  roseText: string;
  markAreaBg: string;
  markAreaText: string;
  barShadow: string;
  gaugeAnchorBg: string;
  gaugeSplit: string;
  somRamp: string[];
  somTileBorder: string;
  somHighText: string;
  somLowText: string;
}

export function getChartTheme(theme: ThemeMode): ChartPalette {
  if (theme === "dark") {
    return {
      textPrimary: "#EFECE6",
      textSecondary: "#A4AAB8",
      textMuted: "#6E7585",
      axisLine: "#2D323E",
      gridLine: "#232730",
      tooltipBg: "rgba(24, 26, 32, 0.96)",
      tooltipBorder: "#2A2E38",
      tooltipText: "#EFECE6",
      tooltipShadow: "box-shadow: 0 10px 28px -10px rgba(0,0,0,0.6); border-radius: 10px;",
      indigo: "#7988E8",
      indigoArea: "rgba(121, 136, 232, 0.14)",
      brass: "#DCA041",
      brassInk: "#E5AF58",
      brassArea: "rgba(220, 160, 65, 0.14)",
      sage: "#38B288",
      rose: "#E3637B",
      roseSoftBg: "rgba(227, 99, 123, 0.16)",
      roseSoftBorder: "rgba(227, 99, 123, 0.42)",
      roseText: "#F299AA",
      markAreaBg: "rgba(227, 99, 123, 0.08)",
      markAreaText: "#F08DA0",
      barShadow: "rgba(121, 136, 232, 0.08)",
      gaugeAnchorBg: "#181A20",
      gaugeSplit: "#3D4352",
      somRamp: ["#1B1E26", "#2A3352", "#5E6EC4", "#D89A3C", "#E3637B"],
      somTileBorder: "#181A20",
      somHighText: "#14161B",
      somLowText: "#EFECE6",
    };
  }

  return {
    textPrimary: "#1A1F2E",
    textSecondary: "#525A6E",
    textMuted: "#7E8596",
    axisLine: "#DCD5C7",
    gridLine: "#EAE4D8",
    tooltipBg: "rgba(255, 254, 251, 0.96)",
    tooltipBorder: "#E5DFD3",
    tooltipText: "#1A1F2E",
    tooltipShadow: "box-shadow: 0 8px 24px -10px rgba(26,31,46,0.14); border-radius: 10px;",
    indigo: "#4756B8",
    indigoArea: "rgba(71, 86, 184, 0.07)",
    brass: "#B87A1E",
    brassInk: "#9A6516",
    brassArea: "rgba(184, 122, 30, 0.09)",
    sage: "#227A5E",
    rose: "#C23E58",
    roseSoftBg: "#FCECEF",
    roseSoftBorder: "#E8BAC4",
    roseText: "#9C2A41",
    markAreaBg: "rgba(194, 62, 88, 0.055)",
    markAreaText: "#A83249",
    barShadow: "rgba(71, 86, 184, 0.05)",
    gaugeAnchorBg: "#FFFEFB",
    gaugeSplit: "#C8C0B0",
    somRamp: ["#FAF7F0", "#DCE3F8", "#7B8AD6", "#C48628", "#C23E58"],
    somTileBorder: "#FFFEFB",
    somHighText: "#FFFEFB",
    somLowText: "#1A1F2E",
  };
}
