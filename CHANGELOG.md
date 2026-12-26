# Changelog

All notable changes to **Twin-Drift Sentinel** are documented in this file.

## [1.0.0] — 2026-12-27

### Added
- **Chronological Pipeline & Persistence (`apps/api/src/runtime/`, `scripts/`)**:
  - Monorepo scaffold with strict typing (Pydantic v2 + TypeScript strict mode), SQLite WAL repository (`SentinelStore`), `ChronologicalPreprocessor` with warmup-only fitting and column-name feature masks (`exclude_features` / `include_only_features`), and UNSW-NB15 / correlated synthetic data preparation scripts (`warmup_mean_r2 > 0.5`).
- **Decoupled Pure Python ML Core (`apps/api/src/engine/`)**:
  - `BehavioralTwin`: multi-output `Ridge(alpha=1.0)` baseline with chronological 80/20 warmup OOS $R^2$ (`0.6777` mean on UNSW-NB15), signed residual deviations, and smooth adaptation (`blend_alpha=0.35`).
  - `TopologyStage`: warmup-fit `PCA`, `12×12 MiniSom` U-Matrix, and `500`-point density-aligned sliding-window `DBSCAN`.
  - `DriftDetector`: selectable River `ADWIN` / `KSWIN` on unbounded `mean_residual_norm` with cooldown control.
  - `ActiveLearner`: strict 1% token-bucket budget, `uncertainty`/`random` sampling, lowest-uncertainty eviction at queue cap (`200`), online `RandomForest` refinement, and unsupervised escape hatch (`unsup_escape_threshold=0.85`).
  - `TwinHybridEngine`: unified orchestrator with explicit `enable_adaptation` toggle, pure-attack-burst adaptation guard (`min_normal_adapt_count=15`), out-of-sample `estimate_recent_fpr()`, `residual_shift_ratio`, and top-10 alert explanations.
- **FastAPI Runtime & SSE Streaming (`apps/api/src/api/`)**:
  - Dedicated `ReplayWorker` thread with atomic `pause()`/`reset()` locking, `"error"` state handling, completion `"snapshot"` broadcast, startup session reset (preserving `benchmark_runs`), graceful `None` sentinel SSE shutdown (`--timeout-graceful-shutdown 2`), `snapshot_tick` watermarking, and bounded `maxlen=250` ring buffers.
  - Runtime benchmark re-runs write to gitignored `data/runtime_benchmark.json` without overwriting `benchmarks/results/latest.json`.
- **Honest Benchmark & Ablation Harness (`benchmarks/`)**:
  - Real 40,000-row UNSW-NB15 report (`bench-20261226T193018Z`, zero `/home/` paths): Core Model Comparison, 3-seed Matched 1% Active-Learning & TTL Shortcut Ablation, Adaptation On vs. Off (`late_window_fpr`), No-Injection Control (`ADWIN` vs. `KSWIN`), and Behavioral Twin warmup OOS $R^2$.
- **Daylight / Obsidian Scientific Instrument UI (`apps/web/`)**:
  - Light (Daylight alabaster/porcelain) and Dark (Obsidian graphite/ivory) theme system with reactive ECharts Canvas re-theming across all 5 visualizations (`DriftStreamChart`, `DriftStatusGauge` showing real `residual_shift_ratio`, `SomTopologyHeatmap`, `ModelComparisonChart`, `BudgetAblationChart`, `FprTrajectoryChart` with post-drift `markArea`), `GuidedDemoRibbon`, diverging residual bars, stable `selectedItemId` focus locking, `[A]`/`[N]` shortcuts (ignoring key repeat), Matched 1% & TTL table, and 3-column honest diagnostics strip.
- **CI, Tests & Documentation**:
  - Fresh-clone-independent pytest suite (`24 passed`, 0 warnings via `conftest.py`), Vitest suite (`5 files / 10 tests passed`), `ruff`, `tsc --noEmit`, Vite chunk splitting, GitHub Actions CI (`.github/workflows/ci.yml`), `README.md`, and `docs/ARCHITECTURE.md`.
