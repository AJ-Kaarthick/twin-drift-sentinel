# Twin-Drift Sentinel — Development Log

## Phase 0 — Monorepo Scaffolding, Persistence, and Chronological Data Pipeline

### Completed
- Created monorepo layout:
  - `apps/api/src/{api,schemas,engine,runtime}` with decoupled ML engine (`apps/api/src/engine/` has zero FastAPI imports).
  - `apps/api/tests/` for anti-leakage, persistence, and health checks.
  - `apps/web/` with Vite + React + TypeScript (strict mode) + Tailwind CSS + selective `echarts/core` imports + Zustand + Lucide icons.
  - `benchmarks/results/`, `data/raw/`, `data/processed/`, `scripts/`, `docs/`.
- Added root `.gitignore` and `Makefile` (`install`, `prepare-data`, `prepare-synthetic`, `test-api`, `test-web`, `dev-api`, `dev-web`).
- Implemented `apps/api/src/config.py` using `pydantic-settings`.
- Implemented `apps/api/src/runtime/store.py` (`SentinelStore`) with SQLite WAL mode and tables `triage_labels`, `drift_events`, and `benchmark_runs`.
- Implemented minimal FastAPI app (`apps/api/src/main.py`) with lifespan initialization and `GET /api/v1/health`.
- Implemented `scripts/prepare_dataset.py` supporting real UNSW-NB15 cleaning/windowing and deterministic `--synthetic` 10,000-row chronological generation.
- Implemented `apps/api/src/engine/preprocessor.py` (`ChronologicalPreprocessor`) with monotonic timestamp enforcement and strict warmup-only fitting separating context and telemetry features.
- Added Phase 0 verification tests: `test_anti_leakage.py`, `test_store.py`, and `test_health.py`.

## Phase 1 — Pure Python ML Core (`apps/api/src/engine/`)

### Completed
- Updated `scripts/prepare_dataset.py` to accept either `NUSW-NB15_features.csv` or `UNSW-NB15_features.csv`.
- Implemented decoupled ML modules (zero FastAPI imports, strict warmup-only fitting, ground-truth labels strictly isolated to post-hoc telemetry):
  - `behavioral_twin.py` (`BehavioralTwin`): multi-output `Ridge(alpha=1.0)` baseline, residuals/norms, top-k signed feature deviations, smooth coefficient/intercept adaptation (`blend_alpha=0.35`).
  - `topology_stage.py` (`TopologyStage`): warmup-fit `StandardScaler` + `PCA(n_components=min(8, D))` + `MiniSom(12x12)` U-Matrix + auto-calibrated sliding-window `DBSCAN` (`deque(maxlen=500)`) + robust sigmoid-calibrated `[0, 1]` unsupervised scores + lightweight normal adaptation.
  - `drift_detector.py` (`DriftDetector`): `river.drift.ADWIN` (with `clock=1` for tick-level responsiveness) and `KSWIN`, bounded baseline window (`deque(maxlen=50)`), configurable cooldown (default 5 ticks), typed `DriftUpdate`.
  - `active_learner.py` (`ActiveLearner`): strict fractional token-bucket budget (`1%`), `uncertainty` / `random` sampling strategies, cold-to-warm `RandomForestClassifier` transition (`>= 10` mixed labels), versioned hybrid blending (`w = min(0.65, labeled_count / 40)`).
  - `drift_injector.py` (`DriftInjector`): stateful `load_surge`, `covariate`, and `novel_attack` batch perturbations on non-mutating copies.
  - `pipeline.py` (`TwinHybridEngine`): unified orchestrator driving warmup, streaming ticks, unbounded `mean_residual_norm` drift monitoring (preventing sigmoid saturation before ADWIN/KSWIN), bounded unsupervised adaptation buffers, and rolling post-hoc metrics.
- Added comprehensive Phase 1 test suite (`test_behavioral_twin.py`, `test_topology_stage.py`, `test_drift_detector.py`, `test_active_learning.py`, `test_pipeline.py`).

### Verification
- `ruff check --config apps/api/pyproject.toml apps/api/src apps/api/tests scripts`: **All checks passed!**
- `pytest -v -s apps/api/tests`: **14 passed in 5.49s**
- Performance smoke test (110 ticks, 50-row batches): **median 11.31 ms/tick**, **p95 12.87 ms/tick**, **peak RSS 327.8 MB**.
- Verified zero `fastapi` imports inside `apps/api/src/engine/`.

