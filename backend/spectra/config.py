from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    spectra_data_dir: Path = Path("./data")
    earthdata_username: str | None = None
    earthdata_password: str | None = None
    deepseek_api_key: str | None = None
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-chat"
    supabase_db_url: str | None = None
    supabase_url: str | None = None
    supabase_service_key: str | None = None

    # memory guard rails for 6 GB laptops
    max_cached_scenes: int = 3
    ingest_row_block: int = 64

    @property
    def scenes_dir(self) -> Path:
        p = self.spectra_data_dir / "scenes"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def raw_dir(self) -> Path:
        p = self.spectra_data_dir / "raw"
        p.mkdir(parents=True, exist_ok=True)
        return p


settings = Settings()
