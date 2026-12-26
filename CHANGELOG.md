# Changelog

All notable changes to **Twin-Drift Sentinel** are documented in this file.

## [1.0.0] — 2026-12-26

### Added
- **Phase 0 — Foundation & Chronological Pipeline**: Monorepo scaffolding, SQLite WAL persistence (`SentinelStore`), `ChronologicalPreprocessor` with strict warmup-only fitting, UNSW-NB15 & deterministic synthetic data preparation scripts, and anti-leakage tests.
- **Phase 1 — Pure Python ML Core (`apps/api/src/engine/`)**: `BehavioralTwin` (multi-output Ridge + smooth adaptation), `TopologyStage` (PCA + 12×12 MiniSom U-Matrix + bounded sliding-window DBSCAN), `DriftDetector` (River `ADWIN`/`KSWIN` with cooldown), `ActiveLearner` (1% token-bucket uncertainty/random sampling + RF refinement), `DriftInjector`, and `TwinHybridEngine`.
- **Phase 2 — Offline Benchmark & Ablation Harness (`benchmarks/`)**: Static `IsolationForest` and `StaticDBSCAN` warmup-only baselines, PR-AUC/FPR/post-drift FPR/delay metrics, parallel ablation CLI (`make benchmark`), and real 40,000-row UNSW-NB15 report (`hybrid_active_1pct`: F1 `0.8725`, Overall FPR `0.0404`).
- **Phase 3 — FastAPI Runtime & SSE Streaming**: Non-blocking `ReplayWorker` thread with bounded ring buffers (`maxlen=250`), drop-oldest subscriber queues (`maxsize=64`), strict Pydantic v2 contracts, REST & SSE routers under `/api/v1`, SQLite persistence integration, and non-blocking benchmark job runner.
- **Phase 4 — React + TypeScript + Apache ECharts Dashboard (`apps/web/`)**: Single shared SSE hook, Zustand bounded buffers, Live Monitor (`DriftStreamChart`, `SomTopologyHeatmap`, live alert feed), Analyst Triage Queue (`FeatureDeviation` bars, live FPR impact banner, history), and Model Benchmarks tab with Vite manual chunk splitting and Vitest suite.
- **Phase 5 — Polish, Docs & CI**: Fixed Tab 1 legend/axis overlap, added ECharts `DriftStatusGauge`, added full-width `FprTrajectoryChart` with drift marker on Tab 3, added `A`/`N` keyboard shortcuts with keycap hints on Tab 2, added SVG favicon, eliminated pytest deprecation warnings, authored `README.md` and `docs/ARCHITECTURE.md`, and configured GitHub Actions CI (`.github/workflows/ci.yml`).