## Phase 2 — Offline Benchmark & Ablation Harness (`benchmarks/`)

### Completed
- Implemented static warmup-only baselines in `benchmarks/baselines.py`:
  - `IsolationForestBaseline` (100 trees, warmup-only quantile score scaling to `[0, 1]`).
  - `StaticDBSCANBaseline` (warmup PCA + 90th-percentile 5-NN `eps` calibration + static nearest-core distance normalized by `eps`).
- Implemented evaluation metrics in `benchmarks/metrics.py` (`compute_pr_auc`, `compute_fpr`, `compute_precision_recall_f1`, `compute_post_drift_fpr`, `compute_drift_detection_delay`).
- Implemented reproducible CLI `benchmarks/run_benchmarks.py` with honest budgeted analyst labeling, live progress logging, optional `--workers` parallelism (`ProcessPoolExecutor`), JSON export (`benchmarks/results/latest.json`), and SQLite persistence (`--persist-db`).
- Added `benchmark` target to `Makefile` and updated `test-api` ruff path to include `benchmarks`.
- Added `apps/api/tests/test_benchmarks.py` verifying anti-leakage on static baselines, metric edge cases, and end-to-end JSON schema.

### Verification (Real 40,000-row UNSW-NB15 Stream, Run `bench-20261226T113316Z`)
- `ruff check --config apps/api/pyproject.toml apps/api/src apps/api/tests scripts benchmarks`: **All checks passed!**
- `pytest -v apps/api/tests`: **17 passed in 7.79s**.
- `make benchmark` (3m40s, 4 workers):
  - `isolation_forest`: PR-AUC `0.8496`, Overall FPR `0.1006`, Post-Drift FPR `0.0924`, F1 `0.7669`.
  - `static_dbscan`: PR-AUC `0.6932`, Overall FPR `0.0707`, Post-Drift FPR `0.3147`, F1 `0.6988`.
  - `hybrid_unsupervised` (0 labels): PR-AUC `0.6035`, Overall FPR `0.2796`, Post-Drift FPR `0.3147`, F1 `0.5377`, Drift Delay `23` ticks.
  - `hybrid_active_1pct` (360 labels): PR-AUC `0.8940`, Overall FPR `0.0404`, Post-Drift FPR `0.0913`, F1 `0.8725`, Drift Delay `23` ticks.
  - Zero false drift alarms pre-injection across all ADWIN and KSWIN runs (`load_surge`: KSWIN delay `9`, ADWIN delay `23`; `covariate`: ADWIN delay `4`, KSWIN delay `9`).
  - Artifact saved to `benchmarks/results/latest.json` and persisted to `data/sentinel.db`.

## Phase 3 — FastAPI Runtime, SSE Streaming Engine, and REST Contracts

### Completed
- Added `estimate_recent_fpr()` helper on `TwinHybridEngine` (post-hoc only, bounded `deque(maxlen=10)`) to measure real `fpr_before` / `fpr_after` on analyst label submissions.
- Created strict Pydantic v2 schemas in `apps/api/src/schemas/`:
  - `stream.py` (`StreamStartRequest` with `[100, 3000]` `speed_ms` clamping, `DriftInjectRequest`, `AlertSummary`, `TickTelemetry`, `DriftEventPayload`, `ModelUpdatePayload`, `StateSnapshotResponse`).
  - `triage.py` (`FeatureDeviationSchema`, `TriageItemSchema`, `TriageLabelRecord`, `TriageQueueResponse`, `TriageLabelRequest`, `TriageLabelResponse`).
  - `benchmarks.py` (`BenchmarkSummaryResponse`, `BenchmarkRunRequest`, `BenchmarkRunStatusResponse`).
