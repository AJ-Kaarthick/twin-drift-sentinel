# Twin-Drift Sentinel — Architecture Guide

Twin-Drift Sentinel is a full-stack **streaming ML observability and evaluation workbench** combining a **multi-output Ridge Behavioral Digital Twin**, **topology-aware unsupervised scoring**, **online drift monitoring**, and **1%-budget human-in-the-loop active learning**.

## End-to-End Streaming Pipeline

```mermaid
flowchart LR
    A["UNSW-NB15 Stream\n(Chronological Parquet)"] --> B["ChronologicalPreprocessor\n(Warmup-Only Fit)"]
    B --> C["Behavioral Twin\n(Multi-Output Ridge, R²=0.678)"]
    C -->|"Residuals + Telemetry"| D["Topology Stage\n(PCA → 12×12 MiniSom →\nWindowed DBSCAN)"]
    C -->|"Unbounded mean_residual_norm"| E["Drift Detector\n(ADWIN / KSWIN + Cooldown)"]
    E -->|"drift_detected=True\n(guarded by ≥15 low-score flows)"| C
    E -->|"drift_detected=True"| D
    D -->|"PCA, QE, U-Matrix,\nOutlier, Unsup Score"| F["1% Token-Bucket\nActive Learner + RF\n(Escape Hatch ≥ 0.85)"]
    F -->|"Hybrid Score + Alerts"| G["ReplayWorker Thread\n(Bounded Ring Buffers)"]
    G -->|"SQLite WAL"| H["SentinelStore\n(data/sentinel.db)"]
    G -->|"SSE /api/v1/stream/events"| I["React + TypeScript +\nApache ECharts (Canvas)"]
    I -->|"POST /triage/{id}/label"| F
```

## Conceptual Framing

### Behavioral Digital Twin (vs. Packet-Level Simulator)
The **Behavioral Digital Twin** (`apps/api/src/engine/behavioral_twin.py`) is *not* a packet simulator. It is a lightweight **multi-output Ridge regression (`alpha=1.0`)** expected-state baseline predictor trained strictly on the initial chronological warmup slice:
- **Context input (`X`)**: protocol, service, state (one-hot), TTLs (`sttl`, `dttl`), and connection density counts (`ct_state_ttl`, `ct_srv_src`, `ct_srv_dst`).
- **Telemetry target (`Y`)**: log-scaled flow dynamics (`dur`, `sbytes`, `dbytes`, `rate`, `sload`, `dload`, `spkts`, `dpkts`).
- **Measured baseline quality**: chronological 80/20 out-of-sample $R^2$ computed strictly inside warmup (`warmup_mean_r2 = 0.6777`, ranging from `0.5056` for `dur` to `0.7994` for `sbytes` on UNSW-NB15).
- **Residual explainability**: `Y - Y_hat` identifies which exact telemetry features violated context expectations (`top_deviations` computed for the top 10 ranked alerts and any escape-hatch hits).
- **Guarded adaptation**: when drift triggers and `enable_adaptation=True`, adaptation requires at least `min_normal_adapt_count=15` buffered low-score flows (`unsupervised_score < 0.45`) to avoid poisoning on pure attack bursts. When skipped, the engine records `adaptation_skipped_reason="insufficient_low_score_flows"`. On short transient 25-tick `load_surge` perturbations, blind unsupervised adaptation can adapt *into* the surge and produce rebound false positives (`25.64%` late-window FPR vs. `16.72%` with adaptation off).

### Warmup-Only Fitting & Score-Before-Label Evaluation
- All scalers, one-hot encoders, Ridge weights, PCA axes, MiniSom prototypes, `500`-point DBSCAN `eps` calibrations (90th percentile of 5-NN distances), and robust score normalizers fit **exclusively on `[0 : warmup_rows]`**.
- `ChronologicalPreprocessor.load_parquet()` raises `ValueError` if timestamps (`stime`) are non-monotonic.
- Every post-warmup batch is scored *before* any analyst label is revealed to the `ActiveLearner`. Out-of-sample `fpr_before → fpr_after` excludes all previously labeled `item_id`s.
- **Disclosures:** `scripts/prepare_dataset.py` selects a contiguous `40,000`-row UNSW-NB15 window with `14.78%` attack density (vs. ~3% in raw file 1) to exercise multi-class recall. The synthetic `load_surge` stress test multiplies `label == 0` flows only to isolate benign false-positive pressure.

## Key Engineering Decisions

| Decision | Rationale |
| --- | --- |
| **Unsupervised Escape Hatch (`unsup_escape_threshold = 0.85`)** | Without a floor, a `RandomForest` at weight `0.65` predicting `0.0` on a novel attack caps `hybrid_score` at `0.35`, silencing extreme unsupervised alerts. Preserving `max(blended, unsup)` when `unsup >= 0.85` protects novel-attack recall (`93.8%`) at an explicit precision trade-off (`62.3%`). |
| **Unbounded `mean_residual_norm` for ADWIN/KSWIN** | Sigmoid-squashed `[0, 1]` scores saturate near `1.0` during strong shifts and hide variance changes. Unbounded residual norms give cleaner drift signaling; on the unperturbed control stream, `ADWIN` fired only at `[314, 571]` while `KSWIN` fired 6 times starting at `134`. |
| **Honest `residual_shift_ratio` Gauge** | Tab 1's gauge displays actual `mean_residual_norm / warmup_residual_mean` on a `0×–4×` scale (`0–1.5×` Nominal, `1.5–2.5×` Elevated, `2.5×+` Severe Shift) instead of clamping a percentage to a state label. |
| **Bounded Sliding-Window DBSCAN (`maxlen=500`)** | Calibration sample size matches sliding-window size (`500`) so density aligns. Observed latencies: `~13–26 ms/tick` unsupervised, `~42 ms/tick` with online RF retrains on a 10th Gen Core i3, `< 330 MB` RSS. |
| **Single `ReplayWorker` Thread + SSE + Bounded Ring Buffers** | Runs ML inference in one dedicated daemon thread so FastAPI stays responsive. Atomic `pause()`/`reset()` locking prevents start/pause races, `try/except` transitions cleanly to `"error"`, completion broadcasts `"snapshot"`, and `shutdown()` sends a `None` sentinel so SSE disconnects cleanly (`--timeout-graceful-shutdown 2`). Server ring buffers cap at `maxlen=250`; subscriber queues cap at `64` (drop-oldest). |
| **Runtime Artifact Isolation** | UI-triggered `POST /api/v1/benchmarks/run` writes to gitignored `data/runtime_benchmark.json` (plus SQLite) rather than overwriting `benchmarks/results/latest.json`. |
| **SQLite WAL Persistence (`SentinelStore`)** | Concurrent read/write safety with zero external database ops. Fresh server startup calls `store.reset_session()` (preserving `benchmark_runs`) so stale triage history never desyncs from a cold RF. |
| **Decoupled `apps/api/src/engine/` & Dual-Theme ECharts UI** | Zero FastAPI imports inside `engine/`. Frontend uses selective `echarts/core` Canvas imports (`animation: false`), CSS-variable **Daylight / Obsidian Scientific Instrument** themes with reactive chart re-theming, and Vite manual chunk splitting (`index ~80 kB`, `vendor ~149 kB`, `echarts ~578 kB`). |
