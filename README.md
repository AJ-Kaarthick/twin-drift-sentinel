# Twin-Drift Sentinel

**Real-Time Streaming ML Observability & Evaluation Workbench** — built with **FastAPI**, **React + TypeScript**, **Apache ECharts**, **scikit-learn**, **MiniSom**, **River**, and **SQLite (WAL)**.

Replays chronological network flow streams (`UNSW-NB15`, 40,000 rows) through a decoupled 4-stage pipeline:
1. **Behavioral Digital Twin** — multi-output `Ridge(alpha=1.0)` expected-state baseline predictor (warmup OOS $R^2 = 0.678$ on UNSW-NB15) with signed per-feature residual explainability.
2. **Topology Stage** — `PCA` → `12×12 MiniSom` U-Matrix → bounded sliding-window `DBSCAN` (`deque(maxlen=500)`).
3. **Drift Detection & Adaptation** — `ADWIN` / `KSWIN` monitoring unbounded `mean_residual_norm`, guarded adaptation (`min_normal_adapt_count=15`), and cooldown control.
4. **1% Active Learning** — strict token-bucket uncertainty sampling with online `RandomForest` refinement and a high-score unsupervised escape hatch (`>= 0.85`).

Includes a **Daylight / Obsidian Scientific Instrument** dual-theme UI, live SSE streaming, analyst keyboard triage (`[A]` / `[N]`), and a reproducible offline ablation harness.

> See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the Mermaid pipeline diagram, framing, and engineering trade-offs.

---

## Showcase

| Live Monitor (Stream + Drift Gauge + 12×12 SOM) | Analyst Triage Queue (1% Active Learning) | Benchmarks & Honest Ablations |
| :---: | :---: | :---: |
| ![Live Monitor](docs/screenshots/live-monitor.png) | ![Triage Queue](docs/screenshots/triage-queue.png) | ![Benchmarks](docs/screenshots/benchmarks.png) |

---

## Evaluation Scope & Disclosures

- **Warmup-only fitting & score-before-label evaluation:** The first `4,000` chronological rows fit all scalers, one-hot encoders, `Ridge`, `PCA`, `MiniSom`, and the `500`-point `DBSCAN` `eps` calibration. Every post-warmup batch is scored *before* any analyst label is revealed to the `ActiveLearner`. Ground-truth `label` columns are used only for post-hoc evaluation metrics and budgeted analyst labeling.
- **Window selection & synthetic stress testing:** `scripts/prepare_dataset.py` selects a contiguous `40,000`-row UNSW-NB15 window with **`14.78%` attack density** (higher than ~3% across raw file 1) to evaluate multi-class attack recall across 9 categories. The synthetic `load_surge` perturbation scales `label == 0` rows only to isolate benign false-positive stress without altering attack flows.

---

## Real UNSW-NB15 Benchmark Results (`bench-20261226T193018Z`)

- **Dataset:** `40,000` rows (`4,000` warmup / `36,000` stream = `720` ticks × 50 flows), `14.78%` attack ratio (`Normal`: 34,089, `Exploits`: 1,842, `Fuzzers`: 1,566, `DoS`: 593, `Generic`: 540, `Backdoors`: 471, `Analysis`: 464, `Reconnaissance`: 377, `Shellcode`: 50, `Worms`: 8).
- **Standardized drift:** `load_surge` at tick `120` (`magnitude=2.5`, `duration=25` ticks), unified threshold `0.5`.

### Core Model Comparison
| Model | PR-AUC | Overall FPR | Post-Drift FPR | Precision | Recall | F1 | Drift Delay | Latency (ms) | Labels |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `isolation_forest` | 0.8496 | 0.1006 | 0.0924 | 0.6400 | 0.9566 | 0.7669 | — | 14.585 | 0 |
| `static_dbscan` | 0.6588 | 0.0327 | 0.0337 | 0.7846 | 0.6375 | 0.7035 | — | 7.901 | 0 |
| `hybrid_unsupervised` | 0.6046 | 0.2619 | 0.2913 | 0.3874 | 0.8859 | 0.5390 | 23 | 26.047 | 0 |
| `hybrid_active_1pct` | 0.6466 | 0.1060 | 0.1288 | 0.6231 | 0.9377 | 0.7487 | 23 | 41.536 | 360 |

