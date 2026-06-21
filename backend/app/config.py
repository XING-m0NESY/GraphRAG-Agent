from __future__ import annotations
from pathlib import Path
from pydantic_settings import BaseSettings

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    API_KEY: str = ""
    MINERU_API_TOKEN: str = ""
    MINERU_API_BASE: str = "https://mineru.net"
    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com/v1"
    DEEPSEEK_MODEL_ID: str = "deepseek-chat"
    EMBEDDING_MODEL_NAME: str = "paraphrase-multilingual-MiniLM-L12-v2"
    UPLOAD_DIR: str = "./uploads"
    OUTPUT_DIR: str = "./output"
    MAX_UPLOAD_SIZE_MB: int = 100
    MAX_BATCH_UPLOAD: int = 10
    WORKER_CONCURRENCY: int = 3
    KG_CACHE_TTL_SECONDS: int = 3600
    LLM_TEMPERATURE: float = 0
    LLM_MAX_RETRIES: int = 2

    model_config = {"env_file": str(BASE_DIR / ".env"), "env_file_encoding": "utf-8", "extra": "ignore"}

    @property
    def upload_path(self) -> Path:
        p = BASE_DIR / self.UPLOAD_DIR.lstrip("./")
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def output_path(self) -> Path:
        p = BASE_DIR / self.OUTPUT_DIR.lstrip("./")
        p.mkdir(parents=True, exist_ok=True)
        return p


settings = Settings()
