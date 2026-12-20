from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    spectra_data_dir: Path = Path("./data")

    # NASA Earthdata: bearer token (preferred) or username/password
    earthdata_token: str | None = Field(None, validation_alias=AliasChoices("EARTHDATA_TOKEN", "EARTH_DATA_TOKEN"))
    earthdata_username: str | None = None
    earthdata_password: str | None = None

    # LLM: DeepSeek served from a Modal web endpoint (OpenAI-compatible), or DeepSeek's own API
    llm_base_url: str | None = Field(None, validation_alias=AliasChoices("LLM_BASE_URL", "DEEPSEEK_BASE_URL"))
    llm_model: str = Field("deepseek-chat", validation_alias=AliasChoices("LLM_MODEL", "DEEPSEEK_MODEL"))
    llm_api_key: str | None = Field(None, validation_alias=AliasChoices("LLM_API_KEY", "DEEPSEEK_API_KEY"))
    # token budget per call (reasoning tokens count against it) and how many characters of engine facts the model sees;
    # the deployed model accepts a 1M-token context, so these are our limits, not the model's
    llm_max_tokens: int = 16384
    llm_facts_chars: int = 60000
    llm_effort_plan: str = "low"       # planner (JSON plan); "medium" took 47 s per plan on the Modal deployment, "low" about 4 s
    llm_effort_report: str = "high"    # district brief
    llm_effort_chat: str = "low"       # chat routing and replies: kept low so answers arrive in seconds
    modal_key: str | None = None
    modal_secret: str | None = None
    modal_affinity_key: str | None = Field(None, validation_alias=AliasChoices("MODAL_ROUTING_AFFINITY_KEY", "MODAL_AFFINITY_KEY"))

    # Supabase
    # Prefer the IPv4 pooler: the free-tier direct host (db.<ref>.supabase.co) is IPv6-only.
    # Transaction-mode URLs (:6543) are switched to session mode (:5432) so LangGraph's
    # checkpointer can use prepared statements.
    supabase_db_url: str | None = Field(
        None, validation_alias=AliasChoices("SUPABASE_DB_URL", "SUPABASE_TRANSACTION_POOLER_STRING", "SUPABASE_DIRECT_CONNECTION_STRING")
    )
    supabase_url: str | None = None

    # continuous monitoring and email alerts (any SMTP server; a Gmail account works with an app password)
    monitor_enabled: bool = True
    monitor_interval_h: float = 6.0
    monitor_max_new: int = 2
    alert_crop_min_ha: float = 5.0
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = Field(None, validation_alias=AliasChoices("SMTP_USERNAME", "SMTP_USER"))
    smtp_password: str | None = None
    alert_email_to: str | None = Field(None, validation_alias=AliasChoices("ALERT_EMAIL_TO", "SMTP_TO_EMAIL"))  # default: the from address
    alert_email_from: str | None = Field(None, validation_alias=AliasChoices("SMTP_FROM_EMAIL", "ALERT_EMAIL_FROM"))

    # memory guard rails for 6 GB laptops
    max_cached_scenes: int = 3
    ingest_row_block: int = 64

    # True when only the transaction pooler (:6543) answers: no prepared statements then
    supabase_transaction_mode: bool = False

    def model_post_init(self, _ctx) -> None:
        if self.supabase_db_url and "pooler.supabase.com:6543" in self.supabase_db_url:
            self.supabase_db_url = self.supabase_db_url.replace(":6543/", ":5432/")
        # Some networks (venue Wi-Fi) block port 5432. Probe once; if only 6543 answers, use transaction mode.
        if self.supabase_db_url and "pooler.supabase.com:5432" in self.supabase_db_url:
            import re
            import socket

            host = re.search(r"@([^:/]+):5432", self.supabase_db_url)

            def _open(port: int) -> bool:
                try:
                    socket.create_connection((host[1], port), timeout=3).close()
                    return True
                except OSError:
                    return False

            if host and not _open(5432) and _open(6543):
                self.supabase_db_url = self.supabase_db_url.replace(":5432/", ":6543/")
                self.supabase_transaction_mode = True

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
