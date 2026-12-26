"""全局配置：全部字段可用同名环境变量覆盖，本地开发读仓库根目录的 .env。"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> 仓库根目录
REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "violet-rag"
    app_version: str = "0.1.0"
    app_env: str = "dev"

    database_url: str = "postgresql+asyncpg://violet:violet_dev_password@localhost:5432/violet"
    redis_url: str = "redis://localhost:6379/0"

    # 对话模型（OpenAI 兼容 chat/completions）
    chat_base_url: str = ""
    chat_api_key: str = ""
    chat_model: str = ""

    # 向量模型（OpenAI 兼容 embeddings）
    embed_base_url: str = ""
    embed_api_key: str = ""
    embed_model: str = ""

    # 鉴权
    jwt_secret: str = "dev-secret-change-me"
    jwt_expire_minutes: int = 1440


@lru_cache
def get_settings() -> Settings:
    return Settings()