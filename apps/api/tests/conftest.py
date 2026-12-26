"""Shared pytest fixtures ensuring tests pass on a fresh clone without data/processed/."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.prepare_dataset import prepare_synthetic_unsw  # noqa: E402


@pytest.fixture(scope="session")
def synthetic_parquet_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Generate a deterministic 10,000-row synthetic parquet once per pytest session."""
    tmp_dir = tmp_path_factory.mktemp("sentinel_data")
    out_path = tmp_dir / "unsw_stream_synthetic.parquet"
    return prepare_synthetic_unsw(output_path=out_path, num_rows=10_000, seed=42)
