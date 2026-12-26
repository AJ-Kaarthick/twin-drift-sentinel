# Twin-Drift Sentinel

**Twin-Grounded, Drift-Aware Hybrid Anomaly Detection & ML Observability Console** — built with **FastAPI**, **React + TypeScript**, **Apache ECharts**, **scikit-learn**, **MiniSom**, **River**, and **SQLite (WAL)**.

Replays chronological network flow streams (`UNSW-NB15`, 40,000 rows) through a decoupled 4-stage ML pipeline:
1. **Behavioral Digital Twin** (`Ridge` expected-state baseline + signed residual explainability)
2. **Topology Stage** (`PCA` → `12×12 MiniSom` U-Matrix → bounded sliding-window `DBSCAN`)
3. **Drift Detection & Adaptation** (`ADWIN` / `KSWIN` on unbounded residual norms with smooth adaptation)
4. **1% Active Learning** (strict token-bucket uncertainty sampling + live `RandomForest` refinement)

> See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the Mermaid pipeline diagram, anti-leakage guarantees, and engineering trade-offs.

---

## Showcase

> Screenshots will be added under `docs/screenshots/`:

| Live Monitor (Stream + 12×12 SOM + Drift Gauge) | Analyst Triage Queue (1% Active Learning) | Offline Benchmarks & FPR Trajectory |
| :---: | :---: | :---: |
| ![Live Monitor](docs/screenshots/live-monitor.png) | ![Triage Queue](docs/screenshots/triage-queue.png) | ![Benchmarks](docs/screenshots/benchmarks.png) |

---

## Real UNSW-NB15 Benchmark Results

Evaluated strictly chronologically with zero future leakage (`bench-20261226T113316Z`):
- **Dataset**: 40,000 rows (`4,000` warmup / `36,000` stream = `720` ticks of 50 flows)
- **Attack ratio**: `14.78%` (`Normal`: 34,089, `Exploits`: 1,842, `Fuzzers`: 1,566, `DoS`: 593, `Generic`: 540, `Backdoors`: 471, `Analysis`: 464, `Reconnaissance`: 377, `Shellcode`: 50, `Worms`: 8)
- **Standardized drift**: `load_surge` injected at tick `120` (`magnitude=2.5`, `duration=25` ticks)

### Core Model Comparison
| Model | PR-AUC | Overall FPR | Post-Drift FPR | Precision | Recall | F1 | Drift Delay | Latency (ms) | Labels |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `isolation_forest` | 0.8496 | 0.1006 | 0.0924 | 0.6400 | 0.9566 | 0.7669 | — | 14.906 | 0 |
| `static_dbscan` | 0.6932 | 0.0707 | 0.3147 | 0.6618 | 0.7402 | 0.6988 | — | 8.682 | 0 |
| `hybrid_unsupervised` | 0.6035 | 0.2796 | 0.3147 | 0.3803 | 0.9178 | 0.5377 | 23 | 26.322 | 0 |
| **`hybrid_active_1pct`** | **0.8940** | **0.0404** | **0.0913** | **0.8132** | **0.9413** | **0.8725** | **23** | **42.915** | **360** |

### Drift Detector Comparison (ADWIN vs. KSWIN)
| Scenario | Detector | Drift Delay (ticks) | False Alarms Pre-Drift | Post-Drift FPR |
| --- | --- | ---: | ---: | ---: |
| `load_surge` | `adwin` | 23 | 0 | 0.3147 |
| `load_surge` | `kswin` | 9 | 0 | 0.2745 |
| `covariate` | `adwin` | 4 | 0 | 0.6984 |
| `covariate` | `kswin` | 9 | 0 | 0.6989 |

### Label Budget & Sampling Ablation (0.5%, 1.0%, 2.0%)
| Budget (%) | Strategy | Labels Used | PR-AUC | Overall FPR | Post-Drift FPR | F1 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 0.5% | `uncertainty` | 180 | 0.8657 | 0.0532 | 0.0652 | 0.8361 |
| 0.5% | `random` | 180 | 0.7866 | 0.0768 | 0.1516 | 0.7087 |
| 1.0% | `uncertainty` | 360 | 0.8940 | 0.0404 | 0.0913 | 0.8725 |
| 1.0% | `random` | 360 | 0.9133 | 0.0630 | 0.1223 | 0.8177 |
| 2.0% | `uncertainty` | 720 | 0.9207 | 0.0315 | 0.0636 | 0.9077 |
| 2.0% | `random` | 720 | 0.9272 | 0.0313 | 0.0120 | 0.8479 |

---

## Quickstart

### 1. Install Dependencies
```bash
make install
```

### 2. Prepare Dataset
```bash
# Real UNSW-NB15 (place UNSW-NB15_1.csv + NUSW-NB15_features.csv in data/raw/)
make prepare-data

# Or deterministic 10,000-row synthetic chronological stream
make prepare-synthetic
```

### 3. Run Offline Benchmarks (optional, generates `benchmarks/results/latest.json` + SQLite record)
```bash
make benchmark
```

### 4. Start API & Frontend
```bash
# Terminal 1 — FastAPI backend (http://127.0.0.1:8000)
make dev-api

# Terminal 2 — React + Vite dashboard (http://localhost:5173)
make dev-web
```

### 5. Run Checks & Tests
```bash
make test-api   # pytest + ruff check
make test-web   # tsc --noEmit + vite build
```

---

## Keyboard Shortcuts (Triage Queue Tab)
- **`A`** — Confirm Attack on the top pending card
- **`N`** — Mark Normal on the top pending card

## Project Structure
```text
apps/api/src/engine/   # Pure Python ML core (zero FastAPI imports)
apps/api/src/runtime/  # ReplayWorker thread, SSE pub/sub, SQLite WAL store
apps/api/src/api/      # FastAPI REST + SSE routers (/api/v1)
apps/api/src/schemas/  # Strict Pydantic v2 API contracts
apps/web/src/          # React + TypeScript + Zustand + ECharts Canvas UI
benchmarks/            # Static baselines, metrics, and ablation runner
scripts/               # Chronological UNSW-NB15 & synthetic data preparation
docs/                  # ARCHITECTURE.md, DEVLOG.md, screenshots/
```

See [CHANGELOG.md](CHANGELOG.md) and [docs/DEVLOG.md](docs/DEVLOG.md) for release notes and phase-by-phase engineering history.