- Implemented `apps/api/src/runtime/replay_worker.py` (`ReplayWorker`): single dedicated daemon worker thread decoupling ML inference from FastAPI's event loop, bounded `deque(maxlen=250)` ring buffers, per-subscriber `asyncio.Queue(maxsize=64)` dropping oldest on backpressure, automatic SQLite persistence for drift events and triage labels, clean `reset()` preserving `benchmark_runs`.
- Implemented routers in `apps/api/src/api/` (`routes_stream.py`, `routes_triage.py`, `routes_benchmarks.py` with non-blocking `BenchmarkJobManager`) and mounted them under `/api/v1` in `apps/api/src/main.py` with CORS for `localhost:5173` / `127.0.0.1:5173`.
- Added `apps/api/tests/test_api.py` covering snapshot hydration, stream start/pause, responsive `/health`, drift injection, SSE `snapshot` + live `tick` frames, triage labeling + SQLite persistence + `404` on unknown IDs, benchmark summary/status, and `reset` preservation.

### Verification
- `ruff check --config apps/api/pyproject.toml apps/api/src apps/api/tests scripts benchmarks`: **All checks passed!**
- `pytest -v apps/api/tests`: **19 passed in 10.08s**.
- Live `TestClient` smoke test against real 40,000-row UNSW-NB15 dataset + `data/sentinel.db`: `/api/v1/health`, `/api/v1/state/snapshot`, and `/api/v1/benchmarks/summary` all returned `200 OK` with real metadata (`total_ticks=720`, `u_matrix_shape=[12, 12]`, `run_id=bench-20261226T113316Z`).

## Phase 4 — React + TypeScript + Apache ECharts Observability Frontend (`apps/web/`)

### Completed
- Matched all backend Pydantic v2 contracts verbatim in `apps/web/src/types/api.ts` and built typed REST client `apps/web/src/lib/api.ts` (supports Vite dev proxy `/api` and optional `VITE_API_BASE_URL`).
- Registered selective `echarts/core` modules with the Canvas renderer in `apps/web/src/lib/echarts.ts` and split `echarts` & `vendor` manual chunks in `apps/web/vite.config.ts`.
- Built Zustand store `apps/web/src/store/useSentinelStore.ts` with strictly bounded `250`-point rolling buffers and pure event reducers, plus single shared app-shell SSE hook `apps/web/src/hooks/useSentinelStream.ts` (`snapshot`, `tick`, `drift_alert`, `triage_enqueued`, `model_updated`, auto-reconnect, clean unmount).
- Built UI shell and all 3 tabs (zero per-tick ECharts animation, `renderer: "canvas"`):
  - `HeaderBar.tsx`: live connection/engine badge, Start/Pause/Reset, speed slider `[100, 3000]` ms, `Inject Traffic Drift` popover (`mode`, `magnitude`, `duration_ticks`), navigation tabs with pending triage badge.
  - `LiveMonitorTab.tsx` + `DriftStreamChart.tsx` + `SomTopologyHeatmap.tsx`: 6-KPI strip, 250-tick residual/anomaly line chart with vertical drift `markLine` markers, interactive `12x12` U-Matrix heatmap with cell BMU hit labels & tooltips, scrollable event/alert feed.
  - `TriageQueueTab.tsx`: live FPR impact banner (`fpr_before` → `fpr_after`), pending cards with signed `FeatureDeviation` bar charts, one-click `Confirm Attack` / `Mark Normal` with loading states & `404` handling, verdict history log.
  - `BenchmarksTab.tsx`: model comparison bar chart, budget ablation F1 curve, full metrics table with highlighted F1 winner row, drift detector & ablation tables, `Re-run Benchmarks` button handling `409 Conflict` & polling `/benchmarks/status`.
- Added Vitest + React Testing Library suite (`store.test.ts`, `triage.test.tsx`, `benchmarks.test.tsx`).

### Verification
- `cd apps/web && npx tsc --noEmit`: **0 errors**.
- `cd apps/web && npm test -- --run`: **3 test files, 6 tests passed in 2.47s**.
- `cd apps/web && npm run build`: **built in 6.48s** (`index.js` 48.68 kB, `vendor.js` 150.59 kB, `echarts.js` 564.01 kB, `index.css` 30.68 kB).

## Phase 5 — Final Audit, UI Polish, Documentation & CI

