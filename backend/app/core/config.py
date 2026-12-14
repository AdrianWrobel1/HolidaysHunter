from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Countries imported by the scheduler when IMPORT_COUNTRIES is not set.
DEFAULT_IMPORT_COUNTRIES = (
    "Hiszpania,Grecja,Turcja,Egipt,Bułgaria,Chorwacja,Cypr,Tunezja,Albania"
)


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/holidays_hunter"

    # --- Auth (single user) -------------------------------------------------
    # APP_PASSWORD is the only credential. Without it the API stays locked,
    # unless AUTH_DISABLED=true (local development / tests only).
    app_password: str = ""
    # Optional static token for scripts: "Authorization: Bearer <API_TOKEN>".
    api_token: str = ""
    # Secret used to sign session cookies. Defaults to a value derived from
    # APP_PASSWORD, so changing the password logs out every session.
    auth_secret: str = ""
    auth_disabled: bool = False
    auth_session_days: int = 30
    auth_cookie_name: str = "hh_session"
    # Set to false only for plain-http local development.
    auth_cookie_secure: bool = True
    # How many trusted reverse proxies append to X-Forwarded-For in front of
    # the backend (e.g. 1 behind Railway/Vercel). 0 = ignore the header.
    # Used only to key the login rate limit.
    trusted_proxy_hops: int = 0
    # Comma-separated list of origins allowed to call the API directly (CORS).
    # Not needed when the frontend proxies /api (the default setup).
    cors_origins: str = "http://localhost:3000"
    # Address other people use to open the app (e.g. the Tailscale Funnel https URL).
    # Links for shared planning ("Wybierzmy razem") are built from it; empty = the
    # address the owner's browser uses, which only works for others when it is public.
    public_app_url: str = ""

    # --- Telegram -----------------------------------------------------------
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    # "auto" (webhook when TELEGRAM_WEBHOOK_URL is set, otherwise off),
    # "webhook", "polling" (local development only) or "off".
    telegram_mode: str = "auto"
    # Public URL of POST /api/telegram/webhook, e.g.
    # https://api.example.com/api/telegram/webhook
    telegram_webhook_url: str = ""
    # Secret Telegram sends back in X-Telegram-Bot-Api-Secret-Token.
    # Derived from the bot token when empty.
    telegram_webhook_secret: str = ""

    # --- Import scheduler ---------------------------------------------------
    import_interval_minutes: int = 60
    # Comma-separated country names (Polish), e.g. "Hiszpania,Grecja".
    import_countries: str = DEFAULT_IMPORT_COUNTRIES
    # Comma-separated departure airports/cities, e.g. "Warszawa,Katowice".
    # Empty = all airports. Passed to providers as filter_params["departure_city"].
    import_departure_cities: str = ""
    # Also import every country used by an active travel profile.
    import_profile_countries: bool = True
    scheduler_enabled: bool = True

    # --- AI Trip Planner (Gemini) -------------------------------------------
    # Key from https://aistudio.google.com/apikey. Without it the planner still
    # works, using the rule-based parser and template explanations.
    # Hotels looked up in OpenStreetMap per 20-min run (beach, airport transfer); 0 = off
    hotel_places_batch: int = 15

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    gemini_timeout_seconds: float = 25.0

    # --- Flights (Travelpayouts / Aviasales Data API) -----------------------
    # Free token: travelpayouts.com -> Profile -> API token. Without it the
    # flights module stays off (the Loty tab explains how to enable it).
    travelpayouts_token: str = ""
    # Partner marker appended to booking links (affiliate attribution).
    travelpayouts_marker: str = ""
    travelpayouts_base_url: str = "https://api.travelpayouts.com"
    flights_booking_host: str = "www.aviasales.com"
    # Optional Aviasales market (e.g. "pl"); empty = inferred from origin.
    flights_market: str = ""
    # Home airports (IATA city codes) collected by the scheduler.
    flight_origins: str = "WAW,KRK,KTW,GDN,WRO,POZ"
    flights_months_ahead: int = 6
    flights_interval_minutes: int = 180
    # Max tickets per API call during collection (API max 1000).
    flights_collect_limit: int = 300
    flights_history_days: int = 180

    # Data retention (app/maintenance/retention.py, runs once a day). Price history of
    # offers that are still useful for statistics is never deleted, only summarised.
    retention_enabled: bool = True
    # Gone/departed offers lose their bulky computed fields (deal details, price check)
    # after this many days; price history and core facts stay.
    retention_slim_after_days: int = 30
    # Offers that departed longer ago than this are summarised into offer_price_archive
    # and deleted. Two years = this year and last year stay for "same month last year".
    retention_offer_keep_days: int = 730
    retention_alert_timeline_days: int = 90
    retention_alert_events_days: int = 180
    retention_offer_events_days: int = 365
    # Price checks of pasted links that were switched off.
    retention_link_prices_days: int = 365
    retention_flight_notifications_days: int = 180

    @field_validator("database_url", mode="before")
    @classmethod
    def assemble_db_connection(cls, v: str | None) -> str:
        if not v:
            return "postgresql+asyncpg://postgres:postgres@localhost:5432/holidays_hunter"
        if v.startswith("postgres://"):
            return v.replace("postgres://", "postgresql+asyncpg://", 1)
        if v.startswith("postgresql://"):
            return v.replace("postgresql://", "postgresql+asyncpg://", 1)
        return v

    @property
    def import_country_list(self) -> list[str]:
        return _split_csv(self.import_countries)

    @property
    def import_departure_city_list(self) -> list[str]:
        return _split_csv(self.import_departure_cities)

    @property
    def flight_origin_list(self) -> list[str]:
        return [c.upper() for c in _split_csv(self.flight_origins)]

    @property
    def flights_enabled(self) -> bool:
        return bool(self.travelpayouts_token)

    @property
    def cors_origin_list(self) -> list[str]:
        return _split_csv(self.cors_origins)

    @property
    def resolved_telegram_mode(self) -> str:
        mode = (self.telegram_mode or "auto").strip().lower()
        if mode == "auto":
            return "webhook" if self.telegram_webhook_url else "off"
        return mode


settings = Settings()
