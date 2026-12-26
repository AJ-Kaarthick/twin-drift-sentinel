import { beforeEach, describe, expect, it } from "vitest";

import { MAX_SERIES_POINTS, useSentinelStore } from "../store/useSentinelStore";
import type { StateSnapshotResponse, TickTelemetry } from "../types/api";

function makeMatrix(val = 0): number[][] {
  return Array.from({ length: 12 }, () => Array<number>(12).fill(val));
}

function makeTick(tick: number): TickTelemetry {
  return {
    tick,
    start_index: 4000 + (tick - 1) * 50,
    end_index: 4000 + tick * 50,
    batch_size: 50,
    drift_injected: false,
    drift_mode: null,
    drift_state: "stable",
    drift_detected: false,
    adaptation_applied: false,
    mean_residual_norm: 1.25,
    residual_shift_ratio: 1.0,
    mean_unsupervised_score: 0.22,
    mean_hybrid_score: 0.24,
    dbscan_outlier_count: 1,
    metrics: {
      rolling_fpr: 0.04,
      anomaly_rate: 0.08,
      alert_count: 2,
      total_alerts: tick * 2,
      labeled_count: 3,
      pending_count: 1,
      budget_utilization: 0.5,
      rf_active: false,
      rf_version: 0,
      latency_ms: 14.2,
    },
    u_matrix: makeMatrix(0.3),
    bmu_hit_grid: makeMatrix(1),
    bmu_anomaly_grid: makeMatrix(0.2),
    alerts: [],
  };
}

describe("useSentinelStore SSE hydration and bounded buffers", () => {
  beforeEach(() => {
    const baseSnapshot: StateSnapshotResponse = {
      engine_state: "idle",
      speed_ms: 400,
      detector: "adwin",
      budget_ratio: 0.01,
      current_tick: 0,
      total_ticks: 720,
      latest_metrics: null,
      u_matrix: makeMatrix(0),
      bmu_hit_grid: makeMatrix(0),
      bmu_anomaly_grid: makeMatrix(0),
      recent_ticks: [],
      recent_alerts: [],
      recent_drift_events: [],
      pending_triage_count: 0,
      rf_version: 0,
      labeled_count: 0,
      budget_used_pct: 0,
    };
    useSentinelStore.getState().applySnapshot(baseSnapshot);
  });

  it("hydrates snapshot state accurately", () => {
    const snap: StateSnapshotResponse = {
      engine_state: "running",
      speed_ms: 250,
      detector: "kswin",
      budget_ratio: 0.01,
      current_tick: 12,
      total_ticks: 720,
      latest_metrics: makeTick(12).metrics,
      u_matrix: makeMatrix(0.45),
      bmu_hit_grid: makeMatrix(2),
      bmu_anomaly_grid: makeMatrix(0.15),
      recent_ticks: [makeTick(12)],
      recent_alerts: [],
      recent_drift_events: [],
      pending_triage_count: 4,
      rf_version: 2,
      labeled_count: 11,
      budget_used_pct: 80.5,
    };

    useSentinelStore.getState().applySnapshot(snap);
    const state = useSentinelStore.getState();

    expect(state.engineState).toBe("running");
    expect(state.detector).toBe("kswin");
    expect(state.currentTick).toBe(12);
    expect(state.totalTicks).toBe(720);
    expect(state.pendingTriageCount).toBe(4);
    expect(state.rfVersion).toBe(2);
    expect(state.budgetUsedPct).toBe(80.5);
  });

  it("enforces bounded 250-point ring buffer on live ticks", () => {
    const store = useSentinelStore.getState();
    for (let t = 1; t <= 275; t++) {
      store.applyTick(makeTick(t));
    }
    const state = useSentinelStore.getState();
    expect(state.recentTicks.length).toBe(MAX_SERIES_POINTS);
    expect(state.recentTicks[0].tick).toBe(26);
    expect(state.recentTicks[state.recentTicks.length - 1].tick).toBe(275);
  });

  it("tracks drift alerts, triage enqueue, and model_updated events", () => {
    const store = useSentinelStore.getState();
    store.applyDriftAlert({
      tick: 42,
      detector: "adwin",
      metric_value: 3.12,
      magnitude: 2.04,
      adaptation_applied: true,
      created_at: "2026-12-26T12:00:00Z",
    });
    expect(useSentinelStore.getState().driftEvents).toHaveLength(1);

    store.applyTriageEnqueued({
      tick: 42,
      items: [
        {
          id: "t42-f6101",
          tick: 42,
          flow_index: 6101,
          uncertainty: 0.96,
          unsupervised_score: 0.52,
          hybrid_score: 0.52,
          residual_norm: 2.8,
          dbscan_outlier: true,
          bmu: [3, 7],
          attack_cat: "Normal",
          top_deviations: [{ feature: "sbytes", residual: 3.4 }],
        },
      ],
    });
    expect(useSentinelStore.getState().triagePending).toHaveLength(1);

    store.applyModelUpdated({
      item_id: "t42-f6101",
      label: "normal",
      rf_version: 1,
      rf_active: true,
      labeled_count: 10,
      fpr_before: 0.12,
      fpr_after: 0.05,
      blend_weight: 0.25,
    });
    const after = useSentinelStore.getState();
    expect(after.triagePending).toHaveLength(0);
    expect(after.rfActive).toBe(true);
    expect(after.rfVersion).toBe(1);
    expect(after.lastModelUpdate?.fpr_after).toBe(0.05);
  });
});
