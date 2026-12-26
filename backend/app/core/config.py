"""Konfiguration ausschließlich über Umgebungsvariablen (.env). Keine Geheimnisse im Code."""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://cpt:cpt@127.0.0.1:5432/cpt"
    base_currency: str = "EUR"
    timezone: str = "Europe/Berlin"
    allowed_origins: str = "http://localhost:5173,http://localhost:8080"
    session_hours: int = 12
    cookie_secure: bool = False
    scheduler_enabled: bool = True

    # Erste von drei Sperren für Echtgeld: ohne diesen Schalter ist Modus B nicht aktivierbar.
    allow_live_mode: bool = False

    # Marktdaten
    binance_enabled: bool = True
    kraken_enabled: bool = True
    ecb_enabled: bool = True
    tiingo_api_key: SecretStr | None = None
    fred_api_key: SecretStr | None = None
    # Inoffizielle Schnittstelle, nur Research: Daten daraus sind nie live-tauglich.
    yahoo_research_enabled: bool = False
    # Termine künftiger Quartalszahlen (US-Aktien und SAP), ein Abruf pro Tag
    alpha_vantage_api_key: SecretStr | None = None
    # SEC verlangt eine Kontaktangabe im User-Agent; ohne diese Angabe bleibt EDGAR aus.
    sec_user_agent: str | None = None

    # Broker (Zugangsdaten liegen in TWS/Gateway bzw. im MT5-Terminal, nie hier)
    ibkr_enabled: bool = False
    ibkr_host: str = "127.0.0.1"
    ibkr_port: int = 4002
    ibkr_client_id: int = 71
    ibkr_account: str | None = None
    mt5_enabled: bool = False

    # KI-Sprachmodell (optional; ohne Schlüssel arbeitet alles regelbasiert)
    anthropic_api_key: SecretStr | None = None
    ki_model: str = "claude-opus-5-6"

    # Benachrichtigung
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str | None = None
    notify_email: str | None = None
    notify_webhook_url: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
