from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    groq_api_key: str = ""
    groq_reasoning_model: str = "llama-3.3-70b-versatile"
    groq_fast_model: str = "llama-3.1-8b-instant"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    auto_seed: bool = True

    data_dir: Path = BASE_DIR / "data"
    db_path: Path = BASE_DIR / "data" / "omnicontext.db"
    pdf_dir: Path = BASE_DIR / "data" / "pdfs"
    chroma_dir: Path = BASE_DIR / "data" / "chroma_db"

    max_sql_retries: int = 3
    max_sql_rows: int = 100
    rag_top_k: int = 4


settings = Settings()
