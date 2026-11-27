from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration comes from environment variables (prefix EMS_)."""

    model_config = SettingsConfigDict(env_prefix="EMS_", extra="ignore")

    environment: Literal["dev", "test", "staging", "production"] = "dev"
    log_level: str = "INFO"

    database_url: str = "postgresql+asyncpg://ems:ems@localhost:5432/ems"
    database_pool_size: int = 10
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"

    # Fernet key (urlsafe base64 of 32 bytes) for secrets that must be recoverable.
    app_encryption_key: SecretStr = SecretStr("")
    public_base_url: str = "http://localhost:8080"
    # Day boundaries of the dashboard when no single edition is filtered (Indonesia, Vietnam).
    report_timezone: str = "Asia/Jakarta"

    session_cookie_name: str = "ems_session"
    session_cookie_secure: bool = True
    session_idle_timeout_seconds: int = 2 * 60 * 60
    session_absolute_timeout_seconds: int = 12 * 60 * 60

    login_max_failures_per_account: int = 5
    login_max_attempts_per_ip: int = 30
    login_window_seconds: int = 15 * 60
    password_reset_ttl_seconds: int = 30 * 60
    password_min_length: int = 8  # owner decision 2026-10-26

    # Campaign link forms (public, no login).
    # Own host for the forms, e.g. https://events.example.com: links become {this}/{token}.
    # Empty: forms stay on the desk host at /r/{token}.
    campaign_base_url: str = ""
    # Exhibitor portal (docs/EXHIBITOR_LEADS_SALES_PIPELINE.md): own subdomain in production,
    # e.g. https://exhibitor.example.com. Empty: the portal is {public_base_url}/exhibitor.
    portal_base_url: str = ""
    portal_session_cookie_name: str = "ems_portal_session"
    portal_invite_ttl_seconds: int = 7 * 24 * 60 * 60
    # Link that sets a new password on an account that already has one (known-gaps F6).
    portal_reset_ttl_seconds: int = 24 * 60 * 60
    # One WhatsApp number for exhibitor questions, every show (owner request 2026-11-18), in
    # international form without "+", e.g. 6281234567890. Empty hides the portal's WhatsApp button.
    portal_whatsapp: str = ""
    # Team inbox that gets every order alert too, besides the lead's owner (owner, 2026-11-18), so
    # a lead without an owner is still seen. Comma-separated for several. Empty: owner only.
    order_alert_email: str = ""
    # Email marketing bounces are read from each campaign SMTP account's mailbox over IMAP (SSL),
    # on the same host and login as its SMTP (cPanel). False stops reading.
    # Modules switched off on this server, comma-separated: "exhibitors", "email_marketing".
    # Their permissions are held by nobody here, so menus, pages, and API disappear; the code and
    # data stay. Empty: everything on.
    disabled_modules: str = ""
    marketing_bounce_check: bool = True
    marketing_bounce_imap_port: int = 993
    campaign_submissions_per_ip_per_hour: int = 20
    campaign_submissions_per_link_per_hour: int = 1000

    s3_endpoint_url: str | None = None
    s3_access_key: SecretStr = SecretStr("")
    s3_secret_key: SecretStr = SecretStr("")
    s3_region: str = "us-east-1"
    s3_bucket_imports: str = "imports"
    s3_bucket_exports: str = "exports"
    s3_bucket_contracts: str = "contracts"
    s3_bucket_orders: str = "orders"  # order form attachments and catalog images
    s3_bucket_quotations: str = "quotations"  # signature images of the quotation signer

    email_backend: Literal["smtp", "memory"] = "smtp"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str | None = None
    smtp_password: SecretStr = SecretStr("")
    smtp_use_tls: bool = False
    email_from: str = "EMS <no-reply@ems.local>"

    import_max_bytes: int = 20 * 1024 * 1024
    contract_file_max_bytes: int = 10 * 1024 * 1024
    import_max_rows: int = 100_000
    import_batch_size: int = 500
    export_ttl_seconds: int = 24 * 60 * 60
    idempotency_ttl_seconds: int = 24 * 60 * 60

    # D7: extra call results beyond ANSWER / NO_ANSWER, e.g. ["BUSY", "INVALID_NUMBER"].
    call_results_extra: list[str] = []
    # D4: follow-up reminders stay off until interval and send time are decided.
    followup_reminders_enabled: bool = False
    followup_reminder_lead_minutes: int = 30

    scanner_cache_ttl_seconds: int = 12 * 60 * 60
    scanner_activation_code_ttl_seconds: int = 15 * 60

    @property
    def openapi_enabled(self) -> bool:
        return self.environment != "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
