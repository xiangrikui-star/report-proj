from pydantic_settings import BaseSettings
from pathlib import Path


class Settings(BaseSettings):
    APP_NAME: str = "节能报告系统"
    DEBUG: bool = True
    DATABASE_URL: str = "sqlite+aiosqlite:///./data/energy_report.db"
    SECRET_KEY: str = "dev-secret-change-in-production"

    AI_BASE_URL: str = "https://api.deepseek.com/v1"
    AI_API_KEY: str = ""
    AI_MODEL: str = "deepseek-chat"

    DATA_DIR: str = "./data"
    UPLOAD_MAX_SIZE_MB: int = 100

    @property
    def data_path(self) -> Path:
        return Path(self.DATA_DIR).resolve()

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
