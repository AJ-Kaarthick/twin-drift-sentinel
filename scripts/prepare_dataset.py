"""Prepare chronological UNSW-NB15 stream or deterministic synthetic fallback."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "data" / "raw"
PROCESSED_PATH = REPO_ROOT / "data" / "processed" / "unsw_stream.parquet"

DROP_IDENTIFIERS = ("srcip", "dstip", "sport", "dsport")

STREAM_COLUMNS = [
    "stime",
    "proto",
    "service",
    "state",
    "dur",
    "sbytes",
    "dbytes",
    "rate",
    "sttl",
    "dttl",
    "sload",
    "dload",
    "spkts",
    "dpkts",
    "ct_state_ttl",
    "ct_srv_src",
    "ct_srv_dst",
    "attack_cat",
    "label",
]

NUMERIC_COLUMNS = [
    "stime",
    "dur",
    "sbytes",
    "dbytes",
    "rate",
    "sttl",
    "dttl",
    "sload",
    "dload",
    "spkts",
    "dpkts",
    "ct_state_ttl",
    "ct_srv_src",
    "ct_srv_dst",
    "label",
]

DEFAULT_REAL_WINDOW = 40_000
DEFAULT_SYNTHETIC_ROWS = 10_000
DEFAULT_SEED = 42


def _select_chronological_window(df: pd.DataFrame, window_size: int) -> pd.DataFrame:
    """Select a contiguous chronological window containing normal and multiple attacks."""
    if len(df) <= window_size:
        return df.reset_index(drop=True)

    best_start = 0
    best_score = (-1, -1, -1)
    step = max(1, (len(df) - window_size) // 40)

    for start in range(0, len(df) - window_size + 1, step):
        window = df.iloc[start : start + window_size]
        labels = window["label"]
        has_normal = int((labels == 0).any())
        attack_cats = set(window.loc[labels == 1, "attack_cat"].unique())
        # Prefer windows where at least one attack category first appears in the second half.
        midpoint = len(window) // 2
        early_cats = set(window.iloc[:midpoint].loc[lambda s: s["label"] == 1, "attack_cat"])
        late_only_cats = len(attack_cats - early_cats)
        score = (has_normal, int(late_only_cats > 0), len(attack_cats))
        if score > best_score:
            best_score = score
            best_start = start

    return df.iloc[best_start : best_start + window_size].reset_index(drop=True)


def prepare_real_unsw(
    raw_dir: Path = RAW_DIR,
    output_path: Path = PROCESSED_PATH,
    window_size: int = DEFAULT_REAL_WINDOW,
) -> Path:
    """Load, clean, sort chronologically, and window UNSW-NB15_1.csv."""
    data_file = raw_dir / "UNSW-NB15_1.csv"
    features_candidates = (
        raw_dir / "NUSW-NB15_features.csv",
        raw_dir / "UNSW-NB15_features.csv",
    )
    features_file = next((p for p in features_candidates if p.is_file()), None)

    if not data_file.is_file() or features_file is None:
        raise FileNotFoundError(
            f"Missing raw UNSW-NB15 files in {raw_dir}. "
            "Expected UNSW-NB15_1.csv and NUSW-NB15_features.csv "
            "(or UNSW-NB15_features.csv), or run with --synthetic."
        )

    features_df = pd.read_csv(features_file, encoding="ISO-8859-1")
    name_col = next(col for col in features_df.columns if col.strip().lower() == "name")
    col_names = [str(name).strip().lower() for name in features_df[name_col].tolist()]

    df = pd.read_csv(data_file, header=None, names=col_names, low_memory=False)

    # Known UNSW-NB15 quirk cleanup.
    if "attack_cat" in df.columns:
        df["attack_cat"] = (
            df["attack_cat"]
            .astype("string")
            .str.strip()
            .replace({"": pd.NA, "nan": pd.NA, "NaN": pd.NA})
            .fillna("Normal")
            .astype(str)
        )
    else:
        df["attack_cat"] = "Normal"

    if "is_ftp_login" in df.columns:
        ftp_vals = pd.to_numeric(df["is_ftp_login"], errors="coerce").fillna(0)
        df["is_ftp_login"] = ftp_vals.clip(lower=0, upper=1).astype(np.int64)

    for cat_col in ("proto", "service", "state"):
        if cat_col in df.columns:
            df[cat_col] = (
                df[cat_col].astype("string").str.strip().replace({"": "-", "nan": "-"}).fillna("-")
            )
            df[cat_col] = df[cat_col].astype(str)
        else:
            df[cat_col] = "-"

    # Compute rate if absent in raw file.
    if "rate" not in df.columns:
        dur_num = pd.to_numeric(df["dur"], errors="coerce").fillna(0.0)
        spkts_num = pd.to_numeric(df["spkts"], errors="coerce").fillna(0.0)
        dpkts_num = pd.to_numeric(df["dpkts"], errors="coerce").fillna(0.0)
        df["rate"] = (spkts_num + dpkts_num) / dur_num.clip(lower=1e-6)

    # Drop raw IP/port identifiers while retaining stime for chronological ordering.
    df = df.drop(columns=[c for c in DROP_IDENTIFIERS if c in df.columns], errors="ignore")

    for num_col in NUMERIC_COLUMNS:
        if num_col not in df.columns:
            df[num_col] = 0.0
        df[num_col] = pd.to_numeric(df[num_col], errors="coerce")

    df = df.dropna(subset=["stime"])
    for num_col in NUMERIC_COLUMNS:
        if num_col == "label":
            df[num_col] = df[num_col].fillna(0).clip(lower=0, upper=1).astype(np.int64)
        elif num_col in {"sbytes", "dbytes", "sttl", "dttl", "spkts", "dpkts",
                         "ct_state_ttl", "ct_srv_src", "ct_srv_dst"}:
            df[num_col] = df[num_col].fillna(0).clip(lower=0).astype(np.int64)
        else:
            df[num_col] = df[num_col].fillna(0.0).clip(lower=0.0).astype(np.float64)

    df = df[STREAM_COLUMNS].sort_values("stime", kind="mergesort").reset_index(drop=True)
    window_df = _select_chronological_window(df, window_size=window_size)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    window_df.to_parquet(output_path, index=False)
    return output_path


def prepare_synthetic_unsw(
    output_path: Path = PROCESSED_PATH,
    num_rows: int = DEFAULT_SYNTHETIC_ROWS,
    seed: int = DEFAULT_SEED,
) -> Path:
    """Generate a deterministic chronological synthetic dataset matching UNSW schema."""
    rng = np.random.default_rng(seed)
    idx = np.arange(num_rows, dtype=np.float64)

    # Monotonic timestamps (~1 flow every 2 seconds across ~5.5 hours).
    base_time = 1_421_927_414.0
    deltas = rng.integers(1, 4, size=num_rows).astype(np.float64)
    stime = base_time + np.cumsum(deltas)

    # Smooth diurnal load envelope + gradual late-stream drift.
    phase = 2.0 * np.pi * idx / max(num_rows, 1)
    diurnal = 1.0 + 0.35 * np.sin(phase)
    drift_mask = idx >= int(0.65 * num_rows)
    ramp = (idx - 0.65 * num_rows) / (0.35 * num_rows)
    drift_factor = np.where(drift_mask, 1.0 + 0.45 * ramp, 1.0)
    load_env = diurnal * drift_factor

    proto_choices = np.array(["tcp", "udp", "icmp", "arp"])
    service_choices = np.array(["-", "http", "dns", "smtp", "ftp", "ssh"])
    state_choices = np.array(["FIN", "CON", "INT", "REQ", "RST"])

    proto = rng.choice(proto_choices, size=num_rows, p=[0.62, 0.28, 0.07, 0.03])
    service = rng.choice(service_choices, size=num_rows, p=[0.42, 0.24, 0.16, 0.08, 0.05, 0.05])
    state = rng.choice(state_choices, size=num_rows, p=[0.45, 0.25, 0.18, 0.07, 0.05])

    sttl = rng.choice(
        np.array([31, 62, 64, 128, 254], dtype=np.int64),
        size=num_rows,
        p=[0.28, 0.24, 0.18, 0.10, 0.20],
    )
    dttl = rng.choice(
        np.array([29, 60, 64, 252], dtype=np.int64),
        size=num_rows,
        p=[0.35, 0.25, 0.20, 0.20],
    )
    ct_state_ttl = rng.choice(
        np.array([0, 1, 2, 3, 6], dtype=np.int64),
        size=num_rows,
        p=[0.42, 0.28, 0.15, 0.10, 0.05],
    )
    ct_srv_src_raw = np.round(rng.poisson(lam=4.5, size=num_rows) * diurnal)
    ct_srv_src = np.clip(ct_srv_src_raw, 1, 60).astype(np.int64)
    ct_srv_dst_raw = np.round(rng.poisson(lam=4.2, size=num_rows) * diurnal)
    ct_srv_dst = np.clip(ct_srv_dst_raw, 1, 60).astype(np.int64)

    # Correlate normal telemetry in log-space with context features (+ noise) so the
    # Behavioral Twin learns a meaningful baseline (R^2 > 0.5).
    ctx_sig = (
        0.008 * (sttl - 64.0)
        + 0.006 * (dttl - 60.0)
        - 0.18 * ct_state_ttl
        + 0.22 * (ct_srv_src - 4.5)
        + 0.18 * (ct_srv_dst - 4.2)
    )
    proto_eff = np.select(
        [proto == "tcp", proto == "udp", proto == "icmp"],
        [0.45, -0.25, -0.65],
        default=-0.4,
    )
    service_eff = np.select(
        [service == "http", service == "dns", service == "smtp", service == "ftp"],
        [0.55, -0.45, 0.25, 0.35],
        default=0.0,
    )
    base_lat = ctx_sig + proto_eff + service_eff

    dur = np.clip(
        np.exp(-0.7 + 0.42 * base_lat + rng.normal(0.0, 0.28, size=num_rows)) * load_env,
        1e-4,
        60.0,
    )
    spkts_raw = np.round(
        np.exp(2.3 + 0.55 * base_lat + rng.normal(0.0, 0.25, size=num_rows)) * load_env
    )
    spkts = np.clip(spkts_raw, 1, 5000).astype(np.int64)
    dpkts_raw = np.round(
        np.exp(2.1 + 0.50 * base_lat + rng.normal(0.0, 0.28, size=num_rows)) * load_env
    )
    dpkts = np.clip(dpkts_raw, 0, 5000).astype(np.int64)
    sbytes_raw = np.round(
        spkts * np.exp(4.9 + 0.25 * base_lat + rng.normal(0.0, 0.18, size=num_rows))
    )
    sbytes = np.clip(sbytes_raw, 40, 2_000_000).astype(np.int64)
    dbytes_raw = np.round(
        dpkts * np.exp(4.8 + 0.22 * base_lat + rng.normal(0.0, 0.20, size=num_rows))
    )
    dbytes = np.clip(dbytes_raw, 0, 2_000_000).astype(np.int64)
    rate = (spkts + dpkts) / np.clip(dur, 1e-4, None)
    sload = (sbytes * 8.0) / np.clip(dur, 1e-4, None)
    dload = (dbytes * 8.0) / np.clip(dur, 1e-4, None)

    attack_cat = np.full(num_rows, "Normal", dtype=object)
    label = np.zeros(num_rows, dtype=np.int64)

    # Mid-stream anomaly bursts (Generic & Exploits).
    mid_range = np.arange(int(0.42 * num_rows), int(0.65 * num_rows))
    mid_anoms = rng.choice(mid_range, size=260, replace=False)
    for pos in mid_anoms:
        cat = "Generic" if rng.random() < 0.6 else "Exploits"
        attack_cat[pos] = cat
        label[pos] = 1
        sbytes[pos] = int(sbytes[pos] * rng.uniform(5.0, 12.0))
        spkts[pos] = int(spkts[pos] * rng.uniform(4.0, 9.0))
        rate[pos] = float((spkts[pos] + dpkts[pos]) / max(dur[pos], 1e-4))
        sload[pos] = float((sbytes[pos] * 8.0) / max(dur[pos], 1e-4))
        sttl[pos] = 254
        ct_state_ttl[pos] = 2

    # Late-stream novel anomaly regime (DoS & Reconnaissance) after drift begins.
    late_start = int(0.75 * num_rows)
    late_end = int(0.95 * num_rows)
    late_anoms = rng.choice(np.arange(late_start, late_end), size=520, replace=False)
    for pos in late_anoms:
        cat = "DoS" if rng.random() < 0.65 else "Reconnaissance"
        attack_cat[pos] = cat
        label[pos] = 1
        dur[pos] = float(max(0.005, dur[pos] * 0.15))
        spkts[pos] = int(max(40, spkts[pos] * rng.uniform(8.0, 18.0)))
        sbytes[pos] = int(max(6000, sbytes[pos] * rng.uniform(8.0, 20.0)))
        rate[pos] = float((spkts[pos] + dpkts[pos]) / max(dur[pos], 1e-4))
        sload[pos] = float((sbytes[pos] * 8.0) / max(dur[pos], 1e-4))
        dttl[pos] = 0
        ct_state_ttl[pos] = 6
        ct_srv_src[pos] = int(min(60, ct_srv_src[pos] + rng.integers(10, 25)))
        ct_srv_dst[pos] = int(min(60, ct_srv_dst[pos] + rng.integers(10, 25)))

    df = pd.DataFrame(
        {
            "stime": stime,
            "proto": proto,
            "service": service,
            "state": state,
            "dur": dur,
            "sbytes": sbytes,
            "dbytes": dbytes,
            "rate": rate,
            "sttl": sttl,
            "dttl": dttl,
            "sload": sload,
            "dload": dload,
            "spkts": spkts,
            "dpkts": dpkts,
            "ct_state_ttl": ct_state_ttl,
            "ct_srv_src": ct_srv_src,
            "ct_srv_dst": ct_srv_dst,
            "attack_cat": attack_cat.astype(str),
            "label": label,
        }
    )[STREAM_COLUMNS]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(output_path, index=False)
    return output_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare chronological UNSW-NB15 dataset.")
    parser.add_argument(
        "--synthetic",
        action="store_true",
        help="Generate deterministic 10,000-row synthetic stream instead of reading raw CSVs.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=PROCESSED_PATH,
        help="Destination parquet path (default: data/processed/unsw_stream.parquet).",
    )
    args = parser.parse_args()

    if args.synthetic:
        out = prepare_synthetic_unsw(output_path=args.output)
        print(f"Generated synthetic chronological dataset at {out}")
    else:
        out = prepare_real_unsw(output_path=args.output)
        print(f"Prepared real UNSW-NB15 chronological dataset at {out}")


if __name__ == "__main__":
    main()
