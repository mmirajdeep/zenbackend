from pathlib import Path
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).with_name(".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )
    bravo_api: bool = True  # the default: send over Brevo's HTTP API, which no host blocks. false = SMTP
    bravo_api_key: str = ""  # the Brevo "xkeysib-..." key; only read when bravo_api is true
    smtp_host: str = ""
    smtp_port: int = 465  # the SSL port
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = ""
    mail_to: str = ""
    careers_mail_to: str = "info@carrer.gmail.com"  # job applications are emailed here
    admin_email: str = "firthgen@gmial.com"  # the admin login and where password resets go
    admin_password: str = "12345"  # first admin password; used only while no admin exists yet
    db_path: str = ""  # where zen_db.db lives; must be on a persistent disk in production, or restarts wipe it
    jwt_secret_key: str = ""  # signs admin logins; empty = random at each start (everyone logged out on restart)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480  # how long an admin login lasts
    site_url: str = "http://localhost:5173"  # base of the reset link in the email
    allowed_origins: str = ""
    rate_limit_per_ip: int = 5
    rate_limit_per_email: int = 3
    rate_limit_total: int = 30
    rate_window_minutes: int = 10
    token_min_seconds: int = 3
    token_max_minutes: int = 120

    @model_validator(mode="after")
    def default_addresses(self):
        self.mail_from = self.mail_from or self.smtp_user
        self.mail_to = self.mail_to or self.smtp_user
        return self

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def email_ready(self) -> bool:
        sender = self.bravo_api_key if self.bravo_api else self.smtp_host
        return bool(sender and self.mail_from and self.mail_to)


settings = Settings()
