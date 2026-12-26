import { create } from "zustand";

import type {
  ActiveTab,
  AlertSummary,
  ConnectionStatus,
  DetectorLiteral,
  DriftEventPayload,
  EngineStateLiteral,
  FeedEvent,
  ModelUpdatePayload,
  RollingMetricsSchema,
  StateSnapshotResponse,
  TickTelemetry,
  TriageEnqueuedPayload,
  TriageItemSchema,
  TriageLabelRecord,
} from "../types/api";

export const MAX_SERIES_POINTS = 250;
const MAX_FEED_EVENTS = 120;
const SOM_SIZE = 12;

function zeroMatrix(): number[][] {
  return Array.from({ length: SOM_SIZE }, () => Array<number>(SOM_SIZE).fill(0));
}

function appendBounded<T>(prev: T[], next: T[], maxLen = MAX_SERIES_POINTS): T[] {
  const merged = next.length > 0 ? [...prev, ...next] : prev;
  return merged.length > maxLen ? merged.slice(merged.length - maxLen) : merged;
}

function buildFeedFromSnapshot(snapshot: StateSnapshotResponse): FeedEvent[] {
  const events: FeedEvent[] = [];
  for (const d of snapshot.recent_drift_events) {
    events.push({
      id: `drift-${d.tick}-${d.created_at}`,
      kind: "drift",
      tick: d.tick,
      title: `Drift detected (${d.detector.toUpperCase()})`,
      detail: `metric=${d.metric_value.toFixed(3)} Δ=${d.magnitude.toFixed(3)} ${d.adaptation_applied ? "· adapted" : ""}`,
      severity: "critical",
      timestamp: d.created_at,
    });
  }
  for (const a of snapshot.recent_alerts.slice(-20)) {
    events.push({
      id: `alert-${a.id}`,
      kind: "alert",
      tick: a.tick,
      title: `Flow #${a.flow_index} flagged`,
      detail: `hybrid=${a.hybrid_score.toFixed(3)} resid=${a.residual_norm.toFixed(2)} BMU(${a.bmu[0]},${a.bmu[1]})`,
      severity: a.hybrid_score >= 0.8 ? "critical" : "warn",
      timestamp: `tick ${a.tick}`,
    });
  }
  return events.sort((a, b) => b.tick - a.tick).slice(0, MAX_FEED_EVENTS);
}

export interface SentinelState {
  activeTab: ActiveTab;
  connectionStatus: ConnectionStatus;
  engineState: EngineStateLiteral;
  speedMs: number;
  detector: DetectorLiteral;
  budgetRatio: number;
  currentTick: number;
  totalTicks: number;
  latestMetrics: RollingMetricsSchema | null;
  uMatrix: number[][];
  bmuHitGrid: number[][];
  bmuAnomalyGrid: number[][];
  recentTicks: TickTelemetry[];
  recentAlerts: AlertSummary[];
  driftEvents: DriftEventPayload[];
  feedEvents: FeedEvent[];
  pendingTriageCount: number;
  rfVersion: number;
  rfActive: boolean;
  labeledCount: number;
  budgetUsedPct: number;
  lastModelUpdate: ModelUpdatePayload | null;
  triagePending: TriageItemSchema[];
  triageHistory: TriageLabelRecord[];
  lastError: string | null;

  setActiveTab: (tab: ActiveTab) => void;
  setConnectionStatus: (status: ConnectionStatus) => void;
  setSpeedMs: (speedMs: number) => void;
  setLastError: (error: string | null) => void;
  applySnapshot: (snapshot: StateSnapshotResponse) => void;
  applyTick: (tick: TickTelemetry) => void;
  applyDriftAlert: (event: DriftEventPayload) => void;
  applyTriageEnqueued: (payload: TriageEnqueuedPayload) => void;
  applyModelUpdated: (payload: ModelUpdatePayload) => void;
  setTriageQueue: (
    pending: TriageItemSchema[],
    history: TriageLabelRecord[],
    meta: {
      labeledCount: number;
      budgetRatio: number;
      budgetUsedPct: number;
      rfVersion: number;
      rfActive: boolean;
    },
  ) => void;
  removePendingTriageItem: (itemId: string) => void;
}

