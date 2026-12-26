# Twin-Drift Sentinel — Architecture Guide

Twin-Drift Sentinel is a full-stack ML observability system for **streaming network anomaly detection under concept drift**, combining a **Behavioral Digital Twin**, **topology-aware unsupervised scoring**, **online drift detection & adaptation**, and **1%-budget human-in-the-loop active learning**.

## End-to-End Streaming Pipeline

```mermaid
flowchart LR
    A["UNSW-NB15 Stream\n(Chronological Parquet)"] --> B["ChronologicalPreprocessor\n(Warmup-Only Fit)"]
    B --> C["Behavioral Twin\n(Multi-Output Ridge)"]
    C -->|"Residuals + Telemetry"| D["Topology Stage\n(PCA → 12x12 MiniSom →\nWindowed DBSCAN)"]
    C -->|"Unbounded mean_residual_norm"| E["Drift Detector\n(ADWIN / KSWIN + Cooldown)"]
    E -->|"drift_detected=True"| C
    E -->|"drift_detected=True"| D
    D -->|"PCA, QE, U-Matrix,\nOutlier, Unsup Score"| F["1% Token-Bucket\nActive Learner + RF"]
    F -->|"Hybrid Score + Alerts"| G["ReplayWorker Thread\n(Bounded Ring Buffers)"]
    G -->|"SQLite WAL"| H["SentinelStore\n(data/sentinel.db)"]
    G -->|"SSE /api/v1/stream/events"| I["React + TypeScript +\nApache ECharts (Canvas)"]
    I -->|"POST /triage/{id}/label"| F
```

## Conceptual Framing

### Behavioral Digital Twin (vs. Packet-Level Simulator)
The **Behavioral Digital Twin** (`apps/api/src/engine/behavioral_twin.py`) is *not* a synthetic packet simulator. It is a lightweight **expected-state baseline predictor** (multi-output `Ridge(alpha=1.0)`) trained strictly on the initial chronological warmup slice:
- **Context input (`X`)**: protocol, service, state (one-hot), TTLs (`sttl`, `dttl`), and connection density counts (`ct_state_ttl`, `ct_srv_src`, `ct_srv_dst`).
- **Telemetry target (`Y`)**: log-scaled flow dynamics (`dur`, `sbytes`, `dbytes`, `rate`, `sload`, `dload`, `spkts`, `dpkts`).
- **Residual signal**: `Y - Y_hat`. High L2 residual norms reveal *which exact telemetry dimensions* violated normal context expectations, powering the analyst deviation breakdown in Tab 2.
- **Smooth adaptation**: when drift triggers, a temporary Ridge model is fit on recent low-score flows and smoothly blended (`(1 - α) * old + α * new`, `α = 0.35`) to eliminate benign shift false positives without catastrophic forgetting.

### Strict Anti-Leakage Guarantees
- All scalers, one-hot encoders, Ridge weights, PCA axes, MiniSom prototypes, DBSCAN `eps` calibrations (90th percentile of 5-NN distances), and unsupervised score normalizers fit **exclusively on `[0 : warmup_rows]`**.
- `ChronologicalPreprocessor.load_parquet()` raises `ValueError` if timestamps (`stime`) are non-monotonic.
- Ground-truth `label` columns are isolated solely for post-hoc rolling evaluation metrics and honest budgeted analyst triage — verified by `test_anti_leakage.py` (bit-for-bit scaler equality under extreme future outliers) and `test_pipeline.py` (identical unsupervised scores when flipping all future ground-truth labels).

## Key Engineering Decisions

| Decision | Rationale |
| --- | --- |
| **Unbounded `mean_residual_norm` for ADWIN/KSWIN** | Feeding sigmoid-squashed `[0, 1]` unsupervised scores into `ADWIN` saturates near `1.0` during strong covariate shifts, hiding variance/magnitude changes and delaying detection. Unbounded residual norms trigger cleanly with zero pre-drift false alarms (ADWIN delay `4` ticks on `covariate`, KSWIN delay `9` ticks on `load_surge`). |
| **Bounded Sliding-Window DBSCAN (`maxlen=500`)** | Full-history DBSCAN grows quadratically in CPU and RAM. Clustering only a bounded `deque(maxlen=500)` of recent PCA embeddings keeps per-tick latency ~`11–26 ms` (CPU-friendly on dual-core hardware) and memory flat indefinitely. |
| **Single `ReplayWorker` Thread + SSE + Bounded Ring Buffers** | ML inference runs in one dedicated daemon thread so FastAPI's async event loop stays responsive (`/health`, `/stream/pause`, `/triage/{id}/label`). **SSE** (`text/event-stream`) matches our unidirectional server→client telemetry stream with native browser reconnection and zero WebSocket complexity. Server ring buffers cap at `maxlen=250`, and per-subscriber `asyncio.Queue(maxsize=64)` drops the oldest event on backpressure so slow tabs cannot leak RAM. |
| **SQLite WAL Persistence (`SentinelStore`)** | Zero-ops local persistence with concurrent read/write safety (`PRAGMA journal_mode=WAL;`). `POST /api/v1/stream/reset` clears session tables (`triage_labels`, `drift_events`) while preserving `benchmark_runs` history. |
| **Decoupled `apps/api/src/engine/`** | Zero FastAPI imports inside `engine/`. The entire ML core runs identically in unit tests, offline benchmarks (`benchmarks/`), and the live API runtime. |
| **ECharts Canvas Renderer + Chunk Splitting** | All charts use selective `echarts/core` imports with `renderer: "canvas"` and `animation: false` for smooth live SSE updates. Vite manual chunks isolate `index` (`~55 kB`), `vendor` (`~151 kB`), and `echarts` (`~574 kB`) for optimal caching. |
