"""Application settings and database configuration."""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    APP_NAME: str = Field(default="AgentTeacher", description="Application name")
    DEBUG: bool = Field(default=True, description="Enable debug mode")
    ENVIRONMENT: str = Field(default="development", description="Runtime environment")
    SECRET_KEY: str = Field(default="your-secret-key-here", description="Application secret key")

    HOST: str = Field(default="0.0.0.0", description="Server host")
    PORT: int = Field(default=8020, description="Server port")

    DATABASE_URL: str = Field(
        default="mysql+pymysql://root:123456@127.0.0.1:3306/agent?charset=utf8mb4",
        description="Database connection URL",
    )

    REDIS_URL: str = Field(default="redis://localhost:6379/0", description="Redis connection URL")

    # Authentication / JWT configuration
    JWT_SECRET: str = Field(default="", description="JWT signing secret; falls back to SECRET_KEY")
    JWT_ALGORITHM: str = Field(default="HS256", description="JWT signing algorithm")
    ACCESS_TOKEN_TTL_SECONDS: int = Field(default=900, description="Access token TTL in seconds")
    REFRESH_TOKEN_TTL_SECONDS: int = Field(default=7 * 24 * 3600, description="Refresh token TTL in seconds")
    RETURN_TEMP_PASSWORD: bool = Field(default=False, description="Whether reset_password returns temp password")

    DASHSCOPE_API_KEY: str = Field(default="", description="DashScope API key")
    OPENAI_BASE_URL: str = Field(
        default="https://dashscope.aliyuncs.com/compatible-mode/v1",
        description="OpenAI-compatible base URL",
    )
    OPENAI_CHAT_MODEL: str = Field(default="qwen3.5-plus", description="Chat model")
    OPENAI_CHAT_TEMPERATURE: float = Field(default=0.2, description="Chat temperature")
    OPENAI_EMBEDDING_MODEL: str = Field(default="text-embedding-v3", description="Embedding model")
    ENABLE_BM25: bool = Field(default=False, description="Enable local BM25 keyword index")
    ENABLE_RERANKER: bool = Field(default=False, description="Enable local deep-learning reranker")

    ENABLE_MULTIMODAL_RAG: bool = Field(default=True, description="Enable multimodal RAG")
    MULTIMODAL_EMBEDDING_MODEL: str = Field(default="damo/multi-modal_emb_v1", description="Multimodal embedding model")
    MULTIMODAL_LLM_MODEL: str = Field(default="qwen-vl-max-latest", description="Multimodal LLM model")

    CHROMA_HOST: Optional[str] = Field(default=None, description="Chroma host")
    CHROMA_PORT: int = Field(default=8000, description="Chroma port")
    CHROMA_SSL: bool = Field(default=False, description="Use SSL for Chroma")
    CHROMA_COLLECTION_NAME: str = Field(default="agent_yjj", description="Chroma collection name")
    CHROMA_TENANT: str = Field(default="default_tenant", description="Chroma tenant")
    CHROMA_DATABASE: str = Field(default="default_database", description="Chroma database")

    VECTOR_DB_PATH: str = Field(default="./chroma_db", description="Vector DB path")

    UPLOAD_DIR: str = Field(default="./uploads", description="Upload directory")
    MAX_FILE_SIZE: int = Field(default=52428800, description="Max file size in bytes")

    ENABLE_OCR: bool = Field(default=False, description="Enable OCR")
    AMAP_API_KEY: str = Field(default="", description="Amap API key")

    class Config:
        env_file = ".env"
        case_sensitive = True

    def get_openai_base_url(self) -> str:
        """
        统一修正 OpenAI 兼容接口地址。

        有些环境变量会写成 `.../compatible-mode` 或 `.../compatible-mode/v`，
        这里统一补成最终可用的 `.../compatible-mode/v1`。
        """
        base_url = (self.OPENAI_BASE_URL or "").strip().rstrip("/")
        if not base_url.endswith("/v1"):
            base_url = f"{base_url}/v1"
        return base_url


@lru_cache()
def get_settings() -> Settings:
    return Settings()


class DatabaseConfig:
    """Parse and expose database URLs used by SQLAlchemy."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._parse_database_url()

    def _parse_database_url(self) -> None:
        url = self.settings.DATABASE_URL
        pattern = r"mysql\+pymysql://(?P<user>[^:]+):(?P<password>[^@]+)@(?P<host>[^:]+):(?P<port>\d+)/(?P<database>[^?]+)(\?.*)?"
        match = re.match(pattern, url)

        if match:
            self.DB_USER = match.group("user")
            self.DB_PASSWORD = match.group("password")
            self.DB_HOST = match.group("host")
            self.DB_PORT = int(match.group("port"))
            self.DB_NAME = match.group("database")
        else:
            self.DB_USER = "root"
            self.DB_PASSWORD = "123456"
            self.DB_HOST = "127.0.0.1"
            self.DB_PORT = 3306
            self.DB_NAME = "agentpy"

    @property
    def DATABASE_URL(self) -> str:
        return self.settings.DATABASE_URL

    @property
    def DATABASE_URL_ASYNC(self) -> str:
        return self.settings.DATABASE_URL.replace("mysql+pymysql", "mysql+aiomysql")

    @property
    def SYNC_DATABASE_URL(self) -> str:
        return self.settings.DATABASE_URL

    @property
    def ASYNC_DATABASE_URL(self) -> str:
        return self.settings.DATABASE_URL.replace("mysql+pymysql", "mysql+aiomysql")


settings = get_settings()
db_config = DatabaseConfig()

__all__ = [
    "Settings",
    "get_settings",
    "DatabaseConfig",
    "settings",
    "db_config",
]