### Completed
- **UI Polish (`apps/web/`)**:
  - Fixed Tab 1 legend collision in `DriftStreamChart.tsx` (centered legend above plot, `grid.top: 52`, `nameGap: 12`, right axis label `Residual`).
  - Registered `GaugeChart` in `src/lib/echarts.ts` and added `DriftStatusGauge.tsx` on Tab 1 showing live drift index (0–100%), emerald/amber/rose zones, active detector, and cooldown state.
  - Added full-width `FprTrajectoryChart` in `BenchmarksTab.tsx` rendering `fpr_trajectory` across `isolation_forest`, `static_dbscan`, and `hybrid_active_1pct` with dashed `markLine` at `drift_injection_tick`.
  - Added `A` (`Confirm Attack`) and `N` (`Mark Normal`) keyboard shortcuts (ignoring form inputs) and `[A]` / `[N]` keycap hints on the top pending card in `TriageQueueTab.tsx`.
  - Added `apps/web/public/favicon.svg` linked in `index.html`.
  - Expanded Vitest coverage for `A`/`N` shortcuts and `FprTrajectoryChart` rendering.
- **Backend Hygiene (`apps/api/`)**:
  - Set `asyncio_default_fixture_loop_scope = "function"` and targeted Starlette/httpx `filterwarnings` in `apps/api/pyproject.toml` so `pytest` finishes with 0 warnings.
  - Verified field-by-field parity between `apps/api/src/schemas/` and `apps/web/src/types/api.ts`.
- **Docs & CI**:
  - Created `docs/ARCHITECTURE.md`, recruiter-ready `README.md` (with verbatim UNSW-NB15 benchmark tables), `CHANGELOG.md` (`v1.0.0`), `docs/screenshots/.gitkeep`, and `.github/workflows/ci.yml`.

## UI Redesign — Daylight Scientific Instrument (`apps/web/`)

### Completed
- Replaced the dark-navy UI with a warm alabaster/porcelain **Daylight Scientific Instrument** theme (`#F5F2EB` canvas, `#FFFEFB` porcelain cards, `#E5DFD3` hairlines, `#1A1F2E` fountain-pen indigo ink, `#4756B8` indigo, `#B87A1E` antique brass, `#227A5E` botanical sage, `#C23E58` muted rose-crimson).
- Added Google Fonts (`Plus Jakarta Sans`, `Newsreader`, `JetBrains Mono`) and updated `apps/web/public/favicon.svg` to match the bespoke wave/topology header crest.
- Redesigned `HeaderBar.tsx` into a 3-zone frosted-porcelain command bar with a segmented pill tab track, and added `GuidedDemoRibbon.tsx` with auto-completing walkthrough pills (`1. Start Stream` → `4. Review Benchmarks`).
- Re-themed **Live Monitor** into an asymmetric precision bento with unified porcelain telemetry strip, daylight `DriftStreamChart` (with empty-state prompt), semicircular `DriftStatusGauge`, painterly `12×12` `SomTopologyHeatmap` (ivory → periwinkle → wisteria → brass → crimson with automatic text contrast), and `Live Telemetry & Drift Ledger`.
- Rebuilt **Triage Queue** as a two-column analyst desk with centered **diverging residual deviation bars** (`Observed − Expected`), soft indigo focus ring on the top card, `[A]`/`[N]` shortcuts, and sticky impact + SQLite verdict history sidebar.
- Rebuilt **Model Benchmarks** as an editorial scientific report with `Newsreader` headline KPIs, full-width `FprTrajectoryChart` (with `markArea` post-drift highlight band), rounded grouped comparison bars, smooth ablation curves, and botanical-sage winner row highlight.
- Zero changes made to `apps/api/`, `benchmarks/`, or `scripts/`.

## Theme System — Daylight / Obsidian Scientific Instrument (`apps/web/`)

