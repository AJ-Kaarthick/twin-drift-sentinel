"""Application configuration loaded via pydantic-settings."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Runtime configuration for Twin-Drift Sentinel API."""

    model_config = SettingsConfigDict(
        env_prefix="SENTINEL_",
        env_file=".env",
        extra="ignore",
    )

    dataset_path: Path = REPO_ROOT / "data" / "processed" / "unsw_stream.parquet"
    db_path: Path = REPO_ROOT / "data" / "sentinel.db"
    warmup_rows: int = 4000
    batch_size: int = 50
    label_budget_ratio: float = 0.01
    dbscan_window_size: int = 500


settings = Settings()
