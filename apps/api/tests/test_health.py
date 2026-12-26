"""Health endpoint tests."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from src.config import Settings
from src.main import create_app


def test_health_endpoint(tmp_path: Path) -> None:
    cfg = Settings(
        dataset_path=tmp_path / "missing.parquet",
        db_path=tmp_path / "health.db",
    )
    app = create_app(cfg)

    with TestClient(app) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload == {
        "status": "ok",
        "dataset_ready": False,
        "dataset_rows": 0,
        "db_ready": True,
    }
