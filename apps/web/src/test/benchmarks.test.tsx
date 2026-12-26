import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { BenchmarksTab } from "../components/BenchmarksTab";
import { ApiError, sentinelApi } from "../lib/api";
import type { BenchmarkSummaryResponse } from "../types/api";

vi.mock("../lib/echarts", () => ({
  echarts: {
    init: () => ({
      setOption: vi.fn(),
      resize: vi.fn(),
      dispose: vi.fn(),
    }),
  },
}));

vi.mock("../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../lib/api")>("../lib/api");
  return {
    ...actual,
    sentinelApi: {
      ...actual.sentinelApi,
      getBenchmarkSummary: vi.fn(),
      getBenchmarkStatus: vi.fn(),
      runBenchmarks: vi.fn(),
    },
  };
});

const mockedApi = vi.mocked(sentinelApi);

const SAMPLE_SUMMARY: BenchmarkSummaryResponse = {
  run_id: "bench-test-run",
  created_at: "2026-12-26T11:33:16Z",
  config: {},
  dataset_profile: {
    dataset_rows: 40000,
    warmup_rows: 4000,
    stream_rows: 36000,
    stream_ticks: 720,
    attack_ratio: 0.1478,
    attack_categories: { Normal: 34089, Exploits: 1842 },
    drift_injection_tick: 120,
  },
  model_comparison: [
    {
      model: "isolation_forest",
      pr_auc: 0.8496,
      overall_fpr: 0.1006,
      post_drift_fpr: 0.0924,
      precision: 0.64,
      recall: 0.9566,
      f1: 0.7669,
      drift_detection_delay_ticks: null,
      avg_tick_latency_ms: 14.9,
      labels_used: 0,
    },
    {
      model: "hybrid_active_1pct",
      pr_auc: 0.894,
      overall_fpr: 0.0404,
      post_drift_fpr: 0.0913,
      precision: 0.8132,
      recall: 0.9413,
      f1: 0.8725,
      drift_detection_delay_ticks: 23,
      avg_tick_latency_ms: 42.9,
      labels_used: 360,
    },
  ],
  drift_comparison: [
    {
      scenario: "load_surge",
      detector: "kswin",
      drift_detection_delay_ticks: 9,
      false_drift_alarms_pre_injection: 0,
      post_drift_fpr: 0.2745,
    },
  ],
  budget_ablation: [
    {
      budget_pct: 1.0,
      strategy: "uncertainty",
      labels_used: 360,
      pr_auc: 0.894,
      overall_fpr: 0.0404,
      post_drift_fpr: 0.0913,
      f1: 0.8725,
    },
  ],
  matched_ablation: [
    {
      model: "iforest_active_1pct_raw",
      seeds: 3,
      pr_auc_mean: 0.88,
      pr_auc_std: 0.01,
      f1_mean: 0.82,
      f1_std: 0.02,
      overall_fpr_mean: 0.05,
      overall_fpr_std: 0.005,
      post_drift_fpr_mean: 0.08,
      post_drift_fpr_std: 0.01,
    },
  ],
  adaptation_ablation: [
    {
      mode: "adaptation_on",
      enable_adaptation: true,
      pr_auc: 0.6,
      overall_fpr: 0.28,
      post_drift_fpr: 0.31,
      late_window_fpr: 0.29,
    },
  ],
  no_injection_control: [
    {
      detector: "adwin",
      control_alarm_ticks: [],
      alarms_at_or_after_drift_tick: 0,
      overall_fpr: 0.2,
    },
  ],
  twin_warmup_r2: {
    mean_r2: 0.62,
    per_target: { dur: 0.55, sbytes: 0.69 },
  },
  fpr_trajectory: [{ tick: 1, isolation_forest: 0.05, hybrid_active_1pct: 0.04 }],
};

describe("BenchmarksTab", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders summary table and handles 409 conflict on re-run", async () => {
    mockedApi.getBenchmarkSummary.mockResolvedValueOnce(SAMPLE_SUMMARY);
    mockedApi.getBenchmarkStatus
      .mockResolvedValueOnce({
        status: "idle",
        job_id: null,
        started_at: null,
        finished_at: null,
        error: null,
      })
      .mockResolvedValueOnce({
        status: "running",
        job_id: "job-1",
        started_at: "2026-12-26T12:00:00Z",
        finished_at: null,
        error: null,
      });
    mockedApi.runBenchmarks.mockRejectedValueOnce(
      new ApiError(409, "A benchmark job is already running."),
    );

    const user = userEvent.setup();
    render(<BenchmarksTab />);

    expect(await screen.findByText(/bench-test-run/)).toBeInTheDocument();
    expect(screen.getByText(/Rolling False Positive Rate \(FPR\) Trajectory/i)).toBeInTheDocument();
    expect(screen.getByText(/Matched 1% Active-Learning & TTL Shortcut Ablation/i)).toBeInTheDocument();
    expect(screen.getByText("iforest_active_1pct_raw")).toBeInTheDocument();
    expect(screen.getByText(/Behavioral Twin Warmup R²/i)).toBeInTheDocument();
    expect(screen.getByText(/No-Injection Control/i)).toBeInTheDocument();
    expect(screen.getByText("hybrid_active_1pct")).toBeInTheDocument();
    expect(screen.getByText("isolation_forest")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Re-run Benchmarks/i }));
    expect(await screen.findByText(/already running/i)).toBeInTheDocument();
  });
});
