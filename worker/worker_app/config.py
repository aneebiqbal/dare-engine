import os

from pydantic_settings import BaseSettings, SettingsConfigDict


LOCAL_LLM_HOSTS = ("localhost", "127.0.0.1", "::1", "host.docker.internal", "ollama")


def is_local_base_url(url: str) -> bool:
    from urllib.parse import urlparse

    try:
        host = (urlparse(url or "").hostname or "").lower()
    except ValueError:
        return False
    return host in LOCAL_LLM_HOSTS


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=os.environ.get("CLIPDESK_ENV_FILE", ".env"), extra="ignore")

    # No reusable development credential ships in a distributed build; Docker
    # and the desktop app set DATABASE_URL explicitly.
    database_url: str = ""
    database_url_direct: str = ""
    # Same value as the API: the key-store encryption key is derived from it.
    session_secret: str = ""

    storage_driver: str = "local"
    storage_local_dir: str = "/data/storage"
    s3_endpoint: str = "http://storage:9090"
    s3_bucket: str = "clipdesk"
    s3_access_key: str = "clipdesk"
    s3_secret_key: str = "clipdesk-dev-secret"
    s3_region: str = "us-east-1"

    llm_provider: str = "stub"
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout: int = 60
    # Mirrors the API: a local Ollama endpoint is driven through its native
    # /api/chat, which honours a context window. The OpenAI-compatible endpoint
    # ignores `num_ctx` and allocates the model's full 65,536-token window
    # (qwen3:4b: 12.56 GB instead of 3.88 GB at 8,192).
    ollama_num_ctx: int = 16384
    ollama_native: bool = True
    keyless_mode: bool = False

    tts_command: str = "piper"
    tts_voice: str = "en_US-amy-medium"
    tts_model_dir: str = "/data/voices"

    whisper_model: str = "small"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    # Host MLX Whisper bridge. Empty = use faster-whisper in the container.
    mlx_whisper_url: str = ""
    mlx_whisper_model: str = "mlx-community/whisper-large-v3-mlx"
    # The same host bridge also serves the vision model (Ollama).
    model_bridge_url: str = "http://host.docker.internal:8798"
    vision_model: str = "qwen2.5vl:7b"
    # Local chat model used by the moment scorer (Ollama on the Mac).
    ollama_url: str = "http://host.docker.internal:11434"
    scoring_model: str = "qwen2.5-coder:14b"
    score_temperature: float = 0.75
    rerank_temperature: float = 0.3
    skills_dir: str = "/app/skills/clip-scoring"
    score_batch: int = 1
    score_max_candidates: int = 40

    @property
    def direct_url(self) -> str:
        return self.database_url_direct or self.database_url

    @property
    def llm_is_local(self) -> bool:
        return is_local_base_url(self.llm_base_url)


settings = Settings()
