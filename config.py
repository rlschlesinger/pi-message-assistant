from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Server
    host: str = "0.0.0.0"
    port: int = 8000

    # LLM
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2:3b"
    use_hailo: bool = False

    # iCloud
    icloud_email: str = ""
    icloud_app_password: str = ""
    icloud_sync: bool = False

    # Notifications
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    summary_to_email: str = ""
    ntfy_topic: str = ""

    # Schedule
    summary_hour: int = 8
    summary_minute: int = 0

    # Security
    webhook_secret: str = "change-me-to-something-random"

    # App
    user_name: str = "User"
    timezone: str = "America/Los_Angeles"

    @property
    def notifications_enabled(self) -> bool:
        return bool(self.summary_to_email or self.ntfy_topic)

    @property
    def email_enabled(self) -> bool:
        return bool(self.smtp_user and self.smtp_password and self.summary_to_email)

    @property
    def ntfy_enabled(self) -> bool:
        return bool(self.ntfy_topic)


settings = Settings()