### Completed
- Added semantic CSS custom properties in `apps/web/src/index.css` for `:root` (**Daylight Scientific Instrument**) and `[data-theme="dark"]` (**Obsidian Scientific Instrument** warm charcoal/graphite `#111216`/`#181A20`, ivory ink `#EFECE6`, refined indigo/brass/sage/rose accents).
- Added `apps/web/src/hooks/useTheme.ts` (`useThemeStore` + `useTheme`) defaulting to `"light"`, safely persisting `"sentinel-theme"` in `localStorage`, and syncing `data-theme` on `document.documentElement`.
- Added Sun/Moon toggle pill button (`aria-label="Toggle color theme"`) in `HeaderBar.tsx`.
- Added `apps/web/src/lib/chartTheme.ts` and wired full reactive ECharts re-theming across all 5 charts (`DriftStreamChart`, `DriftStatusGauge`, `SomTopologyHeatmap` with dark obsidian ramp, `ModelComparisonChart`, `BudgetAblationChart`, and `FprTrajectoryChart`).
- Fixed `post-drift window` label overlap in `BenchmarksTab.tsx` by placing it at `position: "insideBottom"` inside the shaded `markArea` away from `Drift t120`.
- Refined `GuidedDemoRibbon.tsx` pills with subtle circular progress checkboxes so they support navigation cleanly without competing with the header nav bar.
- Added `apps/web/src/test/theme.test.tsx` verifying `data-theme` toggling and `localStorage` persistence.
- Zero changes made to `apps/api/`, `benchmarks/`, or `scripts/`.

## Pre-Release Audit Bug-Fix Pass

### Fixed
- **ML Core (`apps/api/src/engine/` & `scripts/prepare_dataset.py`)**:
  - Added unsupervised escape hatch (`unsup_escape_threshold=0.85`) in `ActiveLearner.score_hybrid()` and `TwinHybridEngine` alert flagging so RF cannot silence extreme unseen anomalies.
  - Aligned `TopologyStage._calibrate_eps()` sample size to `self.dbscan_window_size` (`500`) instead of `1000`.
  - Unified default `alert_threshold = 0.5` across `TwinHybridEngine`, `ReplayWorker`, and `benchmarks/run_benchmarks.py`.
  - Added chronological 80/20 warmup-only out-of-sample $R^2$ (`warmup_r2_per_target`, `warmup_mean_r2`) to `BehavioralTwin` and `TwinHybridEngine`; correlated synthetic telemetry with context features in `scripts/prepare_dataset.py --synthetic` (`warmup_mean_r2 > 0.5`).
  - Made `estimate_recent_fpr()` strictly out-of-sample by excluding already-labeled `item_ids`.
  - Guarded drift adaptation against pure attack bursts (`min_normal_adapt_count=15`, recording `adaptation_skipped_reason="insufficient_low_score_flows"`).
  - Computed `top_deviations` for top `10` ranked alerts (plus any escape-hatch hits) and implemented lowest-uncertainty eviction when the `200`-item triage queue is full.
- **Backend Runtime & Concurrency (`replay_worker.py`, `routes_stream.py`, `schemas/stream.py`, `Makefile`)**:
  - Added `"error"` to `engine_state` and `last_error` to `StateSnapshotResponse`; wrapped worker tick loop in `try/except` to transition cleanly and broadcast `"snapshot"`.
  - Acquired `self._lock` before clearing `_run_event` in `pause()` and `reset()` to eliminate start/pause race.
  - Broadcast `"snapshot"` immediately on stream completion (`"completed"`).
  - Called `store.reset_session()` on `ReplayWorker.initialize()` (preserving `benchmark_runs`) so stale history cannot desync from cold RF.
  - Added `--timeout-graceful-shutdown 2` to `Makefile` `dev-api`, pushed `None` sentinel to SSE queues on `shutdown()`, and watermarked `snapshot_tick` in `routes_stream.py` to avoid duplicate ticks.
  - Added `residual_shift_ratio` (`mean_residual_norm / warmup_residual_mean`) to `TickTelemetry`.
- **Frontend (`apps/web/src/`)**:
  - Updated `DriftStatusGauge.tsx` to display real `residual_shift_ratio` (`0–4×` scale, *"Mean Twin Residual vs. Warmup Baseline"*).
  - Locked `selectedItemId` stably in `TriageQueueTab.tsx` against live SSE prepends/reorders and ignored `event.repeat` on `A`/`N`.
  - Surfaced `"error"` and `"completed"` pills in `HeaderBar.tsx` and synced `snapshot.last_error` in `useSentinelStore.ts`.
- **Regression & Fresh-Clone Tests**:
  - Added `apps/api/tests/conftest.py` so `pytest` passes on a fresh clone without `data/processed/unsw_stream.parquet`.
  - Added tests for unseen-attack escape hatch, queue-cap eviction, pure-attack adaptation guard, `ReplayWorker` pause/error/completion state machine, `selectedItemId` stability + key repeat, and `useSentinelStream` lifecycle.

