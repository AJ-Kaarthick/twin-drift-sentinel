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
