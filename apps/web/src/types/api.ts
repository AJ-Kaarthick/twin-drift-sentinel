export type DetectorLiteral = "adwin" | "kswin";
export type DriftModeLiteral = "load_surge" | "covariate" | "novel_attack";
export type EngineStateLiteral = "idle" | "running" | "paused" | "completed" | "error";
export type DriftStateLiteral = "stable" | "warning" | "drifting";
export type ConnectionStatus = "connecting" | "connected" | "reconnecting" | "disconnected";
export type ActiveTab = "monitor" | "triage" | "benchmarks";

export interface StreamStartRequest {
  speed_ms: number;
  detector?: DetectorLiteral | null;
  budget_ratio?: number | null;
}

export interface DriftInjectRequest {
  mode: DriftModeLiteral;
  magnitude: number;
  duration_ticks: number;
}

export interface DriftInjectResponse {
  status: string;
  mode: DriftModeLiteral;
  magnitude: number;
  duration_ticks: number;
}

export interface FeatureDeviationItem {
  feature: string;
  residual: number;
}

export interface AlertSummary {
  id: string;
  tick: number;
  flow_index: number;
  hybrid_score: number;
  unsupervised_score: number;
  residual_norm: number;
  dbscan_outlier: boolean;
  bmu: [number, number];
  top_deviations: FeatureDeviationItem[];
}

export interface RollingMetricsSchema {
  rolling_fpr: number;
  anomaly_rate: number;
  alert_count: number;
  total_alerts: number;
  labeled_count: number;
  pending_count: number;
  budget_utilization: number;
  rf_active: boolean;
  rf_version: number;
  latency_ms: number;
}

export interface TickTelemetry {
  tick: number;
  start_index: number;
  end_index: number;
  batch_size: number;
  drift_injected: boolean;
  drift_mode: string | null;
  drift_state: DriftStateLiteral;
  drift_detected: boolean;
  adaptation_applied: boolean;
  adaptation_skipped_reason?: string | null;
  mean_residual_norm: number;
  residual_shift_ratio: number;
  mean_unsupervised_score: number;
  mean_hybrid_score: number;
  dbscan_outlier_count: number;
  metrics: RollingMetricsSchema;
  u_matrix: number[][];
  bmu_hit_grid: number[][];
  bmu_anomaly_grid: number[][];
  alerts: AlertSummary[];
}

export interface DriftEventPayload {
  tick: number;
  detector: string;
  metric_value: number;
  magnitude: number;
  adaptation_applied: boolean;
  adaptation_skipped_reason?: string | null;
  created_at: string;
}

export interface ModelUpdatePayload {
  item_id: string;
  label: "attack" | "normal";
  rf_version: number;
  rf_active: boolean;
  labeled_count: number;
  fpr_before: number;
  fpr_after: number;
  blend_weight: number;
}

export interface StateSnapshotResponse {
  engine_state: EngineStateLiteral;
  speed_ms: number;
  detector: DetectorLiteral;
  budget_ratio: number;
  current_tick: number;
  total_ticks: number;
  latest_metrics: RollingMetricsSchema | null;
  u_matrix: number[][];
  bmu_hit_grid: number[][];
  bmu_anomaly_grid: number[][];
  recent_ticks: TickTelemetry[];
  recent_alerts: AlertSummary[];
  recent_drift_events: DriftEventPayload[];
  pending_triage_count: number;
  rf_version: number;
  labeled_count: number;
  budget_used_pct: number;
  last_error?: string | null;
}

export interface TriageItemSchema {
  id: string;
  tick: number;
  flow_index: number;
  uncertainty: number;
  unsupervised_score: number;
  hybrid_score: number;
  residual_norm: number;
  dbscan_outlier: boolean;
  bmu: [number, number];
  attack_cat: string;
  top_deviations: FeatureDeviationItem[];
}

export interface TriageEnqueuedPayload {
  tick: number;
  items: TriageItemSchema[];
}

export interface TriageLabelRecord {
  id: string;
  tick: number;
  flow_index: number;
  label: string;
  uncertainty: number;
  unsupervised_score: number;
  fpr_before: number | null;
  fpr_after: number | null;
  created_at: string;
}

export interface TriageQueueResponse {
  pending: TriageItemSchema[];
  history: TriageLabelRecord[];
  labeled_count: number;
  budget_ratio: number;
  budget_used_pct: number;
  rf_version: number;
  rf_active: boolean;
}

export interface TriageLabelRequest {
  label: "attack" | "normal";
}

export interface TriageLabelResponse {
  item_id: string;
  label: "attack" | "normal";
  rf_version: number;
  rf_active: boolean;
  labeled_count: number;
  fpr_before: number;
  fpr_after: number;
}

export interface DatasetProfileSchema {
  dataset_rows: number;
  warmup_rows: number;
  stream_rows: number;
  stream_ticks: number;
  attack_ratio: number;
  attack_categories: Record<string, number>;
  drift_injection_tick: number;
}

export interface ModelComparisonRow {
  model: string;
  pr_auc: number;
  overall_fpr: number;
  post_drift_fpr: number;
  precision: number;
  recall: number;
  f1: number;
  drift_detection_delay_ticks: number | null;
  avg_tick_latency_ms: number;
  labels_used: number;
}

export interface DriftComparisonRow {
  scenario: string;
  detector: string;
  drift_detection_delay_ticks: number | null;
  false_drift_alarms_pre_injection: number;
  post_drift_fpr: number;
}

export interface BudgetAblationRow {
  budget_pct: number;
  strategy: string;
  labels_used: number;
  pr_auc: number;
  overall_fpr: number;
  post_drift_fpr: number;
  f1: number;
}

export interface MatchedAblationRow {
  model: string;
  seeds: number;
  pr_auc_mean: number;
  pr_auc_std: number;
  f1_mean: number;
  f1_std: number;
  overall_fpr_mean: number;
  overall_fpr_std: number;
  post_drift_fpr_mean: number;
  post_drift_fpr_std: number;
}

export interface AdaptationAblationRow {
  mode: string;
  enable_adaptation: boolean;
  pr_auc: number;
  overall_fpr: number;
  post_drift_fpr: number;
  late_window_fpr: number;
}

export interface NoInjectionControlRow {
  detector: string;
  control_alarm_ticks: number[];
  alarms_at_or_after_drift_tick: number;
  overall_fpr: number;
}

export interface TwinWarmupR2Schema {
  mean_r2: number;
  per_target: Record<string, number>;
}

export interface BenchmarkSummaryResponse {
  run_id: string;
  created_at: string;
  config: Record<string, unknown>;
  dataset_profile: DatasetProfileSchema;
  model_comparison: ModelComparisonRow[];
  drift_comparison: DriftComparisonRow[];
  budget_ablation: BudgetAblationRow[];
  matched_ablation?: MatchedAblationRow[];
  adaptation_ablation?: AdaptationAblationRow[];
  no_injection_control?: NoInjectionControlRow[];
  twin_warmup_r2?: TwinWarmupR2Schema | null;
  fpr_trajectory: Array<Record<string, number>>;
}

export interface BenchmarkRunRequest {
  max_stream_rows?: number | null;
  drift_tick?: number;
}

export interface BenchmarkRunStatusResponse {
  status: "idle" | "running" | "completed" | "failed";
  job_id: string | null;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
}

export interface FeedEvent {
  id: string;
  kind: "drift" | "model" | "alert";
  tick: number;
  title: string;
  detail: string;
  severity: "info" | "warn" | "critical";
  timestamp: string;
}
