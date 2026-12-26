import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useSentinelStream } from "../hooks/useSentinelStream";
import { useSentinelStore } from "../store/useSentinelStore";

type Listener = (event: MessageEvent<string>) => void;

class MockEventSource {
  static instances: MockEventSource[] = [];
  url: string;
  closed = false;
  listeners: Record<string, Listener[]> = {};

  constructor(url: string) {
    this.url = url;
    MockEventSource.instances.push(this);
  }

  addEventListener(type: string, cb: Listener): void {
    this.listeners[type] = this.listeners[type] ?? [];
    this.listeners[type].push(cb);
  }

  emit(type: string, data: unknown): void {
    const evt = { data: JSON.stringify(data) } as MessageEvent<string>;
    for (const cb of this.listeners[type] ?? []) {
      cb(evt);
    }
  }

  close(): void {
    this.closed = true;
  }
}

describe("useSentinelStream", () => {
  const originalEventSource = globalThis.EventSource;

  beforeEach(() => {
    MockEventSource.instances = [];
    vi.stubGlobal("EventSource", MockEventSource);
    useSentinelStore.setState({
      connectionStatus: "connecting",
      engineState: "idle",
      currentTick: 0,
      recentTicks: [],
      lastError: null,
    });
  });

  afterEach(() => {
    vi.stubGlobal("EventSource", originalEventSource);
  });

  it("subscribes to SSE, applies snapshot/tick, and closes cleanly on unmount", () => {
    const { unmount } = renderHook(() => useSentinelStream());

    expect(MockEventSource.instances).toHaveLength(1);
    const es = MockEventSource.instances[0];
    expect(es.url).toContain("/api/v1/stream/events");

    const grid = Array.from({ length: 12 }, () => Array<number>(12).fill(0));
    act(() => {
      es.emit("snapshot", {
        engine_state: "running",
        speed_ms: 400,
        detector: "adwin",
        budget_ratio: 0.01,
        current_tick: 5,
        total_ticks: 100,
        latest_metrics: null,
        u_matrix: grid,
        bmu_hit_grid: grid,
        bmu_anomaly_grid: grid,
        recent_ticks: [],
        recent_alerts: [],
        recent_drift_events: [],
        pending_triage_count: 0,
        rf_version: 0,
        labeled_count: 0,
        budget_used_pct: 0,
        last_error: null,
      });
    });

    expect(useSentinelStore.getState().engineState).toBe("running");
    expect(useSentinelStore.getState().currentTick).toBe(5);
    expect(useSentinelStore.getState().connectionStatus).toBe("connected");

    act(() => {
      es.emit("tick", {
        tick: 6,
        start_index: 4250,
        end_index: 4300,
        batch_size: 50,
        drift_injected: false,
        drift_mode: null,
        drift_state: "stable",
        drift_detected: false,
        adaptation_applied: false,
        mean_residual_norm: 1.4,
        residual_shift_ratio: 1.15,
        mean_unsupervised_score: 0.2,
        mean_hybrid_score: 0.2,
        dbscan_outlier_count: 0,
        metrics: {
          rolling_fpr: 0.02,
          anomaly_rate: 0.05,
          alert_count: 1,
          total_alerts: 3,
          labeled_count: 0,
          pending_count: 0,
          budget_utilization: 0.5,
          rf_active: false,
          rf_version: 0,
          latency_ms: 12.1,
        },
        u_matrix: grid,
        bmu_hit_grid: grid,
        bmu_anomaly_grid: grid,
        alerts: [],
      });
    });

    expect(useSentinelStore.getState().currentTick).toBe(6);
    expect(useSentinelStore.getState().recentTicks).toHaveLength(1);
    expect(useSentinelStore.getState().recentTicks[0].residual_shift_ratio).toBe(1.15);

    unmount();
    expect(es.closed).toBe(true);
    expect(useSentinelStore.getState().connectionStatus).toBe("disconnected");
  });
});