export const useSentinelStore = create<SentinelState>((set) => ({
  activeTab: "monitor",
  connectionStatus: "connecting",
  engineState: "idle",
  speedMs: 400,
  detector: "adwin",
  budgetRatio: 0.01,
  currentTick: 0,
  totalTicks: 0,
  latestMetrics: null,
  uMatrix: zeroMatrix(),
  bmuHitGrid: zeroMatrix(),
  bmuAnomalyGrid: zeroMatrix(),
  recentTicks: [],
  recentAlerts: [],
  driftEvents: [],
  feedEvents: [],
  pendingTriageCount: 0,
  rfVersion: 0,
  rfActive: false,
  labeledCount: 0,
  budgetUsedPct: 0,
  lastModelUpdate: null,
  triagePending: [],
  triageHistory: [],
  lastError: null,

  setActiveTab: (activeTab) => set({ activeTab }),
  setConnectionStatus: (connectionStatus) => set({ connectionStatus }),
  setSpeedMs: (speedMs) => set({ speedMs: Math.max(100, Math.min(3000, Math.round(speedMs))) }),
  setLastError: (lastError) => set({ lastError }),

  applySnapshot: (snapshot) =>
    set({
      engineState: snapshot.engine_state,
      speedMs: snapshot.speed_ms,
      detector: snapshot.detector,
      budgetRatio: snapshot.budget_ratio,
      currentTick: snapshot.current_tick,
      totalTicks: snapshot.total_ticks,
      latestMetrics: snapshot.latest_metrics,
      uMatrix: snapshot.u_matrix,
      bmuHitGrid: snapshot.bmu_hit_grid,
      bmuAnomalyGrid: snapshot.bmu_anomaly_grid,
      recentTicks: snapshot.recent_ticks.slice(-MAX_SERIES_POINTS),
      recentAlerts: snapshot.recent_alerts.slice(-MAX_SERIES_POINTS),
      driftEvents: snapshot.recent_drift_events.slice(-MAX_SERIES_POINTS),
      feedEvents: buildFeedFromSnapshot(snapshot),
      pendingTriageCount: snapshot.pending_triage_count,
      rfVersion: snapshot.rf_version,
      rfActive: snapshot.latest_metrics?.rf_active ?? false,
      labeledCount: snapshot.labeled_count,
      budgetUsedPct: snapshot.budget_used_pct,
      lastError: snapshot.last_error ?? null,
      ...(snapshot.current_tick === 0
        ? { triagePending: [], triageHistory: [], lastModelUpdate: null }
        : {}),
    }),

  applyTick: (tick) =>
    set((state) => {
      const nextTicks = appendBounded(state.recentTicks, [tick]);
      const nextAlerts = appendBounded(state.recentAlerts, tick.alerts);
      const newFeed: FeedEvent[] = tick.alerts.slice(0, 2).map((a) => ({
        id: `alert-${a.id}`,
        kind: "alert",
        tick: a.tick,
        title: `Flow #${a.flow_index} flagged`,
        detail: `hybrid=${a.hybrid_score.toFixed(3)} resid=${a.residual_norm.toFixed(2)} BMU(${a.bmu[0]},${a.bmu[1]})`,
        severity: a.hybrid_score >= 0.8 ? "critical" : "warn",
        timestamp: `tick ${a.tick}`,
      }));
      return {
        currentTick: tick.tick,
        latestMetrics: tick.metrics,
        uMatrix: tick.u_matrix,
        bmuHitGrid: tick.bmu_hit_grid,
        bmuAnomalyGrid: tick.bmu_anomaly_grid,
        recentTicks: nextTicks,
        recentAlerts: nextAlerts,
        pendingTriageCount: tick.metrics.pending_count,
        rfVersion: tick.metrics.rf_version,
        rfActive: tick.metrics.rf_active,
        labeledCount: tick.metrics.labeled_count,
        budgetUsedPct: Number((tick.metrics.budget_utilization * 100).toFixed(2)),
        feedEvents: [...newFeed, ...state.feedEvents].slice(0, MAX_FEED_EVENTS),
      };
    }),

  applyDriftAlert: (event) =>
    set((state) => {
      const feedItem: FeedEvent = {
        id: `drift-${event.tick}-${event.created_at}`,
        kind: "drift",
        tick: event.tick,
        title: `Drift detected (${event.detector.toUpperCase()})`,
        detail: `metric=${event.metric_value.toFixed(3)} Δ=${event.magnitude.toFixed(3)} ${event.adaptation_applied ? "· adapted" : ""}`,
        severity: "critical",
        timestamp: event.created_at,
      };
      return {
        driftEvents: appendBounded(state.driftEvents, [event]),
        feedEvents: [feedItem, ...state.feedEvents].slice(0, MAX_FEED_EVENTS),
      };
    }),

  applyTriageEnqueued: (payload) =>
    set((state) => {
      const existingIds = new Set(state.triagePending.map((item) => item.id));
      const fresh = payload.items.filter((item) => !existingIds.has(item.id));
      if (fresh.length === 0) return state;
      const merged = [...fresh, ...state.triagePending]
        .sort((a, b) => b.uncertainty - a.uncertainty)
        .slice(0, 200);
      return {
        triagePending: merged,
        pendingTriageCount: Math.max(state.pendingTriageCount, merged.length),
      };
    }),

  applyModelUpdated: (payload) =>
    set((state) => {
      const remaining = state.triagePending.filter((item) => item.id !== payload.item_id);
      const feedItem: FeedEvent = {
        id: `model-${payload.item_id}-v${payload.rf_version}`,
        kind: "model",
        tick: state.currentTick,
        title: `Model updated (v${payload.rf_version})`,
        detail: `${payload.item_id} → ${payload.label} | FPR ${(payload.fpr_before * 100).toFixed(2)}% → ${(payload.fpr_after * 100).toFixed(2)}%`,
        severity: "info",
        timestamp: new Date().toISOString(),
      };
      return {
        triagePending: remaining,
        pendingTriageCount: remaining.length,
        rfVersion: payload.rf_version,
        rfActive: payload.rf_active,
        labeledCount: payload.labeled_count,
        lastModelUpdate: payload,
        feedEvents: [feedItem, ...state.feedEvents].slice(0, MAX_FEED_EVENTS),
      };
    }),

  setTriageQueue: (pending, history, meta) =>
    set({
      triagePending: pending,
      triageHistory: history,
      pendingTriageCount: pending.length,
      labeledCount: meta.labeledCount,
      budgetRatio: meta.budgetRatio,
      budgetUsedPct: meta.budgetUsedPct,
      rfVersion: meta.rfVersion,
      rfActive: meta.rfActive,
    }),

  removePendingTriageItem: (itemId) =>
    set((state) => {
      const next = state.triagePending.filter((item) => item.id !== itemId);
      return { triagePending: next, pendingTriageCount: next.length };
    }),
}));