## Honest Benchmark & Ablation Upgrade

### Completed
- Added explicit `enable_adaptation: bool = True` to `TwinHybridEngine` and column-name `exclude_features` / `include_only_features` masks to `ChronologicalPreprocessor`, `TwinHybridEngine`, and `IsolationForestBaseline`.
- Upgraded `benchmarks/run_benchmarks.py` with:
  - **Matched 1% Active-Learning & TTL Shortcut Ablation** (3 seeds: `42, 43, 44`; mean ± std) comparing `hybrid_active_1pct`, `iforest_active_1pct_raw`, `hybrid_active_1pct_no_ttl`, `iforest_active_1pct_no_ttl`, and `iforest_active_1pct_ttl_only`.
  - **Adaptation On vs. Off Ablation** (0 labels, `load_surge`, recording `late_window_fpr` over `t+20..t+100`).
  - **No-Injection Control** (`adwin` & `kswin` on unperturbed stream).
  - **Behavioral Twin Warmup OOS $R^2$** (`mean_r2` + `per_target`).
  - Repo-relative `data_path` normalization (zero `/home/` paths in `benchmarks/results/latest.json`).
- Routed runtime UI-triggered benchmark runs (`POST /api/v1/benchmarks/run`) to gitignored `data/runtime_benchmark.json` instead of overwriting `benchmarks/results/latest.json`.
- Updated `apps/api/src/schemas/benchmarks.py`, `apps/web/src/types/api.ts`, and `apps/web/src/components/BenchmarksTab.tsx` (both Light & Dark themes) to surface the matched ablation table and 3-column diagnostics strip.

### Verification (Real 40,000-row UNSW-NB15 Stream, Run `bench-20261226T193018Z`)
- `ruff check --config apps/api/pyproject.toml apps/api/src apps/api/tests scripts benchmarks`: **All checks passed!**
- `pytest -v apps/api/tests`: **24 passed in 20.18s (0 warnings)**.
- `cd apps/web && npx tsc --noEmit && npm test -- --run && npm run build`: **0 errors, 5 test files / 10 tests passed, clean Vite build**.
- `make benchmark` (9m49s, 4 workers):
  - Behavioral Twin Warmup OOS $R^2$: **mean `0.6777`** (`sbytes: 0.7994`, `spkts: 0.7760`, `dpkts: 0.7656`, `dbytes: 0.7530`, `dload: 0.6722`, `rate: 0.6057`, `sload: 0.5443`, `dur: 0.5056`).
  - Matched 1% & TTL Shortcut (3-seed mean F1): `iforest_active_1pct_ttl_only` **`0.9336 ± 0.0012`**, `iforest_active_1pct_raw` **`0.9067 ± 0.0040`**, `iforest_active_1pct_no_ttl` **`0.8607 ± 0.0083`**, `hybrid_active_1pct_no_ttl` **`0.7815 ± 0.0049`**, `hybrid_active_1pct` **`0.7532 ± 0.0034`**.
  - Adaptation On vs. Off (`load_surge`, 0 labels): `adaptation_on` late-window FPR `0.2564` vs. `adaptation_off` `0.1672`.
  - No-Injection Control: `adwin` `[314, 571]`, `kswin` `[134, 279, 467, 579, 654, 704]`.
  - `grep -c "/home/" benchmarks/results/latest.json`: **`0`**.

## Pass 3 — Release Hygiene & Honest Documentation Sync (`v1.0.0`)

### Completed
- Aligned versions to `1.0.0` across `apps/api/pyproject.toml`, `apps/api/src/main.py`, and `apps/web/package.json`.
- Rewrote `README.md` with verbatim Pass 2 UNSW-NB15 results (`bench-20261226T193018Z`), explicit evaluation scope/window/TTL disclosures, 3-seed matched 1% ablation table, Adaptation On vs. Off, No-Injection Control, Behavioral Twin warmup OOS $R^2$, and honest empirical findings.
- Synced `docs/ARCHITECTURE.md` and finalized `CHANGELOG.md` for `v1.0.0` (removed stale `0.8725` claims and overstated zero-leakage/adaptation wording).
- Zero ML, runtime, benchmark calculation, or UI component files modified.