### Matched 1% Active-Learning & TTL Shortcut Ablation (3 Seeds: `42, 43, 44`)
| Model | PR-AUC (mean ± std) | F1 (mean ± std) | Overall FPR | Post-Drift FPR |
| --- | ---: | ---: | ---: | ---: |
| `hybrid_active_1pct` | 0.6612 ± 0.0114 | 0.7532 ± 0.0034 | 0.1029 ± 0.0025 | 0.1241 ± 0.0038 |
| `iforest_active_1pct_raw` | 0.8835 ± 0.0077 | 0.9067 ± 0.0040 | 0.0366 ± 0.0018 | 0.0105 ± 0.0021 |
| `hybrid_active_1pct_no_ttl` | 0.7264 ± 0.0220 | 0.7815 ± 0.0049 | 0.0951 ± 0.0019 | 0.1011 ± 0.0048 |
| `iforest_active_1pct_no_ttl` | 0.7787 ± 0.0085 | 0.8607 ± 0.0083 | 0.0454 ± 0.0029 | 0.0179 ± 0.0016 |
| `iforest_active_1pct_ttl_only` | 0.9064 ± 0.0025 | 0.9336 ± 0.0012 | 0.0266 ± 0.0005 | 0.0113 ± 0.0005 |

### Diagnostics Summary
- **Behavioral Twin Warmup OOS $R^2$:** Mean **`0.6777`** (range `0.5056`–`0.7994`: `sbytes` `0.7994`, `spkts` `0.7760`, `dpkts` `0.7656`, `dbytes` `0.7530`, `dload` `0.6722`, `rate` `0.6057`, `sload` `0.5443`, `dur` `0.5056`).
- **Adaptation On vs. Off (`load_surge`, 0 labels, seed 42):** `adaptation_on` late-window FPR (`t+20..t+100`) **`25.64%`** (`overall 26.19%`) vs. `adaptation_off` **`16.72%`** (`overall 18.91%`).
- **No-Injection Control (0 labels, seed 42, unperturbed stream):** `ADWIN` fired at `[314, 571]` (2 alarms ≥ tick 120, none near tick 120); `KSWIN` fired 6 times `[134, 279, 467, 579, 654, 704]`.

### Key Empirical Findings
- **TTL shortcut dominance:** On this UNSW-NB15 slice, just three TTL fields (`sttl`, `dttl`, `ct_state_ttl`) achieve **F1 `0.9336 ± 0.0012`** under `IForest + 1% RF`, exposing why strong headline scores on UNSW-NB15 must always be audited with no-TTL ablations.
- **Matched baseline & escape-hatch trade-off:** Giving `IsolationForest` the exact same 1% uncertainty `ActiveLearner` outperforms the hybrid pipeline on stationary UNSW-NB15 (`F1 0.9067` vs. `0.7532`), and stripping TTL actually *improves* the hybrid (`F1 0.7815`, `PR-AUC 0.7264`). Keeping the `>= 0.85` unsupervised escape hatch preserves novel-attack recall (`93.8%`) at the cost of precision (`62.3%`).
- **Blind adaptation rebound on transient surges:** Unsupervised adaptation on a short 25-tick `load_surge` drifts the baseline *toward* the spike, producing higher late-window FPR (`25.64%` vs. `16.72%` off) when traffic snaps back to normal.
- **Control-stream validation favors ADWIN:** On the unperturbed stream, `ADWIN` stayed silent around tick 120 (firing only at `[314, 571]`), whereas `KSWIN` triggered at tick `134` even with no injection — confirming the need for no-injection controls when reporting drift detection delays.

---

## Quickstart

```bash
make install           # Python venv + API[dev] + npm dependencies
make prepare-data      # Real UNSW-NB15 (data/raw/UNSW-NB15_1.csv + features CSV)
# OR: make prepare-synthetic   # Correlated 10,000-row deterministic stream

make benchmark         # Full 3-seed ablation suite -> benchmarks/results/latest.json
make dev-api           # FastAPI backend (http://127.0.0.1:8000, graceful shutdown 2s)
make dev-web           # React + Vite dashboard (http://localhost:5173)

make test-api          # pytest (24 tests, fresh-clone independent) + ruff check
make test-web          # tsc --noEmit + vite build
```

### Triage Queue Keyboard Shortcuts
- **`A`** — Confirm Attack on the focused card (ignores key repeat)
- **`N`** — Mark Normal on the focused card (ignores key repeat)

## Project Structure
```text
apps/api/src/engine/   # Pure Python ML core (zero FastAPI imports)
apps/api/src/runtime/  # ReplayWorker thread, SSE pub/sub, SQLite WAL store
apps/api/src/api/      # FastAPI REST + SSE routers (/api/v1)
apps/api/src/schemas/  # Strict Pydantic v2 API contracts
apps/web/src/          # React + TypeScript + Zustand + ECharts Canvas (Light/Dark)
benchmarks/            # Baselines, metrics, and 3-seed matched ablation runner
scripts/               # Chronological UNSW-NB15 & synthetic data preparation
docs/                  # ARCHITECTURE.md, DEVLOG.md, screenshots/
```

See [CHANGELOG.md](CHANGELOG.md) and [docs/DEVLOG.md](docs/DEVLOG.md) for release notes and phase-by-phase engineering history.
