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
